import assert from "node:assert/strict"
import { mkdtemp, readdir, rm } from "node:fs/promises"
import os from "node:os"
import path from "node:path"
import { test } from "node:test"
import { executeScenario } from "../server/src/lib/afsim-runner.ts"

test("rejects moving routes that collapse to a single coordinate before creating a run", async () => {
  const previousCwd = process.cwd()
  const previousMission = process.env.AFSIM_MISSION_EXE
  const temp = await mkdtemp(path.join(os.tmpdir(), "b4-route-"))
  try {
    process.chdir(temp)
    process.env.AFSIM_MISSION_EXE = process.execPath
    const project = {
      projectId: "route-test",
      scenarioPath: "projects/synthetic/route-test/scenarios/fixture",
      scene: { platforms: [{
        name: "测试标记", side: "white", archetype: "ground", lat: 0, lon: 0, alt_m: 0, speed: 1,
        track: [{ lat: 0.00001, lon: 0 }, { lat: -0.00001, lon: 0 }],
      }] },
      runs: [],
      iterations: [],
    }
    const ctx = {
      threadId: project.projectId,
      signal: new AbortController().signal,
      fs: { readFile: async () => JSON.stringify(project) },
    }
    await assert.rejects(executeScenario(ctx, {}), /测试标记.*第 1、2 个航点.*重合/)
    assert.deepEqual(await readdir(temp), [])
  } finally {
    process.chdir(previousCwd)
    if (previousMission === undefined) delete process.env.AFSIM_MISSION_EXE
    else process.env.AFSIM_MISSION_EXE = previousMission
    await rm(temp, { recursive: true, force: true })
  }
})
