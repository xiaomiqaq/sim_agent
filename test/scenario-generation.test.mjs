import assert from "node:assert/strict"
import { mkdir, mkdtemp, readFile, readdir, rm, stat, writeFile } from "node:fs/promises"
import os from "node:os"
import path from "node:path"
import { test } from "node:test"
import legacyScenario from "./fixtures/legacy-scenario.mts"
import previewScenario from "../server/src/app/afsim/tools/previewScenario.ts"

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
    const { result, state } = await legacyScenario({ title: "空场景", deployment: [], areas: [] }, ctx)
    assert.equal(result.ok, true)
    assert.equal(result.models, 0)
    assert.equal(result.tracks, 0)
    assert.equal(result.exportWarning, undefined)
    assert.match(result.scenarioId, /^\d{8}T\d{6}Z-[0-9a-f]{8}$/)
    assert.equal(state.project.scenarioPath, result.scenarioPath)
    assert.equal(state.project.scenarioId, result.scenarioId)
    assert.deepEqual(JSON.parse(await fs.readFile(`${result.scenarioPath}/afsim-scene.json`)), {
      title: "空场景",
      platforms: [],
      areas: [],
    })
    const projectPath = path.posix.join(path.posix.dirname(result.scenarioPath), "..", "project.json")
    assert.equal(JSON.parse(await fs.readFile(projectPath)).scenarioPath, result.scenarioPath)

    const stationary = await legacyScenario({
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

    const routed = await legacyScenario({
      title: "结构化航线",
      deployment: [{
        name: "R-1",
        side: "red",
        type: "歼-16",
        weapons: "鹰击-83 反舰导弹 ×4",
        targetArea: "B-1目标区",
        route: [
          { lat: 30, lon: 122, altM: 5000, type: "IP", label: "S" },
          { lat: 30.2, lon: 122.3, altM: 5000, label: "P1" },
          { lat: 30.4, lon: 122.6, altM: 5000, label: "P2" },
          { lat: 30.5, lon: 122.9, altM: 5000, type: "TARGET", label: "P3" },
        ],
      }],
      areas: [{ name: "B-1目标区", kind: "target", position: "30.600,123.200" }],
    }, ctx)
    const [routedPlatform] = routed.result.scene.platforms
    assert.equal(routedPlatform.archetype, "air")
    assert.equal(routedPlatform.alt_m, 5000)
    assert.equal(routedPlatform.speed, 60)
    assert.deepEqual(routedPlatform.track.map(({ lat, lon, alt_m }) => [lat, lon, alt_m]), [
      [30, 122, 5000],
      [30.2, 122.3, 5000],
      [30.4, 122.6, 5000],
      [30.5, 122.9, 5000],
    ])
    const routedTrackDir = `${routed.result.scenarioPath}/TrackLines`
    const routedTrack = (await fs.listDir(routedTrackDir)).find((name) => name.startsWith("航线_R-1_"))
    assert.ok(routedTrack)
    assert.equal([...(await fs.readFile(`${routedTrackDir}/${routedTrack}`)).matchAll(/<keyPoint\s/g)].length, 4)

    const projectBeforePreview = await fs.readFile(projectPath)
    const scenariosDirectory = path.posix.dirname(result.scenarioPath)
    const scenariosBeforePreview = await fs.listDir(scenariosDirectory)
    const previewed = await previewScenario({
      title: "只预览不保存",
      purpose: "检查显式目标区域",
      deployment: [{ name: "预览机", side: "red", type: "歼-16", position: "31, 122", targetArea: "目标区" }],
      areas: [{ name: "目标区", kind: "target", position: "32, 123" }],
    }, ctx)
    assert.equal(previewed.result.persisted, false)
    assert.equal(previewed.result.scene.platforms[0].track.at(-1).text, "目标区")
    assert.equal(await fs.readFile(projectPath), projectBeforePreview)
    assert.deepEqual(await fs.listDir(scenariosDirectory), scenariosBeforePreview)

    await assert.rejects(
      previewScenario({
        title: "禁止隐式目标回退",
        deployment: [{ name: "无目标机", side: "red", type: "歼-16", position: "30, 122" }],
        areas: [{ name: "第一个区域", kind: "waypoint", position: "30, 122" }],
      }, ctx),
      /必须显式指定 targetArea/,
    )
    await assert.rejects(
      previewScenario({
        title: "目标必须存在",
        deployment: [{ name: "错误目标机", side: "red", type: "歼-16", position: "30, 122", targetArea: "不存在" }],
        areas: [],
      }, ctx),
      /目标区域「不存在」不存在/,
    )
    await assert.rejects(
      previewScenario({
        title: "预览即发现重合",
        deployment: [{
          name: "重合航线机",
          side: "red",
          route: [{ lat: 30, lon: 122 }, { lat: 30.00001, lon: 122.00001 }],
        }],
        areas: [],
      }, ctx),
      /第 1、2 个航点在仿真坐标精度下重合/,
    )
  } finally {
    process.chdir(previousCwd)
    if (previousOutput === undefined) delete process.env.AFSIM_SCENARIO_OUTPUT_DIR
    else process.env.AFSIM_SCENARIO_OUTPUT_DIR = previousOutput
    await rm(temp, { recursive: true, force: true })
  }
})
