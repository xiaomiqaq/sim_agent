type RecordStatus = { status?: string; exitCode?: number | null }
type Assessment = { status: string; detail: string; goal: string }
type Iteration = RecordStatus & {
  runId: string
  failureReason?: string | null
  objectives?: Assessment[] | null
}
type Execution = RecordStatus & { runId: string; error?: string | null }

export function executionStatus(record: RecordStatus) {
  if (record.status) return record.status
  return record.exitCode == null ? "unknown" : record.exitCode === 0 ? "succeeded" : "failed"
}

// Summarize saved assessments only. A process exit code cannot establish a goal outcome.
export function roundReview(item: Iteration, execution?: Execution) {
  const run = execution?.runId === item.runId ? execution : undefined
  const status = executionStatus({
    status: run?.status || item.status,
    exitCode: run?.exitCode ?? item.exitCode,
  })
  const reason = run?.error || item.failureReason
  const assessments = item.objectives ?? []
  const unmet = assessments.filter(result => result.status === "not_met")
  const confirmed = assessments.filter(result => result.status === "met").length
  const pending = assessments.length - confirmed - unmet.length
  const base = { status, confirmed, pending, total: assessments.length }
  if (status !== "succeeded") {
    const fallback = {
      failed: ["进程异常退出，未记录具体原因。", "查看本轮错误日志，核对退出码和输入版本。"],
      timed_out: ["运行超过时间限制。", "查看超时前最后一条日志，检查进程是否仍在运行。"],
      cancelled: ["本轮已取消。", "部分输出可能不完整，请核对取消记录。"],
      running: ["本轮仍在运行。", "等待进程结束后刷新记录。"],
    }[status] ?? ["缺少运行状态。", "核对本轮清单与运行编号。"]
    return { ...base, verdict: "暂无结论", reason: reason || fallback[0], advice: fallback[1] }
  }
  if (!assessments.length) return {
    ...base, verdict: "尚无评估", reason: "未保存本轮目标评估。",
    advice: "请核对当轮计划快照和原始报告，补充评估记录。",
  }
  if (unmet.length) return {
    ...base, verdict: "有未达成项",
    reason: unmet.map(result => result.goal + " · " + (result.detail || "未记录原因")).join("；"),
    advice: "展开当轮评估，对照原始报告复核未达成项的依据。",
  }
  if (pending) return {
    ...base, verdict: "待复核", reason: `有 ${pending} 项未得出结论。`,
    advice: "请补充缺失的记录，保留未判定项。",
  }
  return {
    ...base, verdict: "已评估项均达成", reason: "当轮记录中没有未达成项。",
    advice: "归档原始报告与对应版本，确认评估覆盖范围。",
  }
}
