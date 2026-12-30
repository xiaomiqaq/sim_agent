"use client"

import { useEffect, useState, type ReactNode } from "react"
import {
  buildResultMetrics,
  conciseText,
  executionStatus,
  LIFECYCLE_EVENT_TYPES,
  roundReview,
  visibleStrategyRounds,
  type KeyMetric,
} from "../../lib/round-review"
import styles from "./round-review.module.css"
import { savedPlanScene, type SceneViews } from "../../lib/plan-scene"
import { ScenarioMap } from "./ScenarioMap"
import type { MapViewSettings } from "./ui-settings"

type WorkflowStage = "plan" | "run" | "analyze" | "revise"
type IterationData = {
  id?: number
  round: number
  strategy: string
  plan?: Record<string, unknown> | null
  planPath?: string | null
  attempts?: number | null
  runId: string
  status?: string
  verdict?: string | null
  analysisSummary?: string | null
  advice?: string | null
  shouldIterate?: boolean | null
  keyMetrics?: KeyMetric[] | null
  exitCode: number | null
  durationMs: number | null
  summary: Record<string, unknown> | null
  failureReason?: string | null
  objectives: Array<{ goal: string; status: string; detail: string; evidence?: string }> | null
  createdAt: string
}
type RunData = {
  runId: string
  status: string
  progress: string
  exitCode: number | null
  durationMs: number | null
  summary: Record<string, unknown> | null
  error?: string | null
  stdoutPath?: string
  stderrPath?: string
  planPath?: string
  scenarioId?: string
  afsimVersion?: string
  inputFiles?: string[]
}
type ProjectData = SceneViews & {
  title?: string
  missionGoal?: string
  currentStrategy?: string
  currentRound?: number
  plan?: Record<string, unknown> | null
  scenarioId?: string | null
  scenarioPath?: string | null
  planPath?: string | null
}
type ScenarioFilesPayload = {
  scenarioId: string
  files: Record<string, string>
  check?: { status?: string; reason?: string; log?: string } | null
  inputSha256?: string
  endTimeSeconds?: number | null
}
type LogPayload = {
  available: boolean
  stream: string
  path?: string
  totalLines: number
  lines: string[]
}

const stageCopy: Record<WorkflowStage, { index: string; eyebrow: string; title: string; description: string }> = {
  plan: { index: "02", eyebrow: "MISSION PLAN", title: "任务规划", description: "结合外部规划 MCP 与态势元数据制定行动策略，并在地图展示规划后的态势。" },
  run: { index: "03", eyebrow: "SIMULATION RUN", title: "运行想定", description: "查看 WSF 工程代码结构、语法校验结果与 AFSIM 仿真运行日志。" },
  analyze: { index: "04", eyebrow: "RESULT ANALYSIS", title: "结果分析", description: "按轮次卡片查看每轮策略、运行结果、成功/失败判定、根因分析与下轮建议。" },
  revise: { index: "05", eyebrow: "STRATEGY REVISION", title: "策略修改", description: "对比各轮策略与仿真效果，持续迭代优化直至达成任务目标。" },
}

export function WorkflowStageView({ stage, threadId, project, runs, iterations, mapSettings }: {
  stage: WorkflowStage
  threadId?: string
  project: ProjectData | null
  runs: RunData[]
  iterations: IterationData[]
  mapSettings: MapViewSettings
}) {
  if (stage === "plan") return <PlanPage project={project} settings={mapSettings} />
  if (stage === "run") return <RunPage threadId={threadId} project={project} runs={runs} />
  if (stage === "analyze") return <AnalysisPage project={project} runs={runs} iterations={iterations} />
  return <RevisionPage project={project} iterations={iterations} />
}

