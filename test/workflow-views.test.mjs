import assert from "node:assert/strict"
import { mkdtemp, rm } from "node:fs/promises"
import path from "node:path"
import { test } from "node:test"
import { fileURLToPath } from "node:url"
import { createRequire } from "node:module"
import { build } from "esbuild"
import { createElement } from "react"
import { renderToStaticMarkup } from "react-dom/server"

const root = fileURLToPath(new URL("../", import.meta.url))
const dir = await mkdtemp(path.join(root, ".workflow-test-"))
async function loadViews() {
  const outfile = path.join(dir, "views.cjs")
  try {
    await build({
      entryPoints: [path.join(root, "web/app/components/WorkflowStageViews.tsx")],
      bundle: true, platform: "node", packages: "external", format: "cjs",
      jsx: "automatic", loader: { ".module.css": "local-css" }, outfile,
    })
    return createRequire(import.meta.url)(outfile)
  } finally {
    await rm(dir, {recursive:true, force:true})
  }
}
const { WorkflowStageView } = await loadViews()
const render = (stage, props) => renderToStaticMarkup(createElement(WorkflowStageView, {
  stage, project: null, runs: [], iterations: [], mapSettings: {}, ...props,
}))

test("a plan displays its pinned scene when the project changes", () => {
  const project = { plan:{title:"Plan"}, scene:{title:"Later"}, planScene:{title:"Original"},
    planSceneRef:"first", sceneRef:"second", scenarioPath:"second" }
  const html = render("plan", {project})
  assert.match(html,/Original/)
  assert.doesNotMatch(html,/Later/)
  assert.match(render("run", {project}), /场景版本不同/)
})

test("history survives missing current scene and preserves unknown values", () => {
  const runs = [{runId:"abc", status:"cancelled", stderrPath:"folder/stderr.log", durationMs:null}]
  const html = render("run", {runs})
  assert.match(html,/已取消/)
  assert.match(html,/时长未知/)
  assert.match(html,/folder\/stderr.log/)
})

test("the detail panel only contains goals from the selected run", () => {
  const runs = ["recent", "older"].map(runId => ({runId, status:"succeeded"}))
  const iterations = runs.map(({runId}, i) => ({
    runId, round:2-i, strategy:"record", objectives:[{goal:runId+"Goal", status:"met"}],
  }))
  const html = render("analyze", {runs,iterations})
  assert.equal(html.match(/recentGoal/g)?.length,2)
  assert.equal(html.match(/olderGoal/g)?.length,1)
  assert.match(html,/第 2 轮 · 运行详情/)
  assert.match(render("analyze", {iterations}),/逐轮策略与结果/)
})

test("revision page compares the latest two rounds and shows analysis advice", () => {
  const iterations = [
    { runId: "r2", round: 2, strategy: "侧翼迂回", status: "succeeded", verdict: "met", analysisSummary: "命中目标", advice: "可归档", createdAt: "2026-12-29T02:00:00Z", summary: { weaponHits: 1, weaponEvents: 2 } },
    { runId: "r1", round: 1, strategy: "正面突防", status: "succeeded", verdict: "not_met", failureReason: "未命中", advice: "改用迂回", createdAt: "2026-12-29T01:00:00Z", summary: { weaponHits: 0, weaponEvents: 1 } },
  ]
  const html = render("revise", { iterations })
  assert.match(html, /最新两轮对比/)
  assert.match(html, /侧翼迂回/)
  assert.match(html, /正面突防/)
  assert.match(html, /改用迂回/)
})

test("analysis page collapses technical events and renders mission-specific coverage KPIs", () => {
  const runs = [
    {
      runId: "cov-ok",
      status: "succeeded",
      summary: {
        summary: {
          totalEvents: 16,
          detections: 0,
          weaponHits: 0,
          weaponEvents: 0,
          platformsLost: 0,
          simulationDuration: 900,
          byType: { PROCESSOR_OPERATIONAL: 2, ROUTER_TURNED_ON: 1 },
          coverage: {
            cumulative_coverage: 1.0,
            time_average_coverage: 0.5873,
            instantaneous_coverage: 0.1832,
            first_coverage_time_sec: 0.0,
            grid_points: 420,
            sample_count: 901,
          },
        },
        events: [{ time: 0, type: "PROCESSOR_OPERATIONAL", raw: "boot" }],
      },
    },
  ]
  const longSummary = "第一轮策略成功达标，累计覆盖率达到 100%，远超 70% 目标。" + "冗长日志排查细节说明".repeat(12)
  const longAdvice = "当前方案已达标，无需继续迭代。" + "额外可选优化长篇说明条目".repeat(10)
  const iterations = [
    { runId: "cov-ok", round: 3, planPath: "plans/p1", strategy: "之字形扫描", status: "succeeded", verdict: "met", analysisSummary: longSummary, advice: longAdvice, objectives: [{ goal: "累计覆盖率 >= 70%", status: "met", detail: "100%" }] },
    { runId: "cov-fail-1", round: 2, planPath: "plans/p1", status: "failed", strategy: "重试2" },
    { runId: "cov-fail-0", round: 1, planPath: "plans/p1", status: "failed", strategy: "重试1" },
  ]
  const html = render("analyze", { project: { missionGoal: "区域累计覆盖率 >= 70%" }, runs, iterations })
  assert.match(html, /当前目标/)
  assert.match(html, /区域累计覆盖率 &gt;= 70%/)
  assert.doesNotMatch(html, /初始目标：/)
  assert.match(html, /累计区域覆盖率/)
  assert.match(html, /目标是否达成/)
  assert.match(html, /查看底层仿真事件与技术明细/)
  assert.match(html, /查看完整结论、规划与技术信息/)
  assert.match(html, /1 轮/)
  assert.doesNotMatch(html, /武器命中 \/ 事件/)
  assert.doesNotMatch(html, /重试2/)
  assert.equal(html.match(/冗长日志排查细节说明/g)?.length, 12)
  assert.equal(html.match(/额外可选优化长篇说明条目/g)?.length, 10)
})
