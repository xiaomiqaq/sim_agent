import assert from "node:assert/strict"
import { randomUUID } from "node:crypto"
import { once } from "node:events"
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises"
import { setTimeout as delay } from "node:timers/promises"
import { createServer } from "node:http"
import path from "node:path"
import { test } from "node:test"
import { fileURLToPath } from "node:url"
import { spawn } from "node:child_process"
import { DatabaseSync } from "node:sqlite"
import { B4HttpAgent } from "@b4run/ag-ui/client"
import { removeProjectData } from "../web/lib/project-deletion.ts"
import { summarizeCheckpoint } from "../web/lib/project-view.ts"

const root = fileURLToPath(new URL("../", import.meta.url))

async function boot(tmp) {
  const python = path.join(root, "deep_agent/.venv", process.platform==="win32" ? "Scripts/python.exe" : "bin/python")
  const child = spawn(python, ["-m","deep_agent.fixture_host",tmp], { cwd:root, windowsHide:true })
  const exit = once(child, "exit")
  const ready = Promise.withResolvers()
  child.stderr.setEncoding("utf8").on("data", line => {
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0]
    if (url) ready.resolve(url)
    else process.stderr.write(line)
  })
  child.once("error", ready.reject)
  const url = await Promise.race([ready.promise, exit])
  assert.equal(typeof url, "string", "test gateway failed to start")
  return {url, async close() { child.kill(); await exit }}
}

async function seed(tmp, id) {
  await mkdir(path.join(tmp, ".b4"))
  await writeFile(path.join(tmp, "package.json"), '{"name":"afsim-planner-b4-server"}')
  const index = new DatabaseSync(path.join(tmp,".b4/threads.sqlite"))
  index.exec("CREATE TABLE threads(thread_id TEXT, metadata TEXT, status TEXT)")
  index.prepare("INSERT INTO threads VALUES (?,?,?)").run(id, JSON.stringify({"b4:access":{ownerId:"local"},route:"/afsim#agent"}),"idle")
  index.prepare("INSERT INTO threads VALUES (?,?,?)").run("old-pending", JSON.stringify({"b4:access":{ownerId:"local"},route:"/afsim#agent"}),"interrupted")
  index.close()
  const db = new DatabaseSync(path.join(tmp,".b4/checkpoints.sqlite"))
  db.exec("CREATE TABLE checkpoints(thread_id TEXT, checkpoint_ns TEXT, checkpoint_id TEXT, checkpoint BLOB); CREATE TABLE writes(thread_id TEXT, checkpoint_ns TEXT, checkpoint_id TEXT, channel TEXT, value BLOB)")
  const messages = [["HumanMessage","旧版测试消息"],["AIMessage","旧版回复"]].map(([role,content]) =>
    ({lc:1,type:"constructor",id:["langchain_core","messages",role],kwargs:{id:randomUUID(),content}}))
  db.prepare("INSERT INTO checkpoints VALUES (?,?,?,?)").run(id,"","1",Buffer.from(JSON.stringify({channel_values:{messages}})))
  messages[1].kwargs.tool_calls = [{id:"old-call",name:"runScenario",args:{scenarioId:"old-scenario"}}]
  db.prepare("INSERT INTO checkpoints VALUES (?,?,?,?)").run("old-pending","","1",Buffer.from(JSON.stringify({channel_values:{messages}})))
  db.prepare("INSERT INTO writes VALUES (?,?,?,?,?)").run("old-pending","","1","__interrupt__",
    Buffer.from(JSON.stringify({value:{interruptId:"old-approval",toolCallId:"old-call"}})))
  db.close()
}