function PlanPage({ project, settings }: { project: ProjectData | null; settings: MapViewSettings }) {
  const [fitRequest, fit] = useState(0)
  const [mapStatus, setMapStatus] = useState("加载底图中")
  const [showInitial, setShowInitial] = useState(false)
  const pinnedScene = savedPlanScene(project)
  const canCompareInitial = Boolean(
    pinnedScene && project?.initialScene && project.initialSceneRef && project.initialSceneRef !== project.planSceneRef,
  )
  const scene = showInitial && canCompareInitial ? project?.initialScene ?? pinnedScene : pinnedScene
  const plan = project?.plan
  const tasks = Array.isArray(plan?.tasks) ? plan.tasks.filter(isRecord) : []
  const strategyText = typeof plan?.strategy === "string" && plan.strategy.trim() ? plan.strategy : String(plan?.title ?? "")
  const revisionNotes = typeof plan?.revisionNotes === "string" ? plan.revisionNotes.trim() : ""
  return <StagePage stage="plan" status={plan ? "策略已保存" : "等待规划"}>
    {!plan ? <EmptyStage icon="02" title="从态势与目标开始规划" description="在右侧对话中说明态势和任务目标。主 Agent 会委派 planner-agent 调用 MCP 规划系统，保存策略并同步态势地图。" prompts={["说明任务目标与评估标准", "要求 planner-agent 调用 MCP 制定攻击方案和路线", "根据上一轮失败原因修订下一轮策略"]} /> : <>
      <div className="stage-metrics three">
        <Metric label="当前策略" value={strategyText ? (strategyText.length > 14 ? strategyText.slice(0, 14) + "…" : strategyText) : "已保存"} detail="版本化策略记录" accent="green" />
        <Metric label="任务数量" value={String(tasks.length)} detail="个执行任务" />
        <Metric label="关联态势" value={pinnedScene ? "已关联" : "未关联"} detail={pinnedScene?.title || "未记录可用的场景版本"} />
      </div>
      {scene && <section aria-label="保存计划时的场景">
        <div className="map-toolbar">
          <div>
            <b>{showInitial && canCompareInitial ? "初始态势" : "规划后的态势"}</b>
            <span> · {scene.title} · {scene.platforms?.length ?? 0} 个平台 · {scene.areas?.length ?? 0} 个区域</span>
          </div>
          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
            {canCompareInitial && <button type="button" className="small-button" onClick={() => setShowInitial(v => !v)}>
              {showInitial ? "切回规划态势" : "对比初始态势"}
            </button>}
            <span className="map-mode">{mapStatus}</span>
            <button type="button" className="small-button" onClick={() => fit(n => n + 1)}>适应视图</button>
          </div>
        </div>
        <div className="map-frame" style={{ height: "clamp(260px, 36vh, 460px)" }}>
          <ScenarioMap {...{ scene, settings, fitRequest, onStatus: setMapStatus }} />
          <div className="map-legend">
            <span><i className="legend-red" />红方</span>
            <span><i className="legend-blue" />蓝方</span>
            <span><i className="legend-green" />区域</span>
            <span><i style={{ background: "#f6b84c" }} />交战线</span>
            <span style={{ opacity: 0.75 }}>版本 {showInitial && canCompareInitial ? project?.initialSceneRef : project?.planSceneRef}</span>
          </div>
        </div>
      </section>}
      <div className="plan-layout">
        <div className="stage-card plan-narrative">
          <CardHeading eyebrow="MISSION STRATEGY" title={String(plan.title ?? "任务策略")} />
          <p className="plan-intent">{String(plan.intent ?? "尚未填写任务意图")}</p>
          <div className="constraint-block"><span>约束条件</span><p>{String(plan.constraints ?? "未记录额外约束")}</p></div>
          {revisionNotes && <div className="constraint-block" style={{ marginTop: 10 }}><span>本轮策略调整说明</span><p>{revisionNotes}</p></div>}
        </div>
        <div className="stage-card">
          <CardHeading eyebrow="EXECUTION TASKS" title="执行任务" trailing={`${tasks.length} 项`} />
          {tasks.length ? <div className="task-list">{tasks.map((task, index) => <div className="task-card" key={index}>
            <span className="task-index">{String(index + 1).padStart(2, "0")}</span>
            <div>
              <b>{String(task.name ?? task.goal ?? `任务 ${index + 1}`)}</b>
              <p>{String(task.goal ?? task.description ?? "任务细节可在对话中补充")}</p>
              {(Boolean(task.platform) || Boolean(task.area) || Boolean(task.note)) && (
                <small style={{ color: "#90adc4", display: "block", marginTop: 4 }}>
                  {[task.platform && `平台：${String(task.platform)}`, task.area && `目标/区域：${String(task.area)}`, task.note && String(task.note)].filter(Boolean).join(" · ")}
                </small>
              )}
            </div>
            <span className="task-phase">{String(task.phase ?? "未分阶段")}</span>
          </div>)}</div> : <div className="stage-empty-inline">计划已保存，但还没有拆分的执行任务。</div>}
        </div>
      </div>
      <div className="stage-guidance"><span>✦</span><div><b>进入仿真验证</b><p>规划与态势元数据已同步。afsim-agent 将据此编写模块化 WSF 脚本工程并自动运行 mission.exe。</p></div></div>
    </>}
  </StagePage>
}

