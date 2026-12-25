"use client"

import { useState, type ReactNode } from "react"
import { savedPlanScene, type SceneViews } from "../../lib/plan-scene"
import { ScenarioMap } from "./ScenarioMap"
import type { MapViewSettings } from "./ui-settings"

type WorkflowStage = "plan" | "run" | "analyze" | "revise"
type IterationData = {
  id?: number
  round: number
  strategy: string
  plan?: Record<string, unknown> | null
  runId: string
  status?: string
  exitCode: number | null
  durationMs: number | null
  summary: Record<string, unknown> | null
  failureReason?: string | null
  objectives: Array<{ goal: string; status: string; detail: string }> | null
  createdAt: string
}
type RunData = { runId: string; status: string; progress: string; exitCode: number | null; durationMs: number | null; summary: Record<string, unknown> | null; error?: string | null }
type ProjectData = SceneViews & { title?: string; plan?: Record<string, unknown> | null; scenarioPath?: string | null }

const stageCopy: Record<WorkflowStage, { index: string; eyebrow: string; title: string; description: string }> = {
  plan: { index: "02", eyebrow: "MISSION PLAN", title: "任务规划", description: "整理任务意图、约束和执行任务，形成可追溯的计划版本。" },
  run: { index: "03", eyebrow: "SIMULATION RUN", title: "运行想定", description: "检查运行输入，查看仿真状态和每次运行的记录。" },
  analyze: { index: "04", eyebrow: "RESULT ANALYSIS", title: "结果分析", description: "从仿真事件中查看探测、武器事件和目标达成情况。" },
  revise: { index: "05", eyebrow: "STRATEGY REVISION", title: "策略修改", description: "结合每轮运行结果调整任务计划，并保留迭代记录。" },
}

export function WorkflowStageView({ stage, project, runs, iterations, mapSettings }: {
  stage: WorkflowStage
  project: ProjectData | null
  runs: RunData[]
  iterations: IterationData[]
  mapSettings: MapViewSettings
}) {
  if (stage === "plan") return <PlanPage project={project} settings={mapSettings} />
  if (stage === "run") return <RunPage project={project} runs={runs} />
  if (stage === "analyze") return <AnalysisPage runs={runs} iterations={iterations} />
  return <RevisionPage project={project} iterations={iterations} />
}

function PlanPage({ project, settings }: { project: ProjectData | null; settings: MapViewSettings }) {
  const [fitRequest, fit] = useState(0)
  const [mapStatus, setMapStatus] = useState("加载底图中")
  const scene = savedPlanScene(project)
  const plan = project?.plan
  const tasks = Array.isArray(plan?.tasks) ? plan.tasks.filter(isRecord) : []
  return <StagePage stage="plan" status={plan ? "计划已保存" : "等待规划"}>
    {!plan ? <EmptyStage icon="02" title="从任务意图开始规划" description="在右侧对话中说明任务目标、限制条件和期望效果。Agent 会整理任务列表，并保存成一个计划版本。" prompts={["说明任务意图与成功标准", "补充时间、空域或兵力约束", "要求 Agent 把任务拆成可执行阶段"]} /> : <>
      <div className="stage-metrics three">
        <Metric label="计划状态" value="已保存" detail="版本化记录" accent="green" />
        <Metric label="任务数量" value={String(tasks.length)} detail="个执行任务" />
        <Metric label="关联场景" value={scene ? "已关联" : "未关联"} detail={scene?.title || "未记录可用的场景版本"} />
      </div>
      {scene && <section aria-label="保存计划时的场景">
        <div className="map-toolbar">
          <div><b>规划时的态势</b><span> · {scene.title} · {scene.platforms?.length ?? 0} 个平台</span></div>
          <div><span className="map-mode">{mapStatus}</span>
            <button className="small-button" onClick={() => fit(n => n + 1)}>适应视图</button>
          </div>
        </div>
        <div className="map-frame" style={{height: "clamp(250px, 34vh, 440px)"}}>
          <ScenarioMap {...{ scene, settings, fitRequest, onStatus: setMapStatus }} />
          <div className="map-legend">场景版本 {project?.planSceneRef}</div>
        </div>
      </section>}
      <div className="plan-layout">
        <div className="stage-card plan-narrative">
          <CardHeading eyebrow="MISSION INTENT" title={String(plan.title ?? "任务意图")} />
          <p className="plan-intent">{String(plan.intent ?? "尚未填写任务意图")}</p>
          <div className="constraint-block"><span>约束条件</span><p>{String(plan.constraints ?? "未记录额外约束")}</p></div>
        </div>
        <div className="stage-card">
          <CardHeading eyebrow="EXECUTION TASKS" title="执行任务" trailing={`${tasks.length} 项`} />
          {tasks.length ? <div className="task-list">{tasks.map((task, index) => <div className="task-card" key={index}>
            <span className="task-index">{String(index + 1).padStart(2, "0")}</span>
            <div><b>{String(task.name ?? task.goal ?? `任务 ${index + 1}`)}</b><p>{String(task.goal ?? task.description ?? "任务细节可在对话中补充")}</p></div>
            <span className="task-phase">{String(task.phase ?? "未分阶段")}</span>
          </div>)}</div> : <div className="stage-empty-inline">计划已保存，但还没有拆分的执行任务。</div>}
        </div>
      </div>
      <div className="stage-guidance"><span>✦</span><div><b>继续完善计划</b><p>可在对话中补充任务优先级、平台分工和完成条件；修改后会保存为新计划版本。</p></div></div>
    </>}
  </StagePage>
}

