import { test } from "node:test"
import assert from "node:assert/strict"
import { mkdtemp, mkdir, readFile, realpath, rm, writeFile, access } from "node:fs/promises"
import os from "node:os"
import path from "node:path"
import { createHash } from "node:crypto"
import { parseEnv } from "node:util"
import { removeProjectData } from "../web/lib/project-deletion.ts"

const owner = createHash("sha256").update("local").digest("hex").slice(0, 16)
const guardFetch = (server, next) => async (url, options) => {
  if (url.endsWith("/__afsim_delete_guard__")) {
    const env = parseEnv(await readFile(path.join(server,".env"), "utf8"))
    return Response.json({error:"afsim_delete_guard_v1",root:createHash("sha256").update(await realpath(server)).digest("hex"),settings:{plan:env.AFSIM_PLAN_OUTPUT_DIR ?? "",scenario:env.AFSIM_SCENARIO_OUTPUT_DIR ?? "",windowsRun:"",mission:""}}, {status:404})
  }
  return next(url, options)
}
const exists = (p) => access(p).then(() => true, () => false)
async function fixture(fn) {
  const root = await mkdtemp(path.join(os.tmpdir(), "project-delete-"))
  try {
    const server = path.join(root, "server"), exportRoot = path.join(root, "export")
    await mkdir(path.join(server, ".b4"), { recursive: true })
    await mkdir(exportRoot, { recursive: true })
    await writeFile(path.join(server, "package.json"), JSON.stringify({ name: "afsim-planner-b4-server" }))
    await writeFile(path.join(server, ".env"), `AFSIM_PLAN_OUTPUT_DIR="${exportRoot}"\nAFSIM_SCENARIO_OUTPUT_DIR="${exportRoot}"\n`)
    for (const base of [path.join(server, "workspace"), exportRoot]) for (const id of ["chosen", "other"]) {
      const dir = path.join(base, "projects", owner, id)
      await mkdir(dir, { recursive: true }); await writeFile(path.join(dir, "project.json"), id)
    }
    await fn({server, exportRoot})
  } finally { await rm(root, { recursive: true, force: true }) }
}

test("cleans only selected project after successful B4 delete, including exports", () => fixture(async ({server, exportRoot}) => {
  let deleted = false
  const backend = async (_url, options) => options.method === "DELETE" ? (deleted = true, new Response(null, {status: 204})) : Response.json({status:"idle"})
  await removeProjectData("chosen", server, "http://127.0.0.1:3003", guardFetch(server, backend))
  assert.ok(deleted)
  for (const root of [path.join(server, "workspace"), exportRoot]) {
    assert.equal(await exists(path.join(root, "projects", owner, "chosen")), false)
    assert.equal(await readFile(path.join(root, "projects", owner, "other", "project.json"), "utf8"), "other")
  }
  assert.ok(await exists(path.join(server, ".b4", "project-deletions", "chosen.json")))
}))

test("busy project is not deleted", () => fixture(async ({server}) => {
  await assert.rejects(removeProjectData("chosen", server, "http://localhost:3003", guardFetch(server, async () => Response.json({status:"busy"}))), /正在运行/)
  assert.ok(await exists(path.join(server, "workspace", "projects", owner, "chosen")))
  assert.equal(await exists(path.join(server, ".b4", "project-deletions", "chosen.json")), false)
}))

test("failed B4 delete keeps artifacts and can retry", () => fixture(async ({server}) => {
  await assert.rejects(removeProjectData("chosen", server, "http://localhost:3003", guardFetch(server, async (_url, options) => options.method === "DELETE" ? new Response(null,{status:500}) : Response.json({status:"idle"}))))
  assert.ok(await exists(path.join(server, "workspace", "projects", owner, "chosen")))
  await removeProjectData("chosen", server, "http://localhost:3003", guardFetch(server, async () => new Response(null,{status:404})))
  assert.equal(await exists(path.join(server, "workspace", "projects", owner, "chosen")), false)
}))

test("rejects traversal and remote backend", () => fixture(async ({server}) => {
  await assert.rejects(removeProjectData("../other", server, "http://localhost:3003"))
  await assert.rejects(removeProjectData("chosen", server, "http://example.com:3003"))
}))

test("refuses cleanup when the backend guard does not identify this installation", () => fixture(async ({server}) => {
  await assert.rejects(removeProjectData("chosen", server, "http://localhost:3003", async () => new Response(null,{status:404})), /保护未就绪/)
  assert.ok(await exists(path.join(server, "workspace", "projects", owner, "chosen")))
}))

test("run-in-flight conflict retains all data and permits retry", () => fixture(async ({server}) => {
  const backend = guardFetch(server, async (_url, options) => options.method === "DELETE" ? new Response(null,{status:409}) : Response.json({status:"idle"}))
  await assert.rejects(removeProjectData("chosen", server, "http://localhost:3003", backend), /正在运行/)
  assert.ok(await exists(path.join(server, "workspace", "projects", owner, "chosen")))
  assert.equal(await exists(path.join(server, ".b4", "project-deletions", "chosen.json")), false)
}))