function RunPage({ threadId, project, runs }: { threadId?: string; project: ProjectData | null; runs: RunData[] }) {
  const ready = Boolean(project?.scenarioPath && project.scene)
  const scenarioId = project?.scenarioId || (project?.scenarioPath?.split("/").pop() ?? "")
  const [wsfBundle, setWsfBundle] = useState<ScenarioFilesPayload | null>(null)
  const [activeFile, setActiveFile] = useState<string>("")
  const [bundleError, setBundleError] = useState<string>("")

  useEffect(() => {
    if (!threadId || !scenarioId || !scenarioId.startsWith("wsf-")) {
      setWsfBundle(null)
      setActiveFile("")
      setBundleError("")
      return
    }
    const controller = new AbortController()
    fetch(`/api/projects/${encodeURIComponent(threadId)}/artifacts?kind=scenario&id=${encodeURIComponent(scenarioId)}`, {
      cache: "no-store", signal: controller.signal,
    })
      .then(async (res) => {
        if (!res.ok) throw new Error("无法加载 WSF 源码")
        const data = await res.json() as ScenarioFilesPayload
        if (controller.signal.aborted) return
        setWsfBundle(data)
        const names = Object.keys(data.files || {})
        setActiveFile((prev) => (prev && data.files?.[prev] ? prev : names.includes("scenario.txt") ? "scenario.txt" : names[0] || ""))
        setBundleError("")
      })
      .catch((err) => {
        if (!controller.signal.aborted) setBundleError(err instanceof Error ? err.message : "加载失败")
      })
    return () => controller.abort()
  }, [threadId, scenarioId])

  const fileNames = Object.keys(wsfBundle?.files ?? {})
  return <StagePage stage="run" status={ready ? "工程已就绪" : "等待想定"}>
    {!ready ? <EmptyStage icon="03" title="等待生成可运行的 AFSIM 想定" description="afsim-agent 会根据权威 Meta-data 与当前策略编写模块化 WSF 工程、完成静态与对齐校验，并直接启动 mission.exe。" prompts={["根据当前规划编写并运行 AFSIM 想定", "查看当前 WSF 文件结构与校验结果", "查看最近一次运行的仿真日志"]} /> : <>
      <div className="run-ready-banner">
        <span className="ready-mark">✓</span>
        <div>
          <b>{project?.scene?.title ?? project?.title ?? "AFSIM 想定"}</b>
          <p>WSF 版本 {scenarioId || "已保存"} · {wsfBundle?.check?.status === "ready" ? "静态与对齐校验通过，由 mission.exe 直接验证运行" : wsfBundle?.check?.status === "passed" ? "语法校验通过" : wsfBundle?.check?.status === "source_only" ? "仅保存源码" : "校验状态见运行记录"}</p>
        </div>
        <span className="ready-pill">{wsfBundle?.endTimeSeconds ? `${wsfBundle.endTimeSeconds}s` : "READY"}</span>
      </div>
      <div className="stage-metrics three">
        <Metric label="部署平台" value={String(project?.scene?.platforms?.length ?? 0)} detail="个实体" />
        <Metric label="WSF 文件" value={String(fileNames.length || runs[0]?.inputFiles?.length || "—")} detail="个模块文件" />
        <Metric label="历史运行" value={String(runs.length)} detail="次仿真执行" accent="blue" />
      </div>
      <div className="stage-card run-input-card"><CardHeading eyebrow="RUN INPUT" title="想定工程与运行输入" />
        <div className="run-input-row"><span>场景目录</span><code>{project?.scenarioPath}</code></div>
        <div className="run-input-row"><span>当前计划</span><code>{project?.planPath || "未记录"}</code></div>
        {wsfBundle?.inputSha256 && <div className="run-input-row"><span>输入摘要</span><code>{wsfBundle.inputSha256.slice(0, 16)}…</code></div>}
        {project?.planSceneRef && project.planSceneRef !== project.sceneRef &&
          <p className={styles.warning}>当前场景与保存计划时的场景版本不同，规划页保留了原始视图。</p>}
        <div className="run-approval-note"><span>⏵</span><div><b>自动校验与仿真执行</b><p>afsim-agent 完成 WSF 编写与语法校验后自动调用 mission.exe，执行过程可随时取消并保留完整审计日志。</p></div></div>
      </div>
      {fileNames.length > 0 && <div className="stage-card">
        <CardHeading eyebrow="WSF SOURCE TREE" title="WSF 工程文件预览" trailing={`${fileNames.length} 个文件`} />
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 10 }}>
          {fileNames.map((name) => (
            <button key={name} type="button" className="small-button"
              aria-pressed={activeFile === name}
              style={activeFile === name ? { borderColor: "#74baff", color: "#edf5ff" } : undefined}
              onClick={() => setActiveFile(name)}>
              {name}
            </button>
          ))}
        </div>
        <pre style={{
          margin: 0, padding: "12px 14px", borderRadius: 8, background: "rgba(7, 15, 24, 0.85)",
          border: "1px solid rgba(110, 155, 195, 0.22)", color: "#d5e4f2", fontSize: 12,
          lineHeight: 1.55, overflowX: "auto", maxHeight: 340,
        }}>{wsfBundle?.files?.[activeFile] ?? ""}</pre>
      </div>}
      {bundleError && <p className={styles.warning}>{bundleError}</p>}
    </>}
    {(ready || runs.length > 0) && <RunHistory threadId={threadId} runs={runs} />}
  </StagePage>
}