function RunPage({ project, runs }: { project: ProjectData | null; runs: RunData[] }) {
  const ready = Boolean(project?.scenarioPath && project.scene)
  return <StagePage stage="run" status={ready ? "想定就绪" : "等待想定"}>
    {!ready ? <EmptyStage icon="03" title="先生成一份可运行想定" description="运行前需要有已生成的场景和平台配置。回到初始态势页生成想定后，这里会显示输入摘要与运行历史。" prompts={["根据当前任务生成 AFSIM 想定", "检查当前场景能否运行", "说明运行前还缺少哪些配置"]} /> : <>
      <div className="run-ready-banner"><span className="ready-mark">✓</span><div><b>{project?.scene?.title ?? project?.title ?? "AFSIM 想定"}</b><p>场景文件已生成，可以在对话中请求启动仿真。</p></div><span className="ready-pill">READY</span></div>
      <div className="stage-metrics three">
        <Metric label="部署平台" value={String(project?.scene?.platforms?.length ?? 0)} detail="个实体" />
        <Metric label="区域" value={String(project?.scene?.areas?.length ?? 0)} detail="个任务区域" />
        <Metric label="历史运行" value={String(runs.length)} detail="次运行记录" accent="blue" />
      </div>
      <div className="stage-card run-input-card"><CardHeading eyebrow="RUN INPUT" title="运行输入" />
        <div className="run-input-row"><span>场景目录</span><code>{project?.scenarioPath}</code></div>
        <div className="run-approval-note"><span>⏵</span><div><b>运行需要人工确认</b><p>在右侧对话中请求运行。Agent 提交仿真操作后，B4 会显示审批步骤，确认后才会调用本机 AFSIM。</p></div></div>
      </div>
      <RunHistory runs={runs} />
    </>}
  </StagePage>
}