function provider(requests, responses) {
  const server = createServer(async (req, res) => {
    let data = ""
    for await (const chunk of req.setEncoding("utf8")) data += chunk
    const body = JSON.parse(data)
    requests.push(body)
    const answer = responses.shift() ?? "完成"
    if (answer === "mock-error") {
      res.writeHead(401, { "content-type": "application/json" })
      res.end(JSON.stringify({ error: { message: "Invalid key: test-secret" } }))
      return
    }
    const id = randomUUID()
    const delta = typeof answer === "string" ? { content: answer } : {
      tool_calls: [{ index: 0, id: "call_" + randomUUID(), type: "function",
        function: { name: answer.name, arguments: JSON.stringify(answer.args) } }],
    }
    res.writeHead(200, { "content-type": "text/event-stream" })
    if (answer === "mock-stream") {
      const payload = { id, object: "chat.completion.chunk", created: 1, model: body.model,
        choices: [{ index: 0, delta: { role: "assistant", content: "开始流式响应" }, finish_reason: null }] }
      res.write("data: " + JSON.stringify(payload) + "\n\n")
      res.once("close", () => server.emit("cancelled"))
      return
    }
    for (const [part, finish_reason] of [[{ reasoning_content: "ignored" }, null], [{ role: "assistant" }, null], [delta, null], [{}, delta.tool_calls ? "tool_calls" : "stop"]]) {
      const payload = { id, object: "chat.completion.chunk", created: 1, model: body.model, choices: [{ index: 0, delta: part, finish_reason }] }
      res.write("data: " + JSON.stringify(payload) + "\n\n")
    }
    res.end("data: [DONE]\n\n")
  })
  return server
}

