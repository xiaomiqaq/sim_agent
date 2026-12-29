import { createHash } from "node:crypto"
import { lstat, mkdir, readFile, realpath, rm, writeFile } from "node:fs/promises"
import path from "node:path"

const ID = /^[A-Za-z0-9_-]{1,100}$/
const OWNER = createHash("sha256").update("local").digest("hex").slice(0, 16)
type Root = { path: string; required: boolean }
type Journal = { version: 1; threadId: string; roots: Root[] }

/** Reject symlinked components; only delete the selected owner/thread subtree. */
async function projectDirectory(root: Root, threadId: string) {
  let canonical: string
  try { canonical = await realpath(root.path) }
  catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT" && !root.required) return null; throw error }
  let current = canonical
  for (const name of ["projects", OWNER, threadId]) {
    current = path.join(/*turbopackIgnore: true*/ current, name)
    try {
      const entry = await lstat(current)
      if (!entry.isDirectory() || entry.isSymbolicLink()) throw new Error("工程路径包含链接或不是目录，已停止删除")
    } catch (error) { if ((error as NodeJS.ErrnoException).code === "ENOENT") return null; throw error }
  }
  return current
}

type Settings = { plan: string; scenario: string; windowsRun: string; mission: string }
function readSettings(serverRoot: string, settings: Settings) {
  const roots: Root[] = [{ path: path.join(serverRoot, "workspace"), required: false }]
  for (const [name, value] of Object.entries({ AFSIM_PLAN_OUTPUT_DIR: settings.plan, AFSIM_SCENARIO_OUTPUT_DIR: settings.scenario, AFSIM_WINDOWS_RUN_DIR: settings.windowsRun })) {
    if (value.trim()) {
      if (!path.isAbsolute(value.trim())) throw new Error(`${name} 不是绝对路径，无法安全删除`)
      roots.push({ path: path.resolve(value.trim()), required: true })
    }
  }
  if (!settings.windowsRun.trim() && /\.exe$/i.test(settings.mission.trim())) {
    const configured = settings.mission.trim()
    const wslPath = configured.replace(/\\/g, "/").match(/^\/mnt\/([a-zA-Z])(?:\/|$)/)
    const staging = process.platform === "win32"
      ? path.join(path.parse(wslPath ? `${wslPath[1]!.toUpperCase()}:\\` : path.resolve(configured)).root, "b4run-afsim-runs")
      : wslPath ? `/mnt/${wslPath[1]}/b4run-afsim-runs` : null
    if (staging) roots.push({ path: staging, required: false })
  }
  return [...new Map(roots.map((root) => [root.path, root])).values()]
}

export async function removeProjectData(threadId: string, serverRoot: string, backend: string, fetcher: typeof fetch = fetch) {
  if (!ID.test(threadId)) throw new Error("无效的工程标识")
  const url = new URL(backend)
  if (!["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) || url.protocol !== "http:") throw new Error("只能清理本机 B4 服务的数据")
  if (process.env.B4_INTERNAL_TOKEN) throw new Error("当前鉴权配置暂不支持删除工程数据")
  const server = await realpath(serverRoot)
  const manifest = JSON.parse(await readFile(path.join(server, "package.json"), "utf8")) as { name?: string }
  if (manifest.name !== "afsim-planner-b4-server") throw new Error("找不到对应的本地工程服务目录")
  const guard = await fetcher(`${backend.replace(/\/+$/, "")}/threads/__afsim_delete_guard__`, { cache: "no-store" })
  const guardBody = await guard.json().catch(() => null) as { error?: string; root?: string; settings?: Settings } | null
  const fingerprint = createHash("sha256").update(server).digest("hex")
  if (guard.status !== 404 || guardBody?.error !== "afsim_delete_guard_v1" || guardBody.root !== fingerprint || !guardBody.settings || ![guardBody.settings.plan, guardBody.settings.scenario, guardBody.settings.windowsRun, guardBody.settings.mission].every((item) => typeof item === "string")) throw new Error("后端删除保护未就绪，请更新并重启 B4 服务")
  const journalRoot = path.join(server, ".b4", "project-deletions")
  await mkdir(journalRoot, { recursive: true })
  const journalFile = path.join(journalRoot, `${threadId}.json`)
  let journal: Journal | undefined
  try {
    const item = await lstat(journalFile)
    if (!item.isFile() || item.isSymbolicLink()) throw new Error("删除记录无效")
    journal = JSON.parse(await readFile(journalFile, "utf8")) as Journal
    if (journal.version !== 1 || journal.threadId !== threadId || !Array.isArray(journal.roots) || !journal.roots.every((root) => !!root && typeof root.path === "string" && path.isAbsolute(root.path) && typeof root.required === "boolean")) throw new Error("删除记录无效")
  } catch (error) { if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error }
  const threadUrl = `${backend.replace(/\/+$/, "")}/threads/${encodeURIComponent(threadId)}`
  const get = await fetcher(threadUrl, { cache: "no-store" })
  if (get.status !== 404 && !get.ok) throw new Error("无法确认工程会话的访问权限")
  if (!journal && get.status === 404) {
    const roots = readSettings(server, guardBody.settings)
    for (const root of roots) if (await projectDirectory(root, threadId)) throw new Error("会话不存在但工程目录仍有数据，无法自动确认归属")
    return
  }
  if (!journal) {
    journal = { version: 1, threadId, roots: readSettings(server, guardBody.settings) }
    await writeFile(journalFile, JSON.stringify(journal), { flag: "wx", mode: 0o600 })
  }
  if (get.ok) {
    const thread = await get.json() as { status?: string }
    if (thread.status === "busy") { await rm(journalFile, { force: true }); throw new Error("工程正在运行，请停止运行后重试") }
    const result = await fetcher(threadUrl, { method: "DELETE", cache: "no-store" })
    if (!result.ok) {
      if ([403, 404, 409].includes(result.status)) await rm(journalFile, { force: true })
      throw new Error(result.status === 409 ? "工程正在运行，请停止运行后重试" : "会话删除失败，请重试")
    }
  }
  for (const root of journal.roots) {
    const directory = await projectDirectory(root, threadId)
    if (directory) await rm(directory, { recursive: true, force: true })
  }
  // Retain the marker as a tombstone so stale clients cannot recreate this thread.
}