function AnalysisPage({ runs, iterations }: { runs: RunData[]; iterations: IterationData[] }) {
  const latest = runs[0]
  const detail = latest ? readRunSummary(latest.summary) : null
  const events = latest ? readEvents(latest.summary) : []
  const byType = detail?.byType ?? {}
  const eventTypes = Object.entries(byType).sort((a, b) => b[1] - a[1]).slice(0, 6)
  const runsById = new Map(runs.map((run) => [run.runId, run]))
  return <StagePage stage="analyze" status={latest ? (latest.status === "succeeded" ? "有运行结果" : "运行未成功") : "等待运行"}>
    {!latest ? <EmptyStage icon="04" title="运行完成后查看结果" description="此页面读取已保存的 AFSIM 运行记录。完成仿真后，Agent 可以继续分析事件并与任务目标对照。" prompts={["运行当前想定", "分析最近一次运行结果", "检查任务目标是否达成"]} /> : <>
      <section className="round-results-section">
        <div className="round-results-heading"><div><span className="eyebrow">ROUND-BY-ROUND REVIEW</span><h3>每轮规划结果</h3></div><span>{iterations.length} 轮</span></div>
        {iterations.length ? <div className="round-results-list">{iterations.map((iteration) => <RoundResultCard key={iteration.runId} iteration={iteration} run={runsById.get(iteration.runId)} />)}</div> : <div className="stage-empty-inline">目前还没有轮次规划记录。新运行会保存当轮计划、运行结果和失败原因。</div>}
      </section>
      <div className="analysis-run-banner"><div><span className="eyebrow">LATEST RUN</span><b>{latest.progress || latest.status}</b><small>{latest.runId}</small></div><StatusBadge status={latest.status} /></div>
      <div className="stage-metrics four">
        <Metric label="仿真时长" value={formatDuration(detail?.simulationDuration ?? 0)} detail="模拟时间" />
        <Metric label="记录事件" value={String(detail?.totalEvents ?? 0)} detail="条事件" />
        <Metric label="探测事件" value={String(detail?.detections ?? 0)} detail="次跟踪建立" accent="blue" />
        <Metric label="武器事件" value={String(detail?.weaponEvents ?? 0)} detail="条记录" accent="amber" />
      </div>
      <div className="analysis-grid">
        <div className="stage-card"><CardHeading eyebrow="EVENT DISTRIBUTION" title="事件类型" />
          {eventTypes.length ? <div className="event-bars">{eventTypes.map(([name, count]) => <div className="event-bar-row" key={name}><span>{name}</span><div><i style={{ width: `${Math.max(4, count / Math.max(1, ...eventTypes.map(([, n]) => n)) * 100)}%` }} /></div><b>{count}</b></div>)}</div> : <div className="stage-empty-inline">运行记录中没有可展示的事件分布。</div>}
        </div>
        <div className="stage-card"><CardHeading eyebrow="OBJECTIVES" title="目标评估" trailing={`${iterations.reduce((sum, item) => sum + (item.objectives?.length ?? 0), 0)} 项`} />
          {iterations.some((item) => item.objectives?.length) ? <div className="objective-list">{iterations.flatMap((item) => item.objectives ?? []).map((objective, index) => <div className="objective-item" key={`${objective.goal}-${index}`}><div><b>{objective.goal}</b><span className={`objective-${objective.status}`}>{objectiveStatus(objective.status)}</span></div><p>{objective.detail}</p></div>)}</div> : <div className="stage-empty-inline">还没有目标分析。可在对话中要求 Agent 对照计划评估运行结果。</div>}
        </div>
      </div>
      <div className="stage-card event-table-card"><CardHeading eyebrow="RECORDED EVENTS" title="关键事件" trailing={`${events.length} 条`} />
        {events.length ? <div className="event-table">{events.slice(0, 8).map((event, index) => <div className="event-row" key={`${event.type}-${index}`}><time>{formatDuration(event.time)}</time><b>{event.type}</b><span>{event.tracker || event.target || event.raw}</span></div>)}</div> : <div className="stage-empty-inline">没有关键事件记录；运行日志仍保存在工程文件中。</div>}
      </div>
    </>}
  </StagePage>
}

