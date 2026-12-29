import type { B4ToolContext } from "@b4run/sdk"
import { createHash, randomUUID } from "node:crypto"
import { spawn } from "node:child_process"
import { cp, mkdir, readFile, stat, writeFile } from "node:fs/promises"
import path from "node:path"
import { exportArtifact } from "./artifact-export.js"
import { readProject, scenarioFile as scenarioVersionPath, writeProject } from "./project-store.js"

type Point={lat:number;lon:number;alt_m?:number}
type Platform={name:string;side:string;archetype?:string;lat:number;lon:number;alt_m:number;speed:number;stationary?:boolean;track?:Point[]}
function dms(value: number, isLat: boolean) {
  const seconds = Math.round(Math.abs(value) * 3600)
  const negative = value < 0 && seconds !== 0 && (isLat || seconds !== 180 * 3600)
  const hemisphere = isLat ? (negative ? "s" : "n") : (negative ? "w" : "e")
  const degrees = Math.floor(seconds / 3600)
  const minutes = Math.floor(seconds / 60) % 60
  return `${degrees}:${String(minutes).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}${hemisphere}`
}

function formatPosition(point: Point) {
  const { lat, lon } = point
  if (!Number.isFinite(lat) || Math.abs(lat) > 90 || !Number.isFinite(lon) || Math.abs(lon) > 180) {
    throw new Error("坐标无效，请检查纬度和经度")
  }
  return `${dms(lat, true)} ${dms(lon, false)}`
}

function validateRoutes(platforms: Platform[]) {
  const issues: string[] = []
  for (const platform of platforms) {
    if (platform.stationary === true) continue
    const route = platform.track
    if (!route?.length && platform.stationary !== false) continue
    if (!route || route.length < 2) {
      issues.push(`「${platform.name}」移动路线至少需要两个不同位置的航点`)
      continue
    }
    let previous: string | undefined
    for (const [index, point] of route.entries()) {
      const position = formatPosition(point)
      if (position === previous) issues.push(`「${platform.name}」第 ${index}、${index + 1} 个航点在仿真坐标精度下重合`)
      previous = position
    }
  }
  if (issues.length) throw new Error(`AFSIM 工程生成前检查失败：${issues.join("；")}。请修正路线，或明确标记原地待命的平台。`)
}
const moverOf=(p:Platform)=>{const kind=p.archetype??p.name.toLowerCase();return /舰|驱逐|护卫|航母|ship|ddg|carrier|frigate/.test(kind)?"ship":/防空|发射|雷达站|地面|ground|sam|launcher/.test(kind)?"ground":"air"}
const parseEvents=(text:string)=>{
  const events:Array<{time:number;type:string;raw:string;tracker?:string;target?:string}> = []
  for(const line of text.split(/\r?\n/)){
    const m=line.match(/^\s*(\d+(?:\.\d+)?)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s+(.*))?$/)
    if(!m) continue
    const event:{time:number;type:string;raw:string;tracker?:string;target?:string}={time:Number(m[1]),type:m[2]!,raw:line.trim()}
    if(event.type==="SENSOR_TRACK_INITIATED"){const parts=event.raw.split(/\s+/);if(parts[2])event.tracker=parts[2];if(parts[3])event.target=parts[3]}
    events.push(event)
  }
  const byType:Record<string,number>={};let detections=0,weaponEvents=0,maxTime=0
  for(const e of events){byType[e.type]=(byType[e.type]??0)+1;if(e.type==="SENSOR_TRACK_INITIATED")detections++;if(e.type.startsWith("WEAPON_")||e.type.includes("WEAPON"))weaponEvents++;maxTime=Math.max(maxTime,e.time)}
  return {events:events.filter(e=>e.type==="SENSOR_TRACK_INITIATED"||e.type.startsWith("WEAPON_")||e.type==="PLATFORM_ADDED"||e.type==="PLATFORM_DELETED"||e.type==="SIMULATION_STARTING").slice(0,200),summary:{totalEvents:events.length,byType,detections,weaponEvents,simulationDuration:maxTime,platformsLost:0,truncated:events.length>200}}
}

