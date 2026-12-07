import assert from "node:assert/strict"
import { mkdir, mkdtemp, readFile, readdir, rm, stat, writeFile } from "node:fs/promises"
import os from "node:os"
import path from "node:path"
import { test } from "node:test"
import generateScenario from "../server/src/app/afsim/tools/generateScenario.ts"

test("saves and exports empty and stationary scenes from a synthetic XML template", async () => {
  const previousCwd = process.cwd()
  const previousOutput = process.env.AFSIM_SCENARIO_OUTPUT_DIR
  const temp = await mkdtemp(path.join(os.tmpdir(), "b4-scene-"))
  const workspace = path.join(temp, "workspace")
  const output = path.join(temp, "export")
  const resolve = (file) => path.join(workspace, file)
  const fs = {
    readFile: (file) => readFile(resolve(file), "utf8"),
    listDir: (file) => readdir(resolve(file)),
    stat: async (file) => ({ kind: (await stat(resolve(file))).isDirectory() ? "directory" : "file" }),
    writeFile: async (file, data) => {
      const target = resolve(file)
      await mkdir(path.dirname(target), { recursive: true })
      await writeFile(target, data)
    },
  }

  try {
    process.chdir(temp)
    process.env.AFSIM_SCENARIO_OUTPUT_DIR = output
    await mkdir(output)
    await fs.writeFile("templates/测试223/models.xml", "<root><场景信息><动目标><名称>示例</名称></动目标></场景信息></root>")
    await fs.writeFile("templates/测试223/TrackLines/绥中测试.xml", "<TrackLine><Info><keyPoints></keyPoints></Info></TrackLine>")

    const ctx = { threadId: "empty-scene-test", principal: { id: "synthetic" }, fs }
    const { result, state } = await generateScenario({ title: "空场景", deployment: [], areas: [] }, ctx)
    assert.equal(result.ok, true)
    assert.equal(result.models, 0)
    assert.equal(result.tracks, 0)
    assert.equal(result.exportWarning, undefined)
    assert.equal(state.project.scenarioPath, result.scenarioPath)
    assert.deepEqual(JSON.parse(await fs.readFile(`${result.scenarioPath}/afsim-scene.json`)), {
      title: "空场景",
      platforms: [],
      areas: [],
    })
    const projectPath = path.posix.join(path.posix.dirname(result.scenarioPath), "..", "project.json")
    assert.equal(JSON.parse(await fs.readFile(projectPath)).scenarioPath, result.scenarioPath)

    const stationary = await generateScenario({
      title: "静止测试场景",
      deployment: [{ name: "测试标记", side: "white", position: "0, 0", stationary: true }],
      areas: [],
    }, ctx)
    const [savedPlatform] = stationary.state.project.scene.platforms
    assert.equal(savedPlatform.stationary, true)
    assert.equal(savedPlatform.speed, 0)
    assert.deepEqual(savedPlatform.track, [])
    const [trackFile] = stationary.result.scene.platforms
    assert.equal(trackFile.name, "测试标记")
    const trackDir = `${stationary.result.scenarioPath}/TrackLines`
    const generatedTracks = (await fs.listDir(trackDir)).filter((name) => name !== "绥中测试.xml")
    assert.equal(generatedTracks.length, 1)
    assert.equal([...(await fs.readFile(`${trackDir}/${generatedTracks[0]}`)).matchAll(/<keyPoint\s/g)].length, 1)

    assert.equal(
      await readFile(path.join(result.exportPath, "models.xml"), "utf8"),
      await fs.readFile(`${result.scenarioPath}/models.xml`),
    )
  } finally {
    process.chdir(previousCwd)
    if (previousOutput === undefined) delete process.env.AFSIM_SCENARIO_OUTPUT_DIR
    else process.env.AFSIM_SCENARIO_OUTPUT_DIR = previousOutput
    await rm(temp, { recursive: true, force: true })
  }
})