function RoundResultCard({ iteration, run }: { iteration: IterationData; run?: RunData }) {
  const status = run?.status ?? iteration.status ?? (iteration.exitCode === 0 ? "succeeded" : iteration.exitCode == null ? "unknown" : "failed")
  const summary = readRunSummary(run?.summary ?? iteration.summary)
  const plan = iteration.plan
  const tasks = Array.isArray(plan?.tasks) ? plan.tasks.filter(isRecord) : []
  const reason = run?.error || iteration.failureReason
  const failed = status !== "succeeded" && status !== "unknown"
  const reasonText = reason || (status === "succeeded" ? "无失败原因" : status === "unknown" ? "暂无运行结果" : "运行失败，但没有保存详细原因")
  const steps = [
    { label: "规划", done: Boolean(plan || iteration.strategy) },
    { label: "仿真", done: Boolean(run || iteration.exitCode != null) },
    { label: "结果", done: Boolean(iteration.objectives) },
    { label: "失败原因", done: status === "succeeded" || Boolean(reason) },
  ]
  return <article className="round-result-card">
    <header className="round-card-header">
      <div className="round-card-title"><span className="round-number">{String(iteration.round).padStart(2, "0")}</span><div><h4>第 {iteration.round} 轮 · {iteration.strategy || "未命名规划"}</h4><small>更新于 {formatDateTime(iteration.createdAt)}</small></div></div>
      <div className="round-card-actions"><RoundStatus status={status} /><span className="round-card-detail-hint">展开查看规划</span></div>
    </header>
    <div className={`round-card-progress ${failed ? "failed" : status === "succeeded" ? "succeeded" : "pending"}`} />
    <div className="round-workflow-steps">{steps.map((step, index) => <div className={step.done ? "round-step done" : "round-step"} key={step.label}><span>{step.done ? "✓" : index + 1}</span>{step.label}</div>)}</div>
    <div className="round-card-facts">
      <div className="round-fact plan-fact"><span className="round-fact-label">规划</span><b>{String(plan?.title ?? iteration.strategy ?? "规划快照未记录")}</b><p>{String(plan?.intent ?? (plan ? "未填写任务意图" : "这是旧轮次记录，当时没有保存独立规划快照。"))}</p><small>{plan ? `${tasks.length} 项任务` : "历史规划不可还原"}</small></div>
      <div className="round-fact result-fact"><span className="round-fact-label">运行结果</span><b>{roundStatusLabel(status)}</b><p>{summary.detections} 次探测 · {summary.weaponEvents} 条武器事件</p><small>{formatDuration((run?.durationMs ?? iteration.durationMs ?? 0) / 1000)} · exit {run?.exitCode ?? iteration.exitCode ?? "—"}</small></div>
      <div className={`round-fact failure-fact ${failed ? "has-failure" : ""}`}><span className="round-fact-label">失败原因</span><b>{failed ? "需要关注" : status === "succeeded" ? "无" : "待记录"}</b><p>{reasonText}</p></div>
    </div>
    <details className="round-card-details"><summary>查看完整规划与结果</summary><div className="round-detail-content">
      <div><b>规划约束</b><p>{String(plan?.constraints ?? (plan ? "没有单独记录约束。" : "历史轮次未保存计划快照。"))}</p></div>
      <div><b>当轮任务</b>{tasks.length ? <ul>{tasks.map((task, index) => <li key={index}>{String(task.name ?? task.goal ?? `任务 ${index + 1}`)}{task.phase ? ` · ${String(task.phase)}` : ""}</li>)}</ul> : <p>{plan ? "计划中没有任务条目。" : "历史轮次未保存任务明细。"}</p>}</div>
      <div><b>目标评估</b>{iteration.objectives?.length ? <ul>{iteration.objectives.map((objective, index) => <li key={index}>{objectiveStatus(objective.status)} · {objective.goal}：{objective.detail}</li>)}</ul> : <p>此轮尚未执行目标评估。</p>}</div>
      <div><b>运行编号</b><p className="round-run-id">{iteration.runId}</p></div>
    </div></details>
  </article>
}