test("Deep Agents runs the Python AG-UI and checkpoint path in an isolated app", async t => {
  const tmp = await mkdtemp(path.join(root, "deep_agent/fixture-"))
  const requests = [], responses = []
  const mock = provider(requests, responses)
  let app
  t.after(async () => {
    await app?.close()
    mock.close()
    await rm(tmp, { recursive: true, force: true, maxRetries: 3 })
  })
  mock.listen(0, "127.0.0.1")
  await once(mock, "listening")
  const template = path.join(tmp, "workspace/templates/测试223")
  await mkdir(path.join(template, "TrackLines"), { recursive: true })
  await writeFile(path.join(template, "models.xml"), "<root><场景信息><动目标><名称>示例</名称></动目标></场景信息></root>")
  await writeFile(path.join(template, "TrackLines/绥中测试.xml"), "<TrackLine><Info><keyPoints></keyPoints></Info></TrackLine>")
  for (const name of Object.keys(process.env)) {
    if (/^(AFSIM_|B4_|OPENAI_|LANGSMITH_|LANGCHAIN_)/.test(name)) delete process.env[name]
  }
  process.env.OPENAI_BASE_URL = "http://127.0.0.1:" + mock.address().port + "/v1"
  process.env.OPENAI_API_KEY = "test-secret"
  process.env.NO_PROXY = "127.0.0.1,localhost"
  process.env.B4_MODEL = "gpt-5-mini"
  const threadId = randomUUID()
  await seed(tmp,threadId)
  const reference = path.join(tmp, "afsim_doc/html/_sources/docs")
  await mkdir(reference, { recursive: true })
  await writeFile(path.join(reference, "clock.rst.txt"), "Clock\nfixture_only_excerpt")
  async function run(content, resume, thread = threadId, forwardedProps = {}, terminal = "RUN_FINISHED") {
    const response = await fetch(app.url + "/agui/%2Fafsim%23agent", {
      method: "POST", headers: { "content-type": "application/json", accept: "text/event-stream" },
      body: JSON.stringify({
        threadId: thread, runId: randomUUID(), state: {}, context: [], tools: [], forwardedProps,
        messages: content ? [{ id: randomUUID(), role: "user", content }] : [], resume,
      }),
    })
    const sse = await response.text()
    assert.equal(response.status, 200, sse)
    const events = sse.split("\n").filter(l => l.startsWith("data:")).map(l => JSON.parse(l.slice(5)))
    assert.equal(events.at(-1)?.type, terminal, sse.slice(-1500))
    assert.doesNotMatch(sse, /test-secret/)
    return events
  }
  const get = async suffix => (await fetch(app.url + "/threads/" + threadId + suffix)).json()
  const state = async () => summarizeCheckpoint(await get("/state"), threadId)
  app = await boot(tmp)
  let client = new B4HttpAgent({url:app.url+"/agui/%2Fafsim%23agent"})
  assert.equal((await client.getCapabilities()).humanInTheLoop.approvals,true)
  assert.equal((await fetch(app.url + "/healthz")).status, 200)
  assert.equal((await state()).title, "旧版测试消息")
  const scene = { title: "空场景", deployment: [], areas: [] }
  responses.push({ name: "write_todos", args: { todos: [{ content: "检查输入", status: "in_progress" }] } },
    { name: "previewScenario", args: scene }, "预览完成")
  const preview = await run("预览")
  assert.ok(requests[0].messages.some(m => m.role === "assistant" && m.content === "旧版回复"))
  assert.match(requests[0].messages[0].content, /AFSIM Planner/)
  assert.deepEqual(requests[0].tools.map(t=>t.function.name).sort(),
    ["addBlueForce","analyzeRun","createMetadata","getProjectState","previewScenario","readModule","readSkill","runScenario","searchBlueForce","task","updateMetadata","write_todos"])
  assert.ok(preview.some(e => e.type === "TEXT_MESSAGE_CONTENT" && e.delta.includes("预览完成")))
  assert.equal((await state()).project, null)
  assert.equal(requests.length, 3)
  assert.ok(requests[2].messages.some(m => m.role === "tool" && m.content.includes("检查输入")))
  assert.ok(requests[2].messages.some(m => m.role === "tool" && m.content.includes("persisted")))
  responses.push({name:"task",args:{subagent_type:"afsim-reference",description:"Look up Clock"}},
    {name:"searchReference",args:{query:"Clock",source:"docs"}},
    "内部摘要 clock.rst.txt:1", "资料来源 clock.rst.txt:1")
  const study = await run("请查阅 Clock 语法")
  assert.deepEqual(requests.at(-2).tools.map(t => t.function.name).sort(), ["listReference", "readReference", "searchReference"])
  assert.match(requests.at(-2).messages.at(-1).content, /fixture_only_excerpt/)
  assert.doesNotMatch(JSON.stringify(requests.at(-2).messages), /旧版测试消息/)
  assert.match(requests.at(-1).messages.at(-1).content, /内部摘要/)
  assert.doesNotMatch(JSON.stringify(requests.at(-1).messages), /fixture_only_excerpt/)
  assert.doesNotMatch(JSON.stringify(study.filter(e=>e.type==="TEXT_MESSAGE_CONTENT")), /内部摘要|fixture_only_excerpt/)
  assert.equal((await state()).project,null)
  const old = await run(null,[{interruptId:"old-approval",status:"resolved",payload:"deny"}],"old-pending")
  assert.ok(old.some(e => e.name === "b4.step" && e.value.status === "denied"))
  responses.push({ name: "readSkill", args: { name: "afsim-skill" } }, "已读取")
  await run("查看技能")
  assert.match(requests.at(-1).messages.at(-1).content, /AFSIM Skill/)
  responses.push({name:"createMetadata", args:scene}, "元数据已保存")
  const metadataEvents = await run("保存场景元数据")
  assert.ok(metadataEvents.some(e => e.type === "TOOL_CALL_RESULT" && JSON.parse(e.content).sceneRef))
  const metadataProject = (await state()).project
  assert.equal(metadataProject.scenarioId, null)
  assert.match(metadataProject.sceneRef, /^meta-/)
  assert.equal(metadataProject.scene.title, scene.title)
  responses.push(
    {name:"task", args:{subagent_type:"planner-agent",description:"读取元数据并调用规划 MCP"}},
    {name:"read_metadata", args:{}},
    {name:"discover_planner_tool", args:{}},
    {name:"plan_with_mcp", args:{arguments:{sceneMetadata:metadataProject.scene,objective:"验证元数据流程"}}},
    {name:"save_planning_plan", args:{title:"学习规划",intent:"验证元数据流程",constraints:"仅用于学习",tasks:[{name:"记录",goal:"记录仿真输入"}]}},
    "规划已保存",
  )
  const planningEvents = await run("开始规划")
  const planReceipt = JSON.parse(planningEvents.find(e =>
    e.type === "TOOL_CALL_RESULT" && e.content.includes("metadataRef")).content)
  assert.equal(planReceipt.metadataRef, metadataProject.sceneRef)
  assert.equal(planReceipt.plannerMcp.tool, "plan_project")
  assert.match(planReceipt.plannerMcp.result.constraints, new RegExp(metadataProject.sceneRef))
  assert.equal(JSON.parse(await readFile(path.join(tmp,"workspace",planReceipt.planPath,"meta.json"),"utf8")).sceneRef,
    metadataProject.sceneRef)
  const authorStart = requests.length
  const entry = "# authored-fixture\ninclude_once config/time.txt\n"
  responses.push(
    {name:"task", args:{subagent_type:"afsim-agent",description:"保存一个计时工程"}},
    {name:"read_metadata",args:{}},
    {name:"lookup_reference",args:{question:"Clock"}},
    {name:"searchReference",args:{query:"Clock",source:"docs"}},
    "写入参考 clock.rst.txt:1",
    {name:"write_file", args:{path:"scenario.txt",content:entry}},
    {name:"write_file", args:{path:"config/time.txt",content:"end_time 9 sec\n"}},
    {name:"edit_file", args:{path:"config/time.txt",old:"9 sec",new:"10 sec"}},
    {name:"finish_project", args:{summary:"计时学习工程"}},
    "工程已保存",
    "已保存",
  )
  const authored = await run("保存")
  const writer = requests[authorStart+1]
  assert.deepEqual(writer.tools.map(t=>t.function.name).sort(),
    ["configure_sensor_coverage","edit_file","finish_project","list_files","list_skill_files","load_version","lookup_reference","read_file","read_metadata","read_module","read_simulation_log","read_skill","remove_file","run_simulation","write_file"])
  assert.doesNotMatch(JSON.stringify(writer.messages), /旧版测试消息/)
  const referenceRequest = requests.slice(authorStart).find(request =>
    JSON.stringify(request.tools.map(t=>t.function.name).sort()) === '["listReference","readReference","searchReference"]')
  assert.ok(referenceRequest)
  assert.doesNotMatch(JSON.stringify(referenceRequest.messages), /保存一个计时工程|旧版测试消息/)
  assert.ok(requests.slice(authorStart).some(request =>
    request.messages.at(-1)?.content?.includes("写入参考")))
  assert.doesNotMatch(JSON.stringify(authored), /写入参考|fixture_only_excerpt/)
  assert.ok(authored.some(e=>e.name==="b4.step" && e.value.label.includes("AFSIM 工程已保存")))
  const receipt = JSON.parse(authored.find(e=>e.type==="TOOL_CALL_RESULT").content)
  assert.equal(receipt.ok,true)
  assert.equal(receipt.endTimeSeconds,10)
  assert.equal(await readFile(path.join(tmp,"workspace",receipt.scenarioPath,"scenario.txt"),"utf8"),entry)
  const scenarioFiles = await get(`/scenarios/${receipt.scenarioId}/files`)
  assert.equal(scenarioFiles.files["scenario.txt"], entry)
  const { project } = await state()
  assert.equal(project.sceneRef, metadataProject.sceneRef)
  assert.equal(project.scenarioId,receipt.scenarioId)
  assert.equal(project.title, scene.title)
  assert.ok(project.scenarioId)
  assert.ok((await get("/events")).events.some(e => e.type === "TOOL_CALL_START"))
  responses.push(
    {name:"task",args:{subagent_type:"planner-agent",description:"读取场景并另存新的工程规划"}},
    {name:"read_metadata",args:{}},
    {name:"discover_planner_tool",args:{}},
    {name:"plan_with_mcp",args:{arguments:{sceneMetadata:metadataProject.scene,objective:"检查工程结构"}}},
    {name:"save_planning_plan",args:{title:"新计划",intent:"记录",constraints:"",tasks:[{name:"观察"}]}},
    "已保存",
  )
  await run("保存计划")
  assert.equal((await state()).stage, "plan")
  const plan = { title: "新计划", intent: "记录", constraints: "", tasks: [{ name: "观察" }] }

  if (process.platform === "win32") {
    // Auto-run simulation without blocking approval interrupt
    responses.push({ name: "runScenario", args: { scenarioId: project.scenarioId, strategy: "第 1 轮自动策略" } }, "仿真完成")
    const executed = await run("自动运行想定")
    const [record] = (await state()).project.runs
    assert.ok(record, JSON.stringify(executed.filter(e => e.type === "TOOL_CALL_RESULT")))
    assert.equal(record.status, "succeeded")
    assert.equal(record.afsimVersion, "1.2.3")
    assert.equal(await readFile(path.join(tmp,"workspace",record.projectEntryPath),"utf8"),entry)
    assert.equal(await readFile(path.join(tmp,"workspace",path.dirname(record.projectEntryPath),"config/time.txt"),"utf8"),"end_time 10 sec\n")
    const logRes = await get(`/runs/${record.runId}/logs?stream=stdout`)
    assert.equal(logRes.available, true)
    assert.ok(logRes.lines.some(l => l.includes("WSF Version: 1.2.3")))

    // Delegate to independent analysis-agent subagent
    responses.push(
      { name: "task", args: { subagent_type: "analysis-agent", description: `分析运行 ${record.runId}` } },
      { name: "read_run_context", args: { runId: record.runId } },
      {
        name: "save_analysis",
        args: {
          runId: record.runId,
          verdict: "not_met",
          analysisSummary: "未产生预期交战事件",
          failureReason: "策略缺少有效交战接近路线",
          advice: "下一轮改用侧翼迂回接近路线",
          shouldIterate: true,
          objectives: [{ goal: "观察", status: "not_met", detail: "无命中事件", evidence: "stdout.log:1" }],
        },
      },
      "分析完成，建议进入下一轮",
    )
    const analyzed = await run("分析运行结果")
    assert.ok(analyzed.some(e => e.name === "b4.step" && e.value.label.includes("结果分析")))
    const [iteration] = (await state()).project.iterations
    assert.deepEqual(iteration.plan, plan)
    assert.equal(iteration.verdict, "not_met")
    assert.equal(iteration.shouldIterate, true)
    assert.match(iteration.advice, /迂回/)

    // Revise strategy in iteration 2 using planner-agent reading iteration history
    responses.push(
      {name:"task",args:{subagent_type:"planner-agent",description:"读取历史分析并修订计划"}},
      {name:"read_metadata",args:{}},
      {name:"read_iteration_history",args:{}},
      {name:"discover_planner_tool",args:{}},
      {name:"plan_with_mcp",args:{arguments:{sceneMetadata:metadataProject.scene,objective:"修订学习计划"}}},
      {name:"save_planning_plan",args:{...plan,title:"修订",strategy:"迂回策略",revisionNotes:"根据上轮分析调整"}},
      "已修订",
    )
    await run("修改计划")
    const revision = (await state()).project
    assert.equal(revision.plan.title, "修订")
    assert.equal(revision.iterations[0].plan.title, "新计划")

    // Verify in-flight cancellation during auto-run simulation
    await writeFile(path.join(tmp,"wait-for-cancel"),"")
    responses.push({ name: "runScenario", args: { scenarioId: project.scenarioId } })
    const running = run("测试运行中取消")
    let pid
    for (let i=0; i<100 && !pid; i++) {
      await delay(50)
      pid = Number(await readFile(path.join(tmp,"child-pid"),"utf8").catch(()=> ""))
    }
    assert.ok(pid, "fixture process must start before cancellation")
    assert.equal((await fetch(app.url+"/threads/"+threadId+"/cancel",{method:"POST"})).status,200)
    const stopped = await running
    assert.equal(stopped.at(-1).outcome.type,"cancelled")
    assert.ok(stopped.some(e=>e.name==="b4.step" && e.value.status==="cancelled"))
    assert.throws(()=>process.kill(pid,0),{code:"ESRCH"})
    assert.equal((await state()).project.runs[0].status,"cancelled")
    responses.push("可以继续")
    const next = await run("继续对话")
    assert.ok(next.some(e=>e.delta==="可以继续"))
    const context = requests.at(-1).messages
    for (const message of context) {
      for (const call of message.tool_calls ?? []) {
        assert.ok(context.some(m=>m.tool_call_id===call.id), "unanswered tool call after cancellation")
      }
    }
  }
  const other = randomUUID()
  responses.push({ name: "addBlueForce", args: { name: "标记", platformType: "synthetic", lat: 0, lon: 0 } },
    { name: "searchBlueForce", args: { platformType: "synthetic" } }, "检索完成")
  await run("新增后检索", undefined, other)
  assert.match(requests.at(-1).messages.at(-1).content, /synthetic/)
  assert.ok(!requests.at(-1).messages.some(m => m.content === "保存计划"))
  const schema = { type: "object", properties: { ok: { type: "boolean" } }, required: ["ok"], additionalProperties: false }
  responses.push('{"ok":true}')
  await run("结构化回答", undefined, other, { responseSchema: schema })
  assert.deepEqual(requests.at(-1).response_format?.json_schema?.schema, schema)
  responses.push("mock-error")
  const failed = await run("模型异常", undefined, other, {}, "RUN_ERROR")
  assert.match(failed.at(-1).message, /401/)
  responses.push("mock-stream")
  const controller = new AbortController()
  const timeout = AbortSignal.timeout(10000)
  const cancelled = once(mock, "cancelled", { signal: timeout })
  const response = await fetch(app.url + "/agui/%2Fafsim%23agent", {
    method: "POST", headers: { "content-type": "application/json", accept: "text/event-stream" },
    signal: AbortSignal.any([controller.signal, timeout]),
    body: JSON.stringify({ threadId: randomUUID(), runId: randomUUID(), state: {}, context: [], tools: [],
      forwardedProps: {}, messages: [{ id: randomUUID(), role: "user", content: "测试取消" }] }),
  })
  let streamed = ""
  for await (const chunk of response.body.pipeThrough(new TextDecoderStream())) {
    streamed += chunk
    if (streamed.includes("开始流式响应")) { controller.abort(); break }
  }
  assert.match(streamed, /开始流式响应/)
  await cancelled
  client = new B4HttpAgent({url:app.url+"/agui/%2Fafsim%23agent",threadId:randomUUID()})
  client.addMessage({id:randomUUID(),role:"user",content:"客户端验证"})
  responses.push({name:"searchBlueForce",args:{}}, "已查询")
  await client.runAgent()
  assert.equal(client.messages.at(-1).content,"已查询")
  await removeProjectData(threadId, tmp, app.url)
  assert.equal((await fetch(app.url + "/threads/" + threadId)).status, 404)
  assert.equal((await fetch(app.url + "/threads/" + other)).status, 200)
  for (const [file, table, key] of [[".b4/threads.sqlite","threads","thread_id"],
    [".b4/checkpoints.sqlite","checkpoints","thread_id"],[".deep-agent/graph.sqlite","checkpoints","thread_id"],
    [".deep-agent/events.sqlite","threads","key"]]) {
    const db = new DatabaseSync(path.join(tmp,file),{readOnly:true})
    assert.equal(db.prepare("SELECT COUNT(*) n FROM "+table+" WHERE "+key+" LIKE ?").get("%"+threadId).n,0)
    db.close()
  }
})
