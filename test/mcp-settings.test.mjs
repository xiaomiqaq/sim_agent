import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { once } from "node:events"
import { mkdtemp, rm } from "node:fs/promises"
import path from "node:path"
import { test } from "node:test"
import { fileURLToPath } from "node:url"
import * as proxy from "../web/app/api/settings/mcp/route.ts"

const root = fileURLToPath(new URL("../", import.meta.url))
const origin = "http://127.0.0.1:3011"

async function request(method, draft, headers = {}) {
  const req = new Request(origin + "/api/settings/mcp", {
    method,
    headers: { origin, host: "127.0.0.1:3011", "content-type": "application/json", ...headers },
    body: draft && JSON.stringify(draft),
  })
  const result = await proxy[method](req)
  assert.equal(result.headers.get("cache-control"), "no-store")
  return {status: result.status, data: await result.json()}
}

test("MCP settings reject remote origins, hosts and non-JSON changes", async () => {
  assert.equal((await request("POST", {}, {origin:"https://external.test"})).status, 403)
  assert.equal((await request("GET", undefined, {host:"external.test"})).status, 403)
  assert.equal((await request("PUT", {}, {"content-type":"text/plain"})).status, 415)
})

test("workbench proxy tests, persists and restores a local MCP connection", {timeout: 55000}, async t => {
  const dir = await mkdtemp(path.join(root, "deep_agent/fixture-"))
  const python = path.join(root, "deep_agent/.venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python")
  const env = {...process.env}
  for (const key of Object.keys(env)) if (/^(AFSIM_|B4_|OPENAI_|LANGSMITH_|LANGCHAIN_)/.test(key)) delete env[key]
  env.AFSIM_MCP_MODE = "demo"
  const child = spawn(python, ["-m","deep_agent.fixture_host", dir], {cwd: root, windowsHide:true, env})
  const exit = once(child, "exit")
  const ready = Promise.withResolvers()
  child.stderr.setEncoding("utf8").on("data", line => {
    const url = line.match(/http:\/\/127\.0\.0\.1:\d+/)?.[0]
    if (url) ready.resolve(url)
    else process.stderr.write(line)
  })
  t.after(async () => {
    child.kill()
    await exit
    await rm(dir, {recursive:true, force:true, maxRetries:3})
  })
  const url = await Promise.race([ready.promise,exit])
  assert.equal(typeof url,"string")
  process.env.B4_SERVER_URL = url
  delete process.env.B4_INTERNAL_TOKEN
  assert.equal((await request("GET")).data.source,"env")
  const draft = {mode:"http",url:"http://127.0.0.1:8808/mcp",tool:"study_clock"}
  if (process.platform === "win32") draft.token = "synthetic-token"
  const saved = await request("PUT", draft)
  assert.equal(saved.status,200)
  assert.equal(saved.data.hasToken, Boolean(draft.token))
  assert.doesNotMatch(JSON.stringify(saved), /synthetic-token/)
  assert.equal((await request("POST", {mode:"demo"})).data.tool, "plan_sampling")
  assert.deepEqual((await request("GET")).data,saved.data)
  assert.equal((await request("PUT", {mode:"off"})).data.mode,"off")
  assert.equal((await request("GET")).data.mode,"off")
  assert.equal((await request("DELETE")).data.mode,"demo")
  assert.equal((await request("GET")).data.source,"env")
})
