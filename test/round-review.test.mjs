import assert from "node:assert/strict"
import test from "node:test"
import { roundReview } from "../web/lib/round-review.ts"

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
