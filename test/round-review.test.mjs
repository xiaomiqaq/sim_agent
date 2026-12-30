import assert from "node:assert/strict"
import test from "node:test"
import { buildResultMetrics, conciseText, roundReview, visibleStrategyRounds } from "../web/lib/round-review.ts"

const run = { runId:"a", exitCode:0 }
const goal = { goal:"签到", detail:"缺少记录", status:"not_met" }

test("zero exit, empty assessments and unknown outcomes stay distinct", () => {
  assert.equal(roundReview(run).verdict, "尚无评估")
  assert.equal(roundReview({...run, objectives:[]}).verdict, "尚无评估")
  assert.equal(roundReview({...run, objectives:[{...goal,status:"unknown"}]}).verdict, "待复核")
  assert.equal(roundReview({...run, objectives:[{...goal,status:"met"}]}).verdict, "已评估项均达成")
})

test("saved evidence stays with the correct round", () => {
  const result = roundReview({...run, objectives:[goal, {...goal,status:"unknown"}]},
    {runId:"b",status:"failed",error:"unrelated"})
  assert.equal(result.status,"succeeded")
  assert.equal(result.verdict,"有未达成项")
  assert.equal(result.pending,1)
  assert.match(result.reason,/缺少记录/)
  assert.doesNotMatch(result.reason,/unrelated/)
})

test("incomplete processes never show successful evaluation", () => {
  for (const status of ["failed","timed_out","running","cancelled"]) {
    const result = roundReview({...run, objectives:[{...goal,status:"met"}]}, {runId:"a",status,error:"record"})
    assert.equal(result.verdict,"暂无结论")
    assert.equal(result.status,status)
    assert.equal(result.reason,"record")
    assert.ok(result.advice)
  }
  assert.equal(roundReview({runId:"a",exitCode:null}).status,"unknown")
})

test("analysis-agent structured verdict, failure reason and advice are surfaced", () => {
  const result = roundReview({
    ...run,
    verdict: "not_met",
    analysisSummary: "策略未命中红方目标",
    failureReason: "直飞路线过早暴露",
    advice: "下一轮改用低空侧翼迂回",
    shouldIterate: true,
    objectives: [{ goal: "摧毁目标", detail: "0 命中", status: "not_met" }],
  })
  assert.equal(result.verdict, "未达成目标")
  assert.equal(result.reason, "直飞路线过早暴露")
  assert.equal(result.advice, "下一轮改用低空侧翼迂回")
  assert.equal(result.shouldIterate, true)
})

test("visibleStrategyRounds hides superseded failed retries with same planPath and renumbers", () => {
  const iterations = [
    { runId: "r3", round: 3, planPath: "plans/p1", status: "succeeded", verdict: "met", objectives: [{ goal: "覆盖率", status: "met", detail: "100%" }] },
    { runId: "r2", round: 2, planPath: "plans/p1", status: "failed", verdict: null, objectives: null },
    { runId: "r1", round: 1, planPath: "plans/p1", status: "failed", verdict: null, objectives: null },
  ]
  const visible = visibleStrategyRounds(iterations)
  assert.equal(visible.length, 1)
  assert.equal(visible[0].runId, "r3")
  assert.equal(visible[0].round, 1)

  const twoPlans = [
    { runId: "r2", round: 2, planPath: "plans/p2", status: "succeeded", verdict: "met" },
    { runId: "r1", round: 1, planPath: "plans/p1", status: "failed", verdict: null, objectives: null },
  ]
  assert.equal(visibleStrategyRounds(twoPlans).length, 2)
})

test("buildResultMetrics adapts to coverage and keyMetrics instead of zero combat noise", () => {
  const covCards = buildResultMetrics(
    { runId: "r1", status: "succeeded", verdict: "met", objectives: [{ goal: "覆盖率", status: "met", detail: "100%" }] },
    {
      runId: "r1",
      status: "succeeded",
      summary: {
        summary: {
          detections: 0,
          weaponHits: 0,
          weaponEvents: 0,
          platformsLost: 0,
          coverage: {
            cumulative_coverage: 1.0,
            time_average_coverage: 0.5873,
            instantaneous_coverage: 0.1832,
            first_coverage_time_sec: 0.0,
            grid_points: 420,
            sample_count: 901,
          },
        },
      },
    },
  )
  assert.equal(covCards[0].label, "累计区域覆盖率")
  assert.equal(covCards[0].value, "100.0%")
  assert.ok(!covCards.some((c) => c.label.includes("武器")))

  const customCards = buildResultMetrics({
    runId: "r2",
    status: "succeeded",
    keyMetrics: [{ label: "自定义指标", value: "92%", target: ">= 80%", status: "met" }],
  })
  assert.equal(customCards.length, 1)
  assert.equal(customCards[0].label, "自定义指标")
  assert.equal(customCards[0].accent, "green")
})

test("conciseText trims verbose prose cleanly and roundReview emits verdictTone", () => {
  assert.equal(conciseText("  短结论。  ", 40), "短结论。")
  const long = "第一句给出核心结果累计覆盖率达到百分百并且远超七成目标。第二句是冗长的日志字段拼接排查过程与行号明细说明。"
  assert.equal(conciseText(long, 40), "第一句给出核心结果累计覆盖率达到百分百并且远超七成目标。")
  assert.equal(conciseText("一二三四五六七八九十甲乙丙丁戊己庚辛壬癸", 10), "一二三四五六七八九…")

  assert.equal(roundReview({ ...run, verdict: "met" }).verdictTone, "met")
  assert.equal(roundReview({ ...run, verdict: "met" }).advice, "当前方案已达标，无需继续迭代。")
  assert.equal(roundReview({ ...run, verdict: "partial" }).verdictTone, "partial")
  assert.equal(roundReview({ ...run, verdict: "not_met" }).verdictTone, "not_met")
  assert.equal(roundReview({ runId: "x", status: "failed" }).verdictTone, "failed")
  assert.equal(roundReview({ runId: "y", status: "running" }).verdictTone, "pending")
})
