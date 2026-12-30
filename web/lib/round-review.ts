type RecordStatus = { status?: string; exitCode?: number | null }
type Assessment = { status: string; detail: string; goal: string; evidence?: string }
export type KeyMetric = { label: string; value: string; target?: string; status?: string }
export type MetricCard = { label: string; value: string; detail: string; accent?: "green" | "blue" | "amber" }

type Iteration = RecordStatus & {
  runId: string
  planPath?: string | null
  attempts?: number | null
  failureReason?: string | null
  verdict?: string | null
  analysisSummary?: string | null
  advice?: string | null
  shouldIterate?: boolean | null
  keyMetrics?: KeyMetric[] | null
  objectives?: Assessment[] | null
  summary?: Record<string, unknown> | null
}
type Execution = RecordStatus & { runId: string; error?: string | null; summary?: Record<string, unknown> | null }

export function executionStatus(record: RecordStatus) {
  if (record.status) return record.status
  return record.exitCode == null ? "unknown" : record.exitCode === 0 ? "succeeded" : "failed"
}

const VERDICT_LABEL: Record<string, string> = {
  met: "目标达成",
  partial: "部分达成",
  not_met: "未达成目标",
  failed: "运行失败",
}

export const LIFECYCLE_EVENT_TYPES = new Set([
  "PLATFORM_ADDED",
  "PLATFORM_INITIALIZED",
  "PLATFORM_DELETED",
  "PROCESSOR_OPERATIONAL",
  "PROCESSOR_TURNED_ON",
  "ROUTER_TURNED_ON",
  "SENSOR_OPERATIONAL",
  "SENSOR_TURNED_ON",
  "TEAM_NAME_DEFINITION",
  "SIMULATION_STARTING",
  "SIMULATION_COMPLETE",
  "WEAPON_OPERATIONAL",
  "WEAPON_TURNED_ON",
])

function isObj(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value)
}