function AnalysisPage({ project, runs, iterations }: { project: ProjectData | null; runs: RunData[]; iterations: IterationData[] }) {
  const strategyRounds = visibleStrategyRounds(iterations)
  const [selectedId, selectRun] = useState<string | null>(null)
  const selectedRound = strategyRounds.find((item) => item.runId === selectedId) ?? strategyRounds[0]
  const selectedRun =
    runs.find((run) => run.runId === selectedId) ??
    (selectedRound ? runs.find((run) => run.runId === selectedRound.runId) : undefined) ??
    runs[0]
  const objectives = selectedRound?.objectives ?? []
  const detail = selectedRun ? readRunSummary(selectedRun.summary) : null
  const events = selectedRun ? readEvents(selectedRun.summary) : []
  const tacticalEvents = events.filter((event) => !LIFECYCLE_EVENT_TYPES.has(event.type.toUpperCase()))
  const byType = detail?.byType ?? {}
  const tacticalByType = Object.entries(byType)
    .filter(([name]) => !LIFECYCLE_EVENT_TYPES.has(name.toUpperCase()))
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6)
  const eventTypes = tacticalByType.length ? tacticalByType : Object.entries(byType).sort((a, b) => b[1] - a[1]).slice(0, 6)
  const metrics = buildResultMetrics(selectedRound, selectedRun)
  const metricCols = metrics.length === 1 ? "one" : metrics.length === 2 ? "two" : metrics.length === 3 ? "three" : "four"
  const runsById = new Map(runs.map((run) => [run.runId, run]))
  const retryCount = selectedRound?.attempts && selectedRound.attempts > 1 ? selectedRound.attempts - 1 : 0
  const missionGoal = String(project?.missionGoal || project?.scene?.missionGoal || "").trim()
  const bannerTitle = conciseText(
    selectedRound?.strategy || String(selectedRound?.plan?.title ?? "") || "本轮评估结果",
    60,
  )
  return <StagePage stage="analyze" goal={missionGoal} status={selectedRun ? roundStatusLabel(selectedRun.status) : "等待运行"}>
    {!selectedRun && !strategyRounds.length ? <EmptyStage icon="04" title="运行完成后查看逐轮分析" description="此页面读取已保存的 AFSIM 运行记录与 analysis-agent 结论。每轮策略会形成独立卡片，展示成败原因与下轮改进建议。" prompts={["运行并分析当前策略", "检查本轮策略是否达成目标", "根据分析建议开启下一轮策略迭代"]} /> : <>
      <section className="round-results-section">
        <div className="round-results-heading"><div><span className="eyebrow">ROUND-BY-ROUND REVIEW</span><h3>逐轮策略与结果</h3></div><span>{strategyRounds.length} 轮</span></div>
        {strategyRounds.length ? <div className="round-results-list">{strategyRounds.map((iteration) => <RoundResultCard key={iteration.runId} iteration={iteration} run={runsById.get(iteration.runId)} selected={iteration.runId === selectedRun?.runId} onSelect={() => selectRun(iteration.runId)} />)}</div> : <div className="stage-empty-inline">目前还没有轮次规划记录。新运行会保存当轮计划、运行结果和失败原因。</div>}
      </section>
      {selectedRun && <>
      <div className="analysis-run-banner"><div><span className="eyebrow">{selectedRound ? `第 ${selectedRound.round} 轮 · 运行详情` : "运行详情"}{retryCount ? ` · 内部自修 ${retryCount} 次后通过` : ""}</span><b>{bannerTitle}</b></div><StatusBadge status={selectedRun.status} /></div>
      <div className={`stage-metrics ${metricCols}`}>
        {metrics.map((m) => <Metric key={m.label} label={m.label} value={m.value} detail={m.detail} accent={m.accent} />)}
      </div>
      <div className="stage-card"><CardHeading eyebrow="OBJECTIVES" title="任务目标评估" trailing={`${objectives.length} 项`} />
        {objectives.length ? <div className="objective-list">{objectives.map((objective, index) => <div className="objective-item" key={`${objective.goal}-${index}`}>
          <div><b>{objective.goal}</b><span className={`objective-${objective.status}`}>{objectiveStatus(objective.status)}</span></div>
          <p>{conciseText(objective.detail, 120)}</p>
          {objective.evidence && <small style={{ color: "#7f99af" }}>证据：{conciseText(objective.evidence, 100)}</small>}
        </div>)}</div> : <div className="stage-empty-inline">还没有目标分析。analysis-agent 完成后会自动同步到此卡片。</div>}
      </div>
      <details className="stage-card round-card-details">
        <summary>{`查看底层仿真事件与技术明细（仿真 ${formatDuration(detail?.simulationDuration ?? 0)} · ${tacticalEvents.length} 条关键事件 / 共 ${detail?.totalEvents ?? 0} 条）`}</summary>
        <p className={styles.techMeta} style={{ marginTop: 10 }}>
          运行编号 <code>{selectedRun.runId}</code> · 退出码 {selectedRun.exitCode ?? "未记录"} · 状态 {selectedRun.progress || selectedRun.status}
        </p>
        <div className="analysis-grid" style={{ marginTop: 10 }}>
          <div><CardHeading eyebrow="EVENT DISTRIBUTION" title={tacticalByType.length ? "关键事件分布" : "事件类型分布"} />
            {eventTypes.length ? <div className="event-bars">{eventTypes.map(([name, count]) => <div className="event-bar-row" key={name}><span>{name}</span><div><i style={{ width: `${Math.max(4, count / Math.max(1, ...eventTypes.map(([, n]) => n)) * 100)}%` }} /></div><b>{count}</b></div>)}</div> : <div className="stage-empty-inline">运行记录中没有可展示的事件分布。</div>}
          </div>
          <div><CardHeading eyebrow="RECORDED EVENTS" title="关键事件明细" trailing={`${tacticalEvents.length} 条`} />
            {tacticalEvents.length ? <div className="event-table">{tacticalEvents.slice(0, 12).map((event, index) => <div className="event-row" key={`${event.type}-${index}`}><time>{formatDuration(event.time)}</time><b>{event.type}</b><span>{event.tracker || event.target || event.raw}</span></div>)}</div> : <div className="stage-empty-inline">本次仅记录了平台初始化与生命周期事件，无额外战术/交战事件。</div>}
          </div>
        </div>
      </details>
      </>}
    </>}
  </StagePage>
}