function renderWsfProject(platforms: Platform[], endTime: number) {
  if(!platforms.length) throw new Error("The scenario has no platforms")
  validateRoutes(platforms)
  const types: string[] = []
  const deployment: string[] = []
  const groups=new Map<string,{side:string;kind:string;type:string}>()
  for(const p of platforms){const side=["red","blue","white"].includes(p.side)?p.side:"red",kind=moverOf(p),key=`${side}:${kind}`;if(!groups.has(key))groups.set(key,{side,kind,type:`${side.toUpperCase()}_${kind.toUpperCase()}_TYPE`})}
  for(const group of groups.values()){
    const mover=group.kind==="ship"?"WSF_SURFACE_MOVER":group.kind==="ground"?"WSF_GROUND_MOVER":"WSF_AIR_MOVER"
    types.push(`platform_type ${group.type} WSF_PLATFORM`,`   side ${group.side}`,`   mover ${mover}`,"      maximum_radial_acceleration 150 g","      maximum_linear_acceleration 150 g","   end_mover","   sensor find WSF_GEOMETRIC_SENSOR","      ignore_same_side","      frame_time 10 sec","      reports_location","      on","      track_quality 0.5","   end_sensor","end_platform_type","")
  }
  platforms.forEach((p,index)=>{
    const side=["red","blue","white"].includes(p.side)?p.side:"red",kind=moverOf(p),group=groups.get(`${side}:${kind}`)!,speed=Math.max(1,Math.round((p.speed||60)*1.94384)),route=p.stationary === true ? [] : p.track??[]
    deployment.push(`# ${p.name.replace(/[\r\n]+/g, " ")}`,`platform ${side}_${kind}_${index+1} ${group.type}`,`   side ${side}`)
    if(route.length>0){deployment.push("   route");for(const point of route){deployment.push(`      position ${formatPosition(point)} altitude ${Number(point.alt_m??0).toFixed(0)} m msl`,`         speed ${speed} kts`)}deployment.push("   end_route")}
    else deployment.push(`   position ${formatPosition(p)} altitude ${p.alt_m.toFixed(0)} m msl`)
    deployment.push("end_platform","")
  })
  const config = [
    "random_seed 1",
    "event_output",
    "   file events.evt",
    "   enable all",
    "end_event_output",
    `end_time ${endTime} sec`,
    "",
  ]
  const modules = {
    "platforms/types.txt": types.join("\n"),
    "scenario/deployment.txt": deployment.join("\n"),
    "config/run.txt": config.join("\n"),
  }
  const entry = ["# AFSIM project entry", ...Object.keys(modules).map((file) => `include_once ${file}`), ""].join("\n")
  return { "scenario.txt": entry, ...modules }
}

function diskPath(relative:string){
  const root=path.resolve(process.cwd(),"workspace"),target=path.resolve(root,relative)
  if(target===root||!target.startsWith(root+path.sep))throw new Error("Generated workspace path escaped its root")
  return target
}

function joinContained(root:string,relative:string){
  const target=path.resolve(root,relative)
  if(target===root||!target.startsWith(root+path.sep))throw new Error("Generated path escaped its root")
  return target
}

/** Windows AFSIM executable. */
export function isWindowsExecutable(file:string){
  return /\.exe$/i.test(file)
}

/** Translate a legacy /mnt/<drive>/ path when reading an old configuration. */
export function toWindowsPath(posix:string):string|null{
  const match=posix.replace(/\\/g,"/").match(/^\/mnt\/([a-zA-Z])(?:\/(.*))?$/)
  if(!match)return null
  return `${match[1]!.toUpperCase()}:\\${match[2]?match[2].split("/").join("\\"):""}`
}

function nativePath(value:string){
  const configured=value.trim()
  if (process.platform === "win32") {
    const translated=toWindowsPath(configured)
    if (translated) return translated
    if (!path.win32.isAbsolute(configured) || (!/^[a-zA-Z]:[\\/]/.test(configured) && !/^\\\\/.test(configured))) {
      throw new Error("AFSIM_WINDOWS_RUN_DIR 和 AFSIM_MISSION_EXE 必须使用 Windows 绝对路径")
    }
    return path.win32.normalize(configured)
  }
  return path.resolve(configured)
}