function num(value: unknown): number | null {
  if (value == null || value === "") return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

function fmtSeconds(seconds: number): string {
  if (seconds >= 3600) return `${(seconds / 3600).toFixed(1)} 小时`
  if (seconds >= 60) return `${(seconds / 60).toFixed(1)} 分钟`
  return `${Math.max(0, seconds).toFixed(seconds < 10 ? 1 : 0)} 秒`
}

/**
 * Hide superseded, unanalyzed internal afsim-agent retry failures that share
 * the exact same planPath with a newer run (iterations are ordered newest-first).
 */
export function visibleStrategyRounds<T extends Iteration & { round: number }>(iterations: T[]): T[] {
  const seenPlanPaths = new Set<string>()
  const filtered: T[] = []
  let dropped = false
  for (const item of iterations) {
    const status = executionStatus(item)
    const planKey = typeof item.planPath === "string" ? item.planPath.trim() : ""
    const unanalyzedFailure =
      status === "failed" && !item.verdict && !(item.objectives && item.objectives.length > 0)
    if (planKey && seenPlanPaths.has(planKey) && unanalyzedFailure) {
      dropped = true
      continue
    }
    if (planKey) seenPlanPaths.add(planKey)
    filtered.push(item)
  }
  if (!dropped) return iterations
  const total = filtered.length
  return filtered.map((item, idx) => ({ ...item, round: total - idx }))
}

function readSummaryObj(summary: Record<string, unknown> | null | undefined): Record<string, unknown> {
  if (!isObj(summary)) return {}
  return isObj(summary.summary) ? summary.summary : summary
}

/** Build 2-4 dynamic, mission-relevant headline KPI cards for a round. */
export function buildResultMetrics(item?: Iteration | null, run?: Execution | null): MetricCard[] {
  if (item?.keyMetrics?.length) {
    return item.keyMetrics.slice(0, 4).map((m) => ({
      label: m.label,
      value: m.value,
      detail: m.target || "",
      accent: m.status === "met" ? "green" : m.status === "not_met" ? "amber" : "blue",
    }))
  }

  const runSummary = readSummaryObj(run?.summary)
  const iterSummary = readSummaryObj(item?.summary)
  const cov = isObj(runSummary.coverage)
    ? runSummary.coverage
    : isObj(run?.summary?.coverage)
      ? (run?.summary?.coverage as Record<string, unknown>)
      : isObj(iterSummary.coverage)
        ? iterSummary.coverage
        : null

  const review = item ? roundReview(item, run ?? undefined) : null
  const verdictCard: MetricCard = {
    label: "目标判定",
    value: review?.verdict || (run?.status === "succeeded" ? "运行成功" : run?.status === "failed" ? "运行失败" : "待分析"),
    detail: review && review.total > 0 ? `达成 ${review.confirmed} / ${review.total} 项` : (item?.shouldIterate ? "建议继续迭代" : "以目标评估为准"),
    accent: item?.verdict === "met" ? "green" : item?.verdict === "not_met" || item?.verdict === "partial" ? "amber" : "blue",
  }

  if (cov) {
    const cards: MetricCard[] = []
    const cum = num(cov.cumulative_coverage) ?? num(cov.areaCoverageRatio)
    const inst = num(cov.instantaneous_coverage)
    const avg = num(cov.time_average_coverage)
    const timePct = num(cov.timeCoveragePercent)
    const first = num(cov.first_coverage_time_sec) ?? num(cov.firstCoverageTimeSec)
    const grid = num(cov.grid_points) ?? num(cov.gridPoints)
    const covered = num(cov.coveredPoints)
    const samples = num(cov.sample_count)

    if (cum != null) {
      const detail =
        inst != null
          ? `末次瞬时 ${(inst * 100).toFixed(1)}%`
          : covered != null && grid != null
            ? `${covered} / ${grid} 网格点`
            : grid != null
              ? `共 ${grid} 网格点`
              : "有效扫描比例"
      cards.push({
        label: "累计区域覆盖率",
        value: `${(cum * 100).toFixed(1)}%`,
        detail,
        accent: item?.verdict === "met" ? "green" : "blue",
      })
    }
    if (avg != null) {
      cards.push({
        label: "时间平均覆盖率",
        value: `${(avg * 100).toFixed(1)}%`,
        detail: samples != null ? `${samples} 次采样` : "时段均值",
        accent: "blue",
      })
    } else if (timePct != null) {
      cards.push({
        label: "平均覆盖时间",
        value: `${timePct.toFixed(1)}%`,
        detail: "占仿真时段比例",
        accent: "blue",
      })
    }
    if (first != null) {
      cards.push({
        label: "首次覆盖时间",
        value: first >= 0 ? fmtSeconds(first) : "未覆盖",
        detail: grid != null ? `采样网格 ${grid} 点` : "首次有效覆盖",
        accent: first >= 0 ? "green" : "amber",
      })
    }
    cards.push(verdictCard)
    return cards.slice(0, 4)
  }

  const detail = Object.keys(runSummary).length ? runSummary : iterSummary
  const detections = num(detail.detections) ?? 0
  const weaponEvents = num(detail.weaponEvents) ?? 0
  const weaponFired = num(detail.weaponFired) ?? 0
  const weaponHits = num(detail.weaponHits) ?? 0
  const platformsLost = num(detail.platformsLost) ?? 0
  const simDuration = num(detail.simulationDuration) ?? 0

  const cards: MetricCard[] = [verdictCard]
  if (detections > 0) {
    cards.push({ label: "目标探测", value: String(detections), detail: "次探测建航", accent: "blue" })
  }
  if (weaponEvents > 0 || weaponFired > 0) {
    cards.push({
      label: "武器命中 / 发射",
      value: `${weaponHits} / ${weaponFired}`,
      detail: `武器事件 ${weaponEvents} 次`,
      accent: weaponHits > 0 ? "green" : "amber",
    })
  }
  if (platformsLost > 0) {
    cards.push({ label: "平台损毁", value: String(platformsLost), detail: "个平台损失", accent: "amber" })
  }
  if (cards.length < 2 && simDuration > 0) {
    cards.push({ label: "仿真时长", value: fmtSeconds(simDuration), detail: "模拟时间" })
  }
  return cards.slice(0, 4)
}

export type VerdictTone = "met" | "partial" | "not_met" | "failed" | "pending"

/** Compress verbose prose into a single concise, scannable line for cards. */
export function conciseText(text: string | null | undefined, maxLen = 96): string {
  const cleaned = String(text ?? "").replace(/\s+/g, " ").trim()
  if (!cleaned) return ""
  if (cleaned.length <= maxLen) return cleaned
  const firstEnd = cleaned.search(/[。；]/)
  if (firstEnd >= 8 && firstEnd < maxLen) return cleaned.slice(0, firstEnd + 1)
  return `${cleaned.slice(0, Math.max(1, maxLen - 1)).trimEnd()}…`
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
  const base = {
    status,
    confirmed,
    pending,
    total: assessments.length,
    shouldIterate: Boolean(item.shouldIterate),
  }
  if (status !== "succeeded") {
    const fallback = {
      failed: ["进程异常退出，未记录具体原因。", "查看错误日志，核对退出码和输入版本。"],
      timed_out: ["运行超过时间限制。", "查看超时前日志，检查仿真耗时。"],
      cancelled: ["本轮已取消。", "核对取消记录与输出完整性。"],
      running: ["本轮仍在运行。", "等待运行结束后刷新。"],
    }[status] ?? ["缺少运行状态。", "核对本轮清单与运行编号。"]
    return {
      ...base,
      verdict: "暂无结论",
      verdictTone: (status === "running" ? "pending" : "failed") as VerdictTone,
      reason: reason || item.analysisSummary || fallback[0],
      advice: item.advice || fallback[1],
    }
  }
  if (item.verdict && VERDICT_LABEL[item.verdict]) {
    const tone: VerdictTone =
      item.verdict === "met" || item.verdict === "partial" || item.verdict === "not_met" || item.verdict === "failed"
        ? item.verdict
        : "pending"
    return {
      ...base,
      verdict: VERDICT_LABEL[item.verdict],
      verdictTone: tone,
      reason: item.failureReason || item.analysisSummary ||
        (unmet.length ? unmet.map(result => result.goal + " · " + (result.detail || "未记录原因")).join("；") : "已完成本轮分析。"),
      advice: item.advice || (item.shouldIterate ? "建议结合本轮结论调整方案并开启下一轮。" : "当前方案已达标，无需继续迭代。"),
    }
  }
  if (!assessments.length) return {
    ...base, verdict: "尚无评估", verdictTone: "pending" as VerdictTone,
    reason: item.analysisSummary || "未保存本轮目标评估。",
    advice: item.advice || "补充本轮目标评估后查看结论。",
  }
  if (unmet.length) return {
    ...base, verdict: "有未达成项", verdictTone: "not_met" as VerdictTone,
    reason: item.failureReason || unmet.map(result => result.goal + " · " + (result.detail || "未记录原因")).join("；"),
    advice: item.advice || "结合未达成项调整下一轮方案。",
  }
  if (pending) return {
    ...base, verdict: "待复核", verdictTone: "pending" as VerdictTone,
    reason: item.analysisSummary || `有 ${pending} 项未得出结论。`,
    advice: item.advice || "补充缺失记录后复核。",
  }
  return {
    ...base, verdict: "已评估项均达成", verdictTone: "met" as VerdictTone,
    reason: item.analysisSummary || "当轮记录中没有未达成项。",
    advice: item.advice || "当前方案已达标，无需继续迭代。",
  }
}