function RevisionPage({ project, iterations }: { project: ProjectData | null; iterations: IterationData[] }) {
  const objectives = iterations.flatMap((item) => item.objectives ?? [])
  return <StagePage stage="revise" status={iterations.length ? `${iterations.length} 轮记录` : "等待迭代"}>
    {!iterations.length ? <EmptyStage icon="05" title="用运行结果推动下一轮策略" description="先完成一次仿真和结果分析，再与 Agent 讨论需要调整的任务、平台分工或执行顺序。保存后的修订计划会成为新的版本。" prompts={["根据最新分析结果提出策略调整", "修改任务顺序并说明原因", "保存一版新的任务计划"]} /> : <>
      <div className="revision-summary"><div><span className="eyebrow">ITERATION CYCLE</span><h2>策略迭代记录</h2><p>每轮运行与目标评估保留在这里，方便比较策略变化。</p></div><div className="revision-round-count"><b>{iterations.length}</b><span>轮记录</span></div></div>
      <div className="revision-layout">
        <div className="revision-timeline">{iterations.map((item, index) => <article className="revision-card" key={item.id ?? item.runId}>
          <div className="revision-marker"><span>{String(item.round).padStart(2, "0")}</span>{index < iterations.length - 1 && <i />}</div>
          <div className="stage-card revision-card-body"><div className="revision-card-heading"><div><span className="eyebrow">ROUND {String(item.round).padStart(2, "0")}</span><h3>{item.strategy || `第 ${item.round} 轮策略`}</h3></div><StatusBadge status={item.exitCode === 0 ? "succeeded" : "failed"} /></div>
            <div className="revision-meta"><span>{new Date(item.createdAt).toLocaleString("zh-CN")}</span><span>{formatDuration((item.durationMs ?? 0) / 1000)} 运行</span><span>exit {item.exitCode ?? "—"}</span></div>
            {item.objectives?.length ? <div className="revision-objectives">{item.objectives.map((objective, objectiveIndex) => <div className="objective-item" key={`${objective.goal}-${objectiveIndex}`}><div><b>{objective.goal}</b><span className={`objective-${objective.status}`}>{objectiveStatus(objective.status)}</span></div><p>{objective.detail}</p></div>)}</div> : <p className="revision-no-analysis">此轮尚未关联目标评估。</p>}
          </div>
        </article>)}</div>
        <aside className="stage-card revision-next"><span className="next-icon">↗</span><span className="eyebrow">NEXT ITERATION</span><h3>准备下一轮策略</h3><p>{objectives.length ? `最近记录了 ${objectives.length} 项目标评估。` : "可以先分析最近一次运行，再决定需要调整的策略。"} 在对话中说明修改方向，Agent 会更新计划并保留版本。</p><div className="revision-current-plan"><span>当前计划</span><b>{String(project?.plan?.title ?? project?.title ?? "尚未保存计划")}</b></div></aside>
      </div>
    </>}
  </StagePage>
}

function StagePage({ stage, status, children }: { stage: WorkflowStage; status: string; children: ReactNode }) {
  const copy = stageCopy[stage]
  return <div className="workflow-stage-page"><header className="stage-page-heading"><div><span className="eyebrow">{copy.index} / {copy.eyebrow}</span><p>{copy.description}</p></div><span className="stage-status-pill">{status}</span></header>{children}</div>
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

function RunHistory({ runs }: { runs: RunData[] }) {
  return <div className="stage-card run-history"><CardHeading eyebrow="RUN HISTORY" title="运行历史" trailing={`${runs.length} 次`} />
    {runs.length ? <div className="run-history-list">{runs.map((run, index) => <div className="run-history-item" key={run.runId}><span className="run-history-index">{String(runs.length - index).padStart(2, "0")}</span><div><b>{run.progress || `仿真运行 ${runs.length - index}`}</b><small>{run.runId}</small></div><span className="run-duration">{formatDuration((run.durationMs ?? 0) / 1000)}</span><StatusBadge status={run.status} /></div>)}</div> : <div className="stage-empty-inline">还没有运行记录。</div>}
  </div>
}

function StatusBadge({ status }: { status: string }) {
  const label = status === "succeeded" ? "成功" : status === "running" ? "运行中" : status === "cancelled" ? "已取消" : status === "timed_out" ? "超时" : "失败"
  return <span className={`status-badge ${status}`}>{label}</span>
}

function RoundStatus({ status }: { status: string }) {
  return <span className={`round-status ${status}`}><i />{roundStatusLabel(status)}</span>
}

function roundStatusLabel(status: string) {
  return status === "succeeded" ? "运行成功" : status === "running" ? "运行中" : status === "cancelled" ? "已取消" : status === "timed_out" ? "运行超时" : status === "failed" ? "运行失败" : "待运行"
}

function formatDateTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? "时间未记录" : date.toLocaleString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value)
}

function readRunSummary(summary: Record<string, unknown> | null) {
  const detail = isRecord(summary?.summary) ? summary.summary : {}
  return {
    totalEvents: numberValue(detail.totalEvents),
    detections: numberValue(detail.detections),
    weaponEvents: numberValue(detail.weaponEvents),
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