/** Windows staging root. AFSIM_WINDOWS_RUN_DIR wins, otherwise use the executable drive. */
export function resolveWindowsStaging(exePath:string){
  const configured=process.env.AFSIM_WINDOWS_RUN_DIR?.trim()
  if(configured){
    const staging=nativePath(configured)
    if(!path.isAbsolute(staging))throw new Error("AFSIM_WINDOWS_RUN_DIR 必须是 Windows 绝对路径")
    return staging
  }
  const resolved=nativePath(exePath)
  return path.join(path.parse(resolved).root, "b4run-afsim-runs")
}

async function runExecutable(exe:string,args:string[],cwd:string,signal:AbortSignal,timeoutMs:number){
  return await new Promise<{code:number|null;stdout:string;stderr:string;timedOut:boolean}>((resolve,reject)=>{
    const child=spawn(exe,args,{cwd,windowsHide:true,stdio:["ignore","pipe","pipe"]})
    let stdout="",stderr="",timedOut=false,settled=false
    const timer=setTimeout(()=>{timedOut=true;child.kill()},timeoutMs)
    const abort=()=>child.kill()
    signal.addEventListener("abort",abort,{once:true})
    child.stdout.setEncoding("utf8").on("data",(chunk:string)=>stdout+=chunk)
    child.stderr.setEncoding("utf8").on("data",(chunk:string)=>stderr+=chunk)
    child.once("error",error=>{if(settled)return;settled=true;clearTimeout(timer);signal.removeEventListener("abort",abort);reject(error)})
    child.once("close",code=>{if(settled)return;settled=true;clearTimeout(timer);signal.removeEventListener("abort",abort);resolve({code,stdout,stderr,timedOut})})
  })
}

