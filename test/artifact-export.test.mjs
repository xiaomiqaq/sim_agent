import assert from "node:assert/strict"
import { mkdir, mkdtemp, readFile, readdir, realpath, rm, writeFile } from "node:fs/promises"
import os from "node:os"
import path from "node:path"
import { test } from "node:test"
import { exportArtifact } from "../server/src/lib/artifact-export.ts"

test("exports completed versions without overwriting them or changing workspace data", async () => {
  const original = process.cwd()
  const temp = await mkdtemp(path.join(os.tmpdir(), "b4-artifact-"))
  const oldPlans = process.env.AFSIM_PLAN_OUTPUT_DIR
  const oldScenes = process.env.AFSIM_SCENARIO_OUTPUT_DIR
  try {
    process.chdir(temp)
    const plan = "projects/exampleOwner/Thread_1/plans/version-1"
    const scene = "projects/exampleOwner/Thread_1/scenarios/version-2"
    const planJson = path.join("workspace", plan, "plan.json")
    const sceneXml = path.join("workspace", scene, "TrackLines", "sample.xml")
    delete process.env.AFSIM_PLAN_OUTPUT_DIR
    assert.deepEqual(await exportArtifact("plans", plan), {})
    await mkdir(path.dirname(planJson), { recursive: true })
    await mkdir(path.dirname(sceneXml), { recursive: true })
    await writeFile(planJson, "{}\n")
    await writeFile(sceneXml, "<sample/>")

    await mkdir("Plans with spaces")
    await mkdir("Scenes")
    const plans = await realpath("Plans with spaces")
    const scenes = await realpath("Scenes")
    process.env.AFSIM_PLAN_OUTPUT_DIR = plans
    process.env.AFSIM_SCENARIO_OUTPUT_DIR = scenes
    const exportedPlan = await exportArtifact("plans", plan)
    const exportedScene = await exportArtifact("scenarios", scene)
    assert.equal(exportedPlan.exportPath, path.join(plans, plan))
    assert.equal(exportedScene.exportPath, path.join(scenes, scene))
    assert.equal(await readFile(path.join(exportedPlan.exportPath, "plan.json"), "utf8"), "{}\n")
    assert.equal(await readFile(path.join(exportedScene.exportPath, "TrackLines", "sample.xml"), "utf8"), "<sample/>")

    assert.match((await exportArtifact("plans", plan)).exportWarning, /导出失败/)
    assert.deepEqual(await readdir(path.dirname(exportedPlan.exportPath)), ["version-1"])
    assert.match(
      (await exportArtifact("scenarios", "projects/exampleOwner/../scenarios/version-2")).exportWarning,
      /版本路径无效/,
    )
    process.env.AFSIM_SCENARIO_OUTPUT_DIR = path.join(temp, "missing")
    assert.match((await exportArtifact("scenarios", scene)).exportWarning, /目录不存在/)
    assert.equal(await readFile(sceneXml, "utf8"), "<sample/>")
  } finally {
    process.chdir(original)
    if (oldPlans === undefined) delete process.env.AFSIM_PLAN_OUTPUT_DIR
    else process.env.AFSIM_PLAN_OUTPUT_DIR = oldPlans
    if (oldScenes === undefined) delete process.env.AFSIM_SCENARIO_OUTPUT_DIR
    else process.env.AFSIM_SCENARIO_OUTPUT_DIR = oldScenes
    await rm(temp, { recursive: true, force: true })
  }
})