function RoundResultCard({ iteration, run, selected, onSelect }: {
  iteration: IterationData
  run?: RunData
  selected: boolean
  onSelect: () => void
}) {
  const { status, verdict, verdictTone, reason, advice, total, confirmed, shouldIterate } = roundReview(iteration, run)
  const plan = iteration.plan
  const tasks = Array.isArray(plan?.tasks) ? plan.tasks.filter(isRecord) : []
  const headline = String(plan?.title || iteration.strategy || "未记录方案")
  const planSummary = conciseText(String(plan?.intent || iteration.strategy || "未记录方案"), 76)
  const showVerdictPill = status === "succeeded" && (verdictTone === "met" || verdictTone === "partial" || verdictTone === "not_met")
  return <article className={`round-result-card ${styles.card}`} data-selected={selected}>
    <header className="round-card-header">
      <div className="round-card-title">
        <span className="round-number">{String(iteration.round).padStart(2, "0")}</span>
        <div>
          <h4>{headline}</h4>
          <small>{formatDateTime(iteration.createdAt)}{shouldIterate ? " · 建议继续迭代" : ""}</small>
        </div>
      </div>
      {showVerdictPill
        ? <span className={styles.verdictPill} data-tone={verdictTone}><i />{verdict}</span>
        : <RoundStatus status={status} />}
    </header>
    <div className={styles.facts}>
      <section><span>当前方案</span><p>{planSummary}</p></section>
      <section>
        <span>目标是否达成</span>
        <b className={styles.verdict} data-tone={verdictTone}>{verdict}</b>
        <p>{status === "succeeded" && total ? `达成 ${confirmed} / ${total} 项` : roundStatusLabel(status)}</p>
      </section>
      <section><span>核心结论</span><p>{conciseText(reason, 96)}</p></section>
    </div>
    <div className={styles.advice}>
      <span><b>下轮建议</b>{conciseText(advice, 84)}</span>
      {run && <button type="button" aria-pressed={selected} onClick={onSelect}
        aria-label={`查看第 ${iteration.round} 轮事件`}>{selected ? "已选中" : "查看本轮详情"}</button>}
    </div>
    <details className="round-card-details"><summary>查看完整结论、规划与技术信息</summary><div className="round-detail-content">
      <div><b>完整分析结论</b><p>{reason}</p></div>
      <div><b>完整建议</b><p>{advice}</p></div>
      <div><b>规划约束</b><p>{String(plan?.constraints ?? (plan ? "没有单独记录约束。" : "历史轮次未保存计划快照。"))}</p></div>
      <div><b>当轮任务</b>{tasks.length ? <ul>{tasks.map((task, index) => <li key={index}>{String(task.name ?? task.goal ?? `任务 ${index + 1}`)}{task.phase ? ` · ${String(task.phase)}` : ""}</li>)}</ul> : <p>{plan ? "计划中没有任务条目。" : "历史轮次未保存任务明细。"}</p>}</div>
      <div><b>目标评估</b>{iteration.objectives?.length ? <ul>{iteration.objectives.map((objective, index) => <li key={index}>{objectiveStatus(objective.status)} · {objective.goal}：{objective.detail}{objective.evidence ? `（${objective.evidence}）` : ""}</li>)}</ul> : <p>此轮尚未执行目标评估。</p>}</div>
      <div><b>运行编号</b><p className="round-run-id">{iteration.runId}</p>
        <p>退出码 {run?.exitCode ?? iteration.exitCode ?? "未记录"}</p>
        {run?.stderrPath && <p>错误日志 {run.stderrPath}</p>}
        {run?.stdoutPath && <p>输出日志 {run.stdoutPath}</p>}
      </div>
    </div></details>
  </article>
}

