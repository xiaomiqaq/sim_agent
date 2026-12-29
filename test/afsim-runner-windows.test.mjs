import assert from "node:assert/strict"
import { existsSync } from "node:fs"
import { mkdir, mkdtemp, readFile, readdir, rm, stat, writeFile } from "node:fs/promises"
import { createHash } from "node:crypto"
import os from "node:os"
import path from "node:path"
import { test } from "node:test"
import { executeScenario, isWindowsExecutable, resolveWindowsStaging, toWindowsPath } from "../server/src/lib/afsim-runner.ts"

test("isWindowsExecutable matches .exe case-insensitively", () => {
  assert.equal(isWindowsExecutable("/mnt/c/x/mission.exe"), true)
  assert.equal(isWindowsExecutable("/mnt/c/x/MISSION.EXE"), true)
  assert.equal(isWindowsExecutable("/opt/x/mission"), false)
})

test("toWindowsPath translates /mnt drive paths only", () => {
  assert.equal(toWindowsPath("/mnt/c/x/y.txt"), "C:\\x\\y.txt")
  assert.equal(toWindowsPath("/mnt/d"), "D:\\")
  assert.equal(toWindowsPath("/mnt/c/a b/c.txt"), "C:\\a b\\c.txt")
  assert.equal(toWindowsPath("/home/z/x"), null)
})

test("resolveWindowsStaging prefers AFSIM_WINDOWS_RUN_DIR then the executable drive", () => {
  const saved = process.env.AFSIM_WINDOWS_RUN_DIR
  const configuredStage = process.platform === "win32" ? "D:\\stage dir" : "/mnt/d/stage dir"
  const defaultStage = process.platform === "win32" ? "C:\\b4run-afsim-runs" : "/mnt/c/b4run-afsim-runs"
  try {
    process.env.AFSIM_WINDOWS_RUN_DIR = "/mnt/d/stage dir"
    assert.equal(resolveWindowsStaging("/mnt/c/bin/mission.exe"), configuredStage)
    delete process.env.AFSIM_WINDOWS_RUN_DIR
    assert.equal(resolveWindowsStaging("/mnt/c/bin/mission.exe"), defaultStage)
    assert.throws(() => resolveWindowsStaging("/opt/mission.exe"), /AFSIM_WINDOWS_RUN_DIR/)
    process.env.AFSIM_WINDOWS_RUN_DIR = "/home/z/stage"
    assert.throws(() => resolveWindowsStaging("/mnt/c/bin/mission.exe"), /AFSIM_WINDOWS_RUN_DIR/)
  } finally {
    if (saved === undefined) delete process.env.AFSIM_WINDOWS_RUN_DIR
    else process.env.AFSIM_WINDOWS_RUN_DIR = saved
  }
})

const interopExe = "/mnt/c/Windows/System32/cmd.exe"
const stagingCandidates = ["/mnt/c/Users/Public/b4run-afsim-runs-test", "/mnt/c/b4run-afsim-runs-test"]

async function probeStagingRoot() {
  if (!existsSync(interopExe)) return null
  for (const candidate of stagingCandidates) {
    if (await stat(candidate).then(() => true, () => false)) return candidate
    try {
      await mkdir(candidate)
      return candidate
    } catch {}
  }
  return null
}

test("runs a Windows executable with translated paths when interop is available", async (t) => {
  const stagingRoot = await probeStagingRoot()
  if (!stagingRoot) return t.skip("no writable Windows-visible staging directory")

  const previousCwd = process.cwd()
  const savedEnv = {}
  for (const name of ["AFSIM_MISSION_EXE", "AFSIM_WINDOWS_RUN_DIR", "AFSIM_SCENARIO_CHECK_EXE", "AFSIM_SCENARIO_OUTPUT_DIR"]) {
    savedEnv[name] = process.env[name]
  }
  const temp = await mkdtemp(path.join(os.tmpdir(), "b4-winrun-"))
  const workspace = path.join(temp, "workspace")
  const resolve = (file) => path.join(workspace, file)
  const fs = {
    readFile: (file) => readFile(resolve(file), "utf8"),
    writeFile: async (file, data) => {
      const target = resolve(file)
      await mkdir(path.dirname(target), { recursive: true })
      await writeFile(target, data)
    },
  }
  const owner = createHash("sha256").update("synthetic").digest("hex").slice(0, 16)
  const base = `projects/${owner}/winrun-interop`
  const project = {
    projectId: "winrun-interop",
    title: "Windows interop",
    stage: "plan",
    scene: { platforms: [{ name: "观测站", side: "red", lat: 30, lon: 122, alt_m: 0, speed: 0, stationary: true }] },
    plan: null,
    scenarioPath: `${base}/scenarios/v1`,
    scenarioId: "v1",
    planPath: null,
    runs: [],
    iterations: [],
    updatedAt: new Date().toISOString(),
  }
  try {
    process.chdir(temp)
    process.env.AFSIM_MISSION_EXE = interopExe
    process.env.AFSIM_WINDOWS_RUN_DIR = stagingRoot
    delete process.env.AFSIM_SCENARIO_CHECK_EXE
    delete process.env.AFSIM_SCENARIO_OUTPUT_DIR
    await fs.writeFile(`${base}/project.json`, JSON.stringify(project, null, 2) + "\n")
    await fs.writeFile(`${base}/scenarios/v1/afsim-scene.json`, JSON.stringify(project.scene, null, 2) + "\n")
    const ctx = { threadId: "winrun-interop", principal: { id: "synthetic" }, fs, signal: new AbortController().signal }

    const { result } = await executeScenario(ctx, { scenarioId: "v1" })
    assert.ok(["succeeded", "failed"].includes(result.status), `unexpected status ${result.status}`)

    const runsDir = resolve(`${base}/scenarios/v1/runs`)
    const [runName] = await readdir(runsDir)
    const runDir = path.join(runsDir, runName)
    const manifest = JSON.parse(await readFile(path.join(runDir, "manifest.json"), "utf8"))
    assert.equal(manifest.execDir, path.join(stagingRoot, base, "scenarios/v1/runs", runName))
    assert.equal(manifest.scenarioId, "v1")
    assert.match(manifest.command[2], /^[A-Z]:\\/, "mission argument must be a Windows drive path")
    assert.equal(manifest.command[2], toWindowsPath(path.join(manifest.execDir, "scenario.txt")))

    // Inputs were written to the Windows-visible staging directory.
    await stat(path.join(manifest.execDir, "scenario.txt"))
    // The complete run record was copied back into the B4 workspace.
    const scenarioText = await readFile(path.join(runDir, "scenario.txt"), "utf8")
    assert.match(scenarioText, /include_once/)
    await stat(path.join(runDir, "stdout.log"))
    const output = await readFile(path.join(runDir, "stdout.log"), "utf8")
      + await readFile(path.join(runDir, "stderr.log"), "utf8")
    assert.ok(output.length > 0, "the Windows process should produce output through interop")
    // The project records the finished round.
    const saved = JSON.parse(await fs.readFile(`${base}/project.json`))
    assert.equal(saved.iterations.length, 1)
  } finally {
    process.chdir(previousCwd)
    for (const [name, value] of Object.entries(savedEnv)) {
      if (value === undefined) delete process.env[name]
      else process.env[name] = value
    }
    await rm(temp, { recursive: true, force: true })
    await rm(path.join(stagingRoot, base), { recursive: true, force: true }).catch(() => {})
  }
})
