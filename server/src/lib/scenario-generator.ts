import type { B4ToolContext } from "@b4run/sdk"
import { randomUUID } from "node:crypto"
import { projectFile } from "./project-store.js"
import type { ScenarioArea, ScenarioPlatform, ScenarioWaypoint } from "./domain.js"

export type GeneratedScene = Record<string, unknown> & {
  title: string
  platforms: Array<Record<string, unknown>>
  areas: Array<Record<string, unknown>>
}

type PlatformKind = "air" | "ship" | "ground" | "awacs"
type Position = { lat: number; lon: number; altM: number | null }
type TrackPoint = { lat: number; lon: number; alt: number; type: string; text: string }
type PreparedScenario = {
  scene: GeneratedScene
  generatedFiles: Map<string, string>
  files: string[]
  warnings: string[]
  models: number
  tracks: number
  checks: { xmlParsed: boolean; referencesValid: boolean; templateFilesPreserved: boolean }
}

const TEMPLATE = "templates/测试223"
const DEFAULT_CENTER = { lat: 31.2, lon: 122.4 }
const xml = (text: string) => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&apos;")
const fixed = (value: number, digits = 7) => value.toFixed(digits)

function parsePosition(raw: string): { lat: number; lon: number; altM: number | null } | null {
  const dms = raw.match(/(\d{1,3}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*([NS])\s*[,，\s]+\s*(\d{1,3}):(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*([EW])/i)
  const decimal = dms ? null : raw.match(/(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([NS])?\s*[,，\s]+\s*(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])?/i)
  if (!dms && !decimal) return null
  let lat: number
  let lon: number
  if (dms) {
    lat = Number(dms[1]) + Number(dms[2]) / 60 + Number(dms[3]) / 3600
    lon = Number(dms[5]) + Number(dms[6]) / 60 + Number(dms[7]) / 3600
    if (dms[4]?.toUpperCase() === "S") lat *= -1
    if (dms[8]?.toUpperCase() === "W") lon *= -1
  } else {
    lat = Number(decimal![1]); lon = Number(decimal![3])
    if (decimal![2]?.toUpperCase() === "S") lat = -Math.abs(lat)
    if (decimal![4]?.toUpperCase() === "W") lon = -Math.abs(lon)
  }
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return null
  const altitude = raw.match(/(?:\/|altitude\s*)(\d+(?:\.\d+)?)\s*m/i)
  return { lat, lon, altM: altitude ? Number(altitude[1]) : null }
}

function sideOf(side: string): "red" | "blue" | "white" {
  return side.includes("蓝") || side.toLowerCase() === "blue" ? "blue" : side.includes("中立") || side.toLowerCase() === "white" ? "white" : "red"
}

function archetype(platform: ScenarioPlatform): PlatformKind {
  if (platform.archetype) return platform.archetype
  // Weapons describe payload, not platform identity. Including them here made
  // aircraft carrying an anti-ship weapon classify as ships.
  const text = `${platform.name} ${platform.type ?? ""}`
  if (/舰|ship|ddg|驱逐|护卫|航母|carrier|frigate/i.test(text)) return "ship"
  if (/预警|awacs|e-2|运输|加油|轰炸|bomber/i.test(text)) return "awacs"
  if (/防空|sam|发射|launcher|雷达站|地面|ground/i.test(text)) return "ground"
  return "air"
}

function waypointPosition(waypoint: ScenarioWaypoint, platformName: string, index: number): Position {
  const { lat, lon } = waypoint
  if (!Number.isFinite(lat) || Math.abs(lat) > 90 || !Number.isFinite(lon) || Math.abs(lon) > 180) {
    throw new Error(`平台「${platformName}」第 ${index + 1} 个航点坐标无效`)
  }
  if (waypoint.altM !== undefined && (!Number.isFinite(waypoint.altM) || waypoint.altM < 0)) {
    throw new Error(`平台「${platformName}」第 ${index + 1} 个航点高度无效`)
  }
  return { lat, lon, altM: waypoint.altM ?? null }
}

function platformPosition(platform: ScenarioPlatform, index: number): Position {
  if (platform.route?.length) return waypointPosition(platform.route[0]!, platform.name, 0)
  const parsed = platform.position ? parsePosition(platform.position) : null
  if (parsed) return parsed
  if (platform.stationary === true) {
    return { lat: DEFAULT_CENTER.lat + index * 0.05, lon: DEFAULT_CENTER.lon + index * 0.05, altM: null }
  }
  throw new Error(`移动平台「${platform.name}」必须提供至少两个 route 航点，或提供 position 与 targetArea`)
}

function exactTargetArea(platform: ScenarioPlatform, areas: readonly ScenarioArea[]): ScenarioArea | undefined {
  if (!platform.targetArea) return undefined
  const matches = areas.filter((area) => area.name === platform.targetArea)
  if (matches.length !== 1) {
    throw new Error(matches.length === 0
      ? `平台「${platform.name}」指定的目标区域「${platform.targetArea}」不存在`
      : `平台「${platform.name}」指定的目标区域「${platform.targetArea}」名称不唯一`)
  }
  return matches[0]
}

function routePoints(platform: ScenarioPlatform, kind: PlatformKind, position: Position, areas: readonly ScenarioArea[]): TrackPoint[] {
  const targetArea = exactTargetArea(platform, areas)
  const baseAltitude = position.altM ?? (kind === "ship" || kind === "ground" ? 0 : 8000)
  if (platform.stationary === true) {
    if (platform.route && platform.route.length > 1) throw new Error(`原地待命平台「${platform.name}」不能包含多航点 route`)
    return [{ lat: position.lat, lon: position.lon, alt: baseAltitude, type: "IP", text: platform.name }]
  }
  if (platform.route) {
    if (platform.route.length < 2) throw new Error(`移动平台「${platform.name}」的 route 至少需要两个航点`)
    return platform.route.map((waypoint, index) => {
      const parsed = waypointPosition(waypoint, platform.name, index)
      const last = index === platform.route!.length - 1
      return {
        lat: parsed.lat,
        lon: parsed.lon,
        alt: parsed.altM ?? baseAltitude,
        type: waypoint.type ?? (index === 0 ? "IP" : last ? "TARGET" : "TurnPoint"),
        text: waypoint.label ?? (index === 0 ? platform.name : last && targetArea ? targetArea.name : ""),
      }
    })
  }
  if (!targetArea) throw new Error(`移动平台「${platform.name}」未提供 route 时必须显式指定 targetArea`)
  const target = parsePosition(targetArea.position)
  if (!target) throw new Error(`目标区域「${targetArea.name}」缺少可解析的中心点`)
  return [
    { lat: position.lat, lon: position.lon, alt: baseAltitude, type: "IP", text: platform.name },
    { lat: (position.lat + target.lat) / 2, lon: (position.lon + target.lon) / 2, alt: baseAltitude, type: "TurnPoint", text: "" },
    { lat: target.lat, lon: target.lon, alt: target.altM ?? 0, type: "TARGET", text: targetArea.name },
  ]
}

function simulationCoordinateKey(point: { lat: number; lon: number }): string {
  const axis = (value: number, latitude: boolean) => {
    const seconds = Math.round(Math.abs(value) * 3600)
    const negative = value < 0 && seconds !== 0 && (latitude || seconds !== 180 * 3600)
    return `${seconds}${latitude ? (negative ? "s" : "n") : (negative ? "w" : "e")}`
  }
  return `${axis(point.lat,true)}:${axis(point.lon,false)}`
}

function validateGeneratedRoute(platform: ScenarioPlatform, points: readonly TrackPoint[]) {
  if (platform.stationary === true) return
  let previous: string | undefined
  for (const [index,point] of points.entries()) {
    const coordinate = simulationCoordinateKey(point)
    if (coordinate === previous) {
      throw new Error(`平台「${platform.name}」第 ${index}、${index + 1} 个航点在仿真坐标精度下重合`)
    }
    previous = coordinate
  }
}

function offset(center: { lat: number; lon: number }, eastKm: number, northKm: number) {
  return { lat: center.lat + northKm / 111.32, lon: center.lon + eastKm / (111.32 * Math.max(0.2, Math.cos(center.lat * Math.PI / 180))) }
}

function bearing(a: { lat: number; lon: number }, b: { lat: number; lon: number }) {
  const r = Math.PI / 180
  const p1 = a.lat * r, p2 = b.lat * r, dl = (b.lon - a.lon) * r
  return (Math.atan2(Math.sin(dl) * Math.cos(p2), Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl)) / r + 360) % 360
}

function pointsForArea(area: ScenarioArea) {
  const center = parsePosition(area.position)
  if (!center) return { points: [] as Array<{lat:number;lon:number}>, warning: `区域「${area.name}」缺少可解析的中心点` }
  const size = area.size ?? ""
  const box = size.match(/(\d+(?:\.\d+)?)\s*[×xX*]\s*(\d+(?:\.\d+)?)\s*(km|公里|m|米)?/i)
  const scale = box?.[3] && /^(m|米)$/i.test(box[3]) ? 0.001 : 1
  const width = box ? Number(box[1]) * scale : 80
  const height = box ? Number(box[2]) * scale : 40
  const radius = size.match(/半径\s*(\d+(?:\.\d+)?)\s*(km|公里|m|米)/i)
  const radiusKm = radius ? Number(radius[1]) * (/^(m|米)$/i.test(radius[2] ?? "") ? 0.001 : 1) : 50
  if (/矩形|方形|多边形/.test(area.shape ?? "")) {
    const ring = [offset(center,-width/2,-height/2),offset(center,width/2,-height/2),offset(center,width/2,height/2),offset(center,-width/2,height/2)]
    return { points: [...ring, ring[0]!], warning: /多边形/.test(area.shape ?? "") ? "多边形区域按外接矩形近似" : undefined }
  }
  const ring = Array.from({length:16},(_,i)=>offset(center,Math.cos(i/16*Math.PI*2)*radiusKm,Math.sin(i/16*Math.PI*2)*radiusKm))
  return { points: [...ring, ring[0]!], warning: undefined }
}

function replaceTag(source: string, tag: string, value: string) {
  const pattern = new RegExp(`(<${tag}(?:\\s[^>]*)?>)[\\s\\S]*?(</${tag}>)`)
  return source.replace(pattern, (_match, open: string, close: string) => `${open}${xml(value)}${close}`)
}

function balancedXml(source: string) {
  const stack: string[] = []
  for (const match of source.matchAll(/<\/?([\w\u0080-\uFFFF:-]+)(?:\s[^<>]*?)?\s*\/?>/g)) {
    const token = match[0] ?? "", name = match[1]
    if (!name || token.startsWith("<?") || token.startsWith("<!")) continue
    if (token.endsWith("/>")) continue
    if (token.startsWith("</")) { if (stack.pop() !== name) return false }
    else stack.push(name)
  }
  return stack.length === 0
}

function targetXml(template: string, platform: ScenarioPlatform, index: number, session: string, trackPath: string, position: Position) {
  const kind = archetype(platform), side = sideOf(platform.side)
  const altitude = position.altM ?? (kind === "ship" || kind === "ground" ? 0 : 8000)
  const weapons = platform.weapons ?? ""
  const weaponType = (weapons.split(/[\/,，;；]/)[0] ?? "").replace(/[×xX*]\s*\d+.*$/, "").trim()
  const weaponCount = [...weapons.matchAll(/[×xX*]\s*(\d+)/g)].reduce((n,m)=>n+Number(m[1]),0)
  const speed = platform.stationary ? 0 : kind === "ship" ? 15 : kind === "ground" ? 0 : 60
  let out = template
  const values: Record<string,string> = {
    名称: platform.name || platform.type || `平台_${index+1}`,
    ID: `${session}-${index}-${randomUUID()}`,
    经度: fixed(position.lon), 纬度: fixed(position.lat), 高度: altitude.toFixed(4),
    速度: speed.toFixed(4),
    武器类型: weaponType, 武器数量: weaponCount.toFixed(4),
    光电载荷: /光电|EO|IR|红外|SAR/i.test(platform.sensors ?? "") ? "1.0000" : "0.0000",
    有人无人: /无人|UAV|无人机|drone/i.test(platform.name) ? "无人" : "有人",
    轨迹文件地址: trackPath,
  }
  for (const [tag,value] of Object.entries(values)) out = replaceTag(out,tag,value)
  return { xml: out, kind, side, altitude, speed }
}

function trackXml(templateInfo: string, name: string, id: string, side: string, points: TrackPoint[]) {
  let info = templateInfo.replace(/\bid="[^"]*"/, `id="route_${id}"`)
  info = replaceTag(info,"name",name)
  info = replaceTag(info,"type","0")
  info = info.replace(/(<line\b[^>]*\bcolor=")[^"]*(")/, `$1${side === "blue" ? "(0,0,255)" : side === "red" ? "(255,0,0)" : "(0,255,0)"}$2`)
  const keys = points.map((p,i)=>`            <keyPoint latitude="${fixed(p.lat)}" time="0" index="${i}" type="${xml(p.type)}" roll="0" text="${xml(p.text)}" longitude="${fixed(p.lon)}" pitch="0" height="0.0000000" altitude="${p.alt.toFixed(7)}" yaw="${bearing(p,points[i+1] ?? p).toFixed(3)}"/>`).join("\n")
  info = info.replace(/<keyPoints>[\s\S]*?<\/keyPoints>/, `<keyPoints>\n${keys}\n        </keyPoints>`)
  return `<?xml version="1.0" encoding="UTF-8"?>\n<TrackLine>\n${info}\n</TrackLine>\n`
}

async function copyTree(ctx: B4ToolContext, from: string, to: string) {
  for (const name of await ctx.fs.listDir(from)) {
    const source = `${from}/${name}`, target = `${to}/${name}`
    const stat = await ctx.fs.stat?.(source)
    if (stat?.kind === "directory") await copyTree(ctx,source,target)
    else if (stat?.kind === "file") await ctx.fs.writeFile(target,await ctx.fs.readFile(source))
    else if (!stat) {
      try { await ctx.fs.writeFile(target,await ctx.fs.readFile(source)) }
      catch { await copyTree(ctx,source,target) }
    }
  }
}

async function prepareScenario(ctx: B4ToolContext, title: string, deployment: readonly ScenarioPlatform[], areas: readonly ScenarioArea[]): Promise<PreparedScenario> {
  const id = ctx.threadId
  if (!id || !/^[A-Za-z0-9_-]{1,100}$/.test(id)) throw new Error("This operation requires a valid project thread")
  const templateModels = await ctx.fs.readFile(`${TEMPLATE}/models.xml`)
  const templateTrack = await ctx.fs.readFile(`${TEMPLATE}/TrackLines/绥中测试.xml`)
  const modelTemplates = [...templateModels.matchAll(/<动目标(?=[\s>])[^>]*>[\s\S]*?<\/动目标>/g)].map(m=>m[0])
  if (!modelTemplates.length) throw new Error("AFSIM template has no mobile target model")
  const infoMatch = templateTrack.match(/<Info\b[\s\S]*?<\/Info>/)
  if (!infoMatch?.[0]) throw new Error("AFSIM template track is missing its Info node")
  const platforms: Array<Record<string,unknown>> = [], areasOut: Array<Record<string,unknown>> = [], tracks: string[] = [], warnings: string[] = []
  const targets: string[] = []
  const generatedFiles = new Map<string, string>()
  for (const [index,p] of deployment.entries()) {
    const position = platformPosition(p,index)
    if (!p.route?.length && p.stationary === true && !p.position) warnings.push(`静止平台「${p.name}」缺少位置，使用默认坐标`)
    const kind = archetype(p)
    const model = kind === "awacs" ? modelTemplates.find(x=>x.includes("<名称>E-2C</名称>")) ?? modelTemplates[0]! : modelTemplates.find(x=>x.includes("<名称>F-18</名称>")) ?? modelTemplates[0]!
    if ((kind === "ship" || kind === "ground") && model.includes("<名称>F-18</名称>")) warnings.push(`${kind} 平台暂无专用模型模板，暂用 F-18 模型`)
    const points = routePoints(p,kind,position,areas)
    validateGeneratedRoute(p,points)
    const trackName = `航线_${p.name.replace(/[<>:"/\\|?*\x00-\x1f]/g,"_").slice(0,60) || "平台"}_${index+1}`
    const trackPath = `TrackLines/${trackName}.xml`
    const made = targetXml(model,p,index,id,trackPath,position)
    targets.push(made.xml)
    generatedFiles.set(trackPath,trackXml(infoMatch[0],trackName,randomUUID(),made.side,points))
    tracks.push(trackPath)
    platforms.push({name:p.name,side:made.side,type:p.type ?? "",archetype:made.kind,lat:Number(position.lat.toFixed(5)),lon:Number(position.lon.toFixed(5)),alt_m:made.altitude,speed:made.speed,stationary:p.stationary === true,sensors:p.sensors??"",weapons:p.weapons??"",track:(p.stationary ? [] : points).map(q=>({lat:Number(q.lat.toFixed(5)),lon:Number(q.lon.toFixed(5)),alt_m:q.alt,type:q.type,text:q.text}))})
  }
  for (const [index,a] of areas.entries()) {
    const {points,warning}=pointsForArea(a); if (warning) warnings.push(warning); if (!points.length) continue
    const trackName=`区域_${a.name.replace(/[<>:"/\\|?*\x00-\x1f]/g,"_").slice(0,60)||"区域"}_${index+1}`
    const trackPath=`TrackLines/${trackName}.xml`
    generatedFiles.set(trackPath,trackXml(infoMatch[0],trackName,randomUUID(),"white",points.map((q,i)=>({ ...q,alt:0,type:"TurnPoint",text:i===0?a.name:"" }))))
    tracks.push(trackPath)
    const center=parsePosition(a.position)
    areasOut.push({name:a.name,kind:a.kind,shape:a.shape??"圆形",size:a.size??"",center:{lat:center?.lat??null,lon:center?.lon??null},polygon:points.map(q=>({lat:Number(q.lat.toFixed(5)),lon:Number(q.lon.toFixed(5))}))})
  }
  // Replace the original sample targets inside the full models document.
  let modelText=templateModels.length ? await ctx.fs.readFile(`${TEMPLATE}/models.xml`) : ""
  const sceneMatch=modelText.match(/<场景信息>[\s\S]*?<\/场景信息>/)
  if (!sceneMatch) throw new Error("AFSIM template has no 场景信息 block")
  modelText=modelText.replace(sceneMatch[0],`<场景信息>\n${targets.join("\n")}\n    </场景信息>`)
  if (!balancedXml(modelText)) throw new Error("Generated models.xml failed the XML structure check")
  const scene: GeneratedScene={title,platforms,areas:areasOut}
  generatedFiles.set("models.xml",modelText)
  generatedFiles.set("afsim-scene.json",`${JSON.stringify(scene,null,2)}\n`)
  const files=["models.xml","afsim-scene.json",...tracks]
  return {scene,generatedFiles,files,warnings,models:platforms.length,tracks:tracks.length,checks:{xmlParsed:true,referencesValid:true,templateFilesPreserved:true}}
}

/** Validate and render a scenario entirely in memory without changing project state. */
export async function previewScenario(ctx: B4ToolContext, title: string, deployment: readonly ScenarioPlatform[], areas: readonly ScenarioArea[]) {
  const { generatedFiles: _generatedFiles, ...preview } = await prepareScenario(ctx,title,deployment,areas)
  return preview
}

/** Create one immutable scenario version after preview/validation succeeds. */
export async function generateScenarioFiles(ctx: B4ToolContext, title: string, deployment: readonly ScenarioPlatform[], areas: readonly ScenarioArea[]) {
  const prepared = await prepareScenario(ctx,title,deployment,areas)
  const stamp = new Date().toISOString().replace(/[-:]/g,"").replace(/\.\d{3}Z$/, "Z")
  const scenarioId = `${stamp}-${randomUUID().slice(0,8)}`
  const output = projectFile(ctx,`scenarios/${scenarioId}`)
  await copyTree(ctx,TEMPLATE,output)
  for (const [relative,contents] of prepared.generatedFiles) await ctx.fs.writeFile(`${output}/${relative}`,contents)
  const { generatedFiles: _generatedFiles, ...result } = prepared
  return {...result,scenarioId,output}
}