function RevisionPage({ project, iterations }: { project: ProjectData | null; iterations: IterationData[] }) {
  const strategyRounds = visibleStrategyRounds(iterations)
  const objectives = strategyRounds.flatMap((item) => item.objectives ?? [])
  const latest = strategyRounds[0]
  const previous = strategyRounds[1]
  return <StagePage stage="revise" status={strategyRounds.length ? `${strategyRounds.length} 轮记录` : "等待迭代"}>
    {!strategyRounds.length ? <EmptyStage icon="05" title="用运行结果推动下一轮策略" description="先完成一次仿真和结果分析，再由主 Agent 结合分析建议驱动 planner-agent 调整路线、攻击方案或协同顺序。" prompts={["根据最新分析建议开启下一轮迭代", "对比最近两轮策略的效果差异", "调整平台航线和交战策略后重新仿真"]} /> : <>
      <div className="revision-summary"><div><span className="eyebrow">ITERATION CYCLE</span><h2>策略迭代记录</h2><p>每轮策略、运行结论、失败根因与改进建议都保留在此，便于追溯演进。</p></div><div className="revision-round-count"><b>{strategyRounds.length}</b><span>轮记录</span></div></div>
      {latest && previous && <div className="stage-card" style={{ marginBottom: 14 }}>
        <CardHeading eyebrow="ROUND COMPARISON" title={`最新两轮对比（第 ${previous.round} 轮 → 第 ${latest.round} 轮）`} />
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
          {[previous, latest].map((item) => {
            const review = roundReview(item)
            const kpis = buildResultMetrics(item).slice(0, 3).map((m) => `${m.label} ${m.value}`).join(" · ")
            return <div key={item.runId} style={{ padding: 10, borderRadius: 8, background: "rgba(12, 24, 38, 0.65)", border: "1px solid rgba(110, 155, 195, 0.2)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
                <b>第 {item.round} 轮 · {item.strategy}</b>
                <span>{review.verdict}</span>
              </div>
              <p style={{ margin: "0 0 6px", fontSize: 12, color: "#b6cadc" }}>{kpis}</p>
              <p style={{ margin: "0 0 4px", fontSize: 12 }}><b>原因：</b>{review.reason}</p>
              <p style={{ margin: 0, fontSize: 12, color: "#8fc6f5" }}><b>建议：</b>{review.advice}</p>
            </div>
          })}
        </div>
      </div>}
      <div className="revision-layout">
        <div className="revision-timeline">{strategyRounds.map((item, index) => {
          const review = roundReview(item)
          return <article className="revision-card" key={item.id ?? item.runId}>
            <div className="revision-marker"><span>{String(item.round).padStart(2, "0")}</span>{index < strategyRounds.length - 1 && <i />}</div>
            <div className="stage-card revision-card-body"><div className="revision-card-heading"><div><span className="eyebrow">ROUND {String(item.round).padStart(2, "0")} · {review.verdict}</span><h3>{item.strategy || `第 ${item.round} 轮策略`}</h3></div><StatusBadge status={executionStatus(item)} /></div>
              <div className="revision-meta"><span>{new Date(item.createdAt).toLocaleString("zh-CN")}</span><span>{formatDuration((item.durationMs ?? 0) / 1000)} 运行</span><span>exit {item.exitCode ?? "—"}</span></div>
              {item.advice && <p style={{ fontSize: 12, color: "#8fc6f5", margin: "6px 0" }}>建议：{item.advice}</p>}
              {item.objectives?.length ? <div className="revision-objectives">{item.objectives.map((objective, objectiveIndex) => <div className="objective-item" key={`${objective.goal}-${objectiveIndex}`}><div><b>{objective.goal}</b><span className={`objective-${objective.status}`}>{objectiveStatus(objective.status)}</span></div><p>{objective.detail}</p></div>)}</div> : <p className="revision-no-analysis">此轮尚未关联目标评估。</p>}
            </div>
          </article>
        })}</div>
        <aside className="stage-card revision-next"><span className="next-icon">↗</span><span className="eyebrow">NEXT ITERATION</span><h3>准备下一轮策略</h3><p>{objectives.length ? `累计记录了 ${objectives.length} 项目标评估。` : "可以先让 analysis-agent 分析最近一次运行，再决定调整方向。"} 在对话中指示继续迭代，主 Agent 会自动串联规划、仿真与分析。</p><div className="revision-current-plan"><span>当前策略</span><b>{String(project?.currentStrategy || project?.plan?.title || project?.title || "尚未保存计划")}</b></div></aside>
      </div>
    </>}
  </StagePage>
}

function StagePage({ stage, status, goal, children }: { stage: WorkflowStage; status: string; goal?: string | null; children: ReactNode }) {
  const copy = stageCopy[stage]
  const trimmedGoal = goal?.trim()
  return <div className="workflow-stage-page"><header className="stage-page-heading"><div><span className="eyebrow">{copy.index} / {copy.eyebrow}</span>{trimmedGoal ? <p className={styles.stageGoal}><b>当前目标</b><span>{trimmedGoal}</span></p> : <p>{copy.description}</p>}</div><span className="stage-status-pill">{status}</span></header>{children}</div>
}

function EmptyStage({ icon, title, description, prompts }: { icon: string; title: string; description: string; prompts: string[] }) {
  return <div className="stage-empty"><span className="stage-empty-icon">{icon}</span><div className="stage-empty-copy"><h3>{title}</h3><p>{description}</p></div><div className="stage-prompt-list">{prompts.map((prompt) => <div className="stage-prompt" key={prompt}><span>↗</span>{prompt}</div>)}</div><div className="stage-empty-foot"><span className="context-spark">✦</span>在右侧对话中开始，结果会自动同步到本阶段</div></div>
}

function Metric({ label, value, detail, accent }: { label: string; value: string; detail: string; accent?: "green" | "blue" | "amber" }) {
  return <div className={`stage-metric${accent ? ` ${accent}` : ""}`}><span>{label}</span><b>{value}</b><small>{detail}</small></div>
}

function CardHeading({ eyebrow, title, trailing }: { eyebrow: string; title: string; trailing?: string }) {
  return <div className="stage-card-heading"><div><span className="eyebrow">{eyebrow}</span><h3>{title}</h3></div>{trailing && <span className="card-trailing">{trailing}</span>}</div>
}

function RunHistory({ threadId, runs }: { threadId?: string; runs: RunData[] }) {
  const [logView, setLogView] = useState<{ runId: string; stream: string; text: string; loading?: boolean } | null>(null)

  async function openLog(runId: string, stream: "stdout" | "stderr" | "events") {
    if (!threadId) return
    setLogView({ runId, stream, text: "正在加载日志…", loading: true })
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(threadId)}/artifacts?kind=logs&runId=${encodeURIComponent(runId)}&stream=${stream}`, { cache: "no-store" })
      const data = await res.json() as LogPayload & { error?: string }
      if (!res.ok) throw new Error(data.error || "无法读取日志")
      setLogView({
        runId,
        stream,
        text: data.available ? (data.lines.length ? data.lines.join("\n") : "（日志文件为空）") : "（未找到该日志文件）",
      })
    } catch (err) {
      setLogView({ runId, stream, text: err instanceof Error ? err.message : "日志加载失败" })
    }
  }

  return <div className="stage-card run-history"><CardHeading eyebrow="RUN HISTORY" title="运行历史" trailing={`${runs.length} 次`} />
    {runs.length ? <div className="run-history-list">{runs.map((run, index) => <details key={run.runId} className={styles.history}>
      <summary className="run-history-item">
        <span className="run-history-index">{String(runs.length - index).padStart(2, "0")}</span>
        <div><b>{run.progress || roundStatusLabel(run.status)}</b><small>{run.runId}</small></div>
        <span className="run-duration">{run.durationMs == null ? "时长未知" : formatDuration(run.durationMs / 1000)}</span>
        <StatusBadge status={executionStatus(run)} />
      </summary>
      <dl>
        <dt>场景版本</dt><dd>{run.scenarioId || "未记录"}</dd>
        <dt>当轮计划</dt><dd>{run.planPath || "未记录"}</dd>
        <dt>程序版本</dt><dd>{run.afsimVersion || "未记录"}</dd>
        <dt>退出码</dt><dd>{run.exitCode ?? "未记录"}</dd>
        {run.error && <><dt>异常信息</dt><dd>{run.error}</dd></>}
        <dt>输出日志</dt><dd>{run.stdoutPath || "未记录"}</dd>
        <dt>错误日志</dt><dd>{run.stderrPath || "未记录"}</dd>
      </dl>
      {threadId && <div style={{ display: "flex", gap: 6, marginTop: 8 }}>
        {(["stdout", "stderr", "events"] as const).map((stream) => (
          <button key={stream} type="button" className="small-button" onClick={() => void openLog(run.runId, stream)}>
            查看 {stream}
          </button>
        ))}
      </div>}
      {logView && logView.runId === run.runId && <pre style={{
        marginTop: 8, padding: "10px 12px", borderRadius: 6, background: "rgba(7, 15, 24, 0.85)",
        border: "1px solid rgba(110, 155, 195, 0.2)", color: "#d5e4f2", fontSize: 11,
        lineHeight: 1.5, overflowX: "auto", maxHeight: 240,
      }}>{`[${logView.stream}]\n${logView.text}`}</pre>}
    </details>)}</div> : <div className="stage-empty-inline">还没有运行记录。</div>}
  </div>
}

function StatusBadge({ status }: { status: string }) {
  const label = status === "succeeded" ? "成功" : status === "running" ? "运行中" : status === "cancelled" ? "已取消" : status === "timed_out" ? "超时" : status === "failed" ? "失败" : "未记录"
  return <span className={`status-badge ${status}`}>{label}</span>
}

function RoundStatus({ status }: { status: string }) {
  return <span className={`round-status ${status}`}><i />{roundStatusLabel(status)}</span>
}

function roundStatusLabel(status: string) {
  return status === "succeeded" ? "运行成功" : status === "running" ? "运行中" : status === "cancelled" ? "已取消" : status === "timed_out" ? "运行超时" : status === "failed" ? "运行失败" : "状态未知"
}

function formatDateTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? "时间未记录" : date.toLocaleString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value)
}

function readRunSummary(summary: Record<string, unknown> | null) {
  const detail = isRecord(summary?.summary) ? summary.summary : summary ?? {}
  return {
    totalEvents: numberValue(detail.totalEvents),
    detections: numberValue(detail.detections),
    weaponEvents: numberValue(detail.weaponEvents),
    weaponFired: numberValue(detail.weaponFired),
    weaponHits: numberValue(detail.weaponHits),
    platformsLost: numberValue(detail.platformsLost),
    simulationDuration: numberValue(detail.simulationDuration),
    byType: isRecord(detail.byType) ? Object.fromEntries(Object.entries(detail.byType).map(([key, value]) => [key, numberValue(value)])) : {},
  }
}

function readEvents(summary: Record<string, unknown> | null) {
  return Array.isArray(summary?.events) ? summary.events.filter(isRecord).map((event) => ({
    time: numberValue(event.time),
    type: String(event.type ?? "UNKNOWN"),
    raw: String(event.raw ?? ""),
    tracker: typeof event.tracker === "string" ? event.tracker : undefined,
    target: typeof event.target === "string" ? event.target : undefined,
  })) : []
}

function numberValue(value: unknown) {
  const number = Number(value ?? 0)
  return Number.isFinite(number) ? number : 0
}

function formatDuration(seconds: number) {
  if (seconds >= 3600) return `${(seconds / 3600).toFixed(1)} 小时`
  if (seconds >= 60) return `${(seconds / 60).toFixed(1)} 分钟`
  return `${Math.max(0, seconds).toFixed(seconds < 10 ? 1 : 0)} 秒`
}

function objectiveStatus(status: string) {
  return status === "met" ? "达成" : status === "not_met" ? "未达成" : "待复核"
}