export async function executeScenario(ctx:B4ToolContext,input:{scenarioId:string;endTimeSeconds?:number;strategy?:string}){
  if (process.platform !== "win32") throw new Error("AFSIM Agent 当前仅支持 Windows 原生运行")
  const project=await readProject(ctx)
  const selectedScenarioPath=scenarioVersionPath(ctx,input.scenarioId)
  const selectedSceneRaw=await ctx.fs.readFile(`${selectedScenarioPath}/afsim-scene.json`).catch(()=>"")
  if(!selectedSceneRaw)throw new Error(`Scenario version ${input.scenarioId} was not found in this project`)
  const selectedScene:unknown=JSON.parse(selectedSceneRaw)
  if(!selectedScene||typeof selectedScene!=="object"||!Array.isArray((selectedScene as {platforms?:unknown}).platforms)){
    throw new Error(`Scenario version ${input.scenarioId} has invalid scene data`)
  }
  const mission=process.env.AFSIM_MISSION_EXE
  if(!mission)throw new Error("Set AFSIM_MISSION_EXE in server/.env before running a simulation")
  const missionPath=nativePath(mission)
  if(!isWindowsExecutable(missionPath))throw new Error("AFSIM_MISSION_EXE 必须指向 Windows .exe 文件")
  if(!(await stat(missionPath).catch(()=>null))?.isFile())throw new Error("AFSIM_MISSION_EXE does not point to a file")
  const endTime=input.endTimeSeconds??7200
  if(!Number.isInteger(endTime)||endTime<1||endTime>86400)throw new Error("Simulation end time must be 1–86400 seconds")
  const runId=randomUUID(),runRelative=`${selectedScenarioPath}/runs/${new Date().toISOString().replace(/[-:]/g,"").replace(/\.\d{3}Z$/, "Z")}-${runId.slice(0,8)}`
  const windowsMode=isWindowsExecutable(missionPath)
  const runDir=windowsMode?joinContained(resolveWindowsStaging(missionPath),runRelative):diskPath(runRelative)
  const scene=selectedScene as {platforms?:Platform[]}
  const projectInput = renderWsfProject(scene.platforms ?? [], endTime)
  const inputFiles = Object.keys(projectInput)
  for (const [name, contents] of Object.entries(projectInput)) {
    const file = path.join(runDir, name)
    await mkdir(path.dirname(file), { recursive: true })
    await writeFile(file, contents, "utf8")
  }
  const scenarioFile = path.join(runDir, "scenario.txt")
  const projectEntryPath = `${runRelative}/scenario.txt`
  const scenarioArgFor=(exe:string)=>{
    if(!isWindowsExecutable(exe))return scenarioFile
    if (process.platform === "win32") return path.resolve(scenarioFile)
    const translated=toWindowsPath(scenarioFile)
    if(!translated)throw new Error("AFSIM 运行目录无法转换为 Windows 路径")
    return translated
  }
  const inputHash = createHash("sha256").update(JSON.stringify(projectInput)).digest("hex")
  const startedAt=new Date().toISOString(),started=Date.now()
  const manifest={runId,projectId:project.projectId,status:"running",scenarioId:input.scenarioId,scenarioPath:selectedScenarioPath,runPath:runRelative,projectEntryPath,inputFiles,command:[missionPath,"-es",scenarioArgFor(missionPath)],execDir:runDir,inputSha256:inputHash,endTimeSeconds:endTime,startedAt}
  await writeFile(path.join(runDir,"manifest.json"),JSON.stringify(manifest,null,2)+"\n","utf8")
  let status="failed",exitCode:number|null=null,error:string|undefined,stdout="",stderr="",timedOut=false
  let stdoutPath: string | null = null
  let stderrPath: string | null = null
  try{
    const checker=process.env.AFSIM_SCENARIO_CHECK_EXE
    if (checker) {
      const checkerExe=nativePath(checker)
      const checked = await runExecutable(checkerExe, [scenarioArgFor(checkerExe)], runDir, ctx.signal, 60_000)
      await writeFile(path.join(runDir, "scenario-check.stdout.log"), checked.stdout, "utf8")
      stdoutPath = `${runRelative}/scenario-check.stdout.log`
      await writeFile(path.join(runDir, "scenario-check.stderr.log"), checked.stderr, "utf8")
      stderrPath = `${runRelative}/scenario-check.stderr.log`
      if (checked.code !== 0 || checked.timedOut) {
        throw new Error("scenario_check failed; read stdoutPath for details")
      }
    }
    const result=await runExecutable(missionPath,["-es",scenarioArgFor(missionPath)],runDir,ctx.signal,300_000)
    stdout=result.stdout;stderr=result.stderr;exitCode=result.code;timedOut=result.timedOut
    await writeFile(path.join(runDir, "stdout.log"), stdout, "utf8")
    stdoutPath = `${runRelative}/stdout.log`
    await writeFile(path.join(runDir, "stderr.log"), stderr, "utf8")
    stderrPath = `${runRelative}/stderr.log`
    if(ctx.signal.aborted)status="cancelled"
    else if(timedOut){status="timed_out";error="simulation timed out after 300 seconds"}
    else if(exitCode===0)status="succeeded"
    else error=`mission.exe exited with code ${exitCode}`
  }catch(e){error=e instanceof Error?e.message:String(e);status=ctx.signal.aborted?"cancelled":"failed"}
  const eventText=await readFile(path.join(runDir,"events.evt"),"utf8").catch(()=>stdout)
  const analysis=parseEvents(eventText)
  const durationMs=Date.now()-started,afsimVersion=stdout.match(/WSF Version:\s*([\d.]+)/)?.[1]??null
  const record={runId,projectId:project.projectId,scenarioId:input.scenarioId,status,progress:error??status,exitCode,durationMs,afsimVersion,summary:analysis,projectEntryPath,inputFiles,stdoutPath,stderrPath,error}
  const finished={...manifest,...record,finishedAt:new Date().toISOString(),timedOut,analysis}
  await writeFile(path.join(runDir,"manifest.json"),JSON.stringify(finished,null,2)+"\n","utf8")
  if(windowsMode){
    // Windows AFSIM runs in a drive staging directory; sync the complete run
    // record back into the B4 workspace so the audit trail stays canonical.
    const workspaceRunDir=diskPath(runRelative)
    await mkdir(workspaceRunDir,{recursive:true})
    await cp(runDir,workspaceRunDir,{recursive:true})
  }
  const exported = await exportArtifact("scenario-runs", runRelative)
  const result = { ...record, ...exported }
  const round=project.iterations.length+1
  const next={...project,stage:"analyze" as const,runs:[result,...project.runs],iterations:[{round,strategy:input.strategy||`Run ${round}`,plan:project.plan?structuredClone(project.plan):null,runId,status,exitCode,durationMs,summary:analysis.summary,failureReason:error??null,objectives:null,createdAt:startedAt},...project.iterations]}
  const saved=await writeProject(ctx,next)
  return {result,state:saved.state}
}
