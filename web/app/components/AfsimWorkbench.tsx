"use client"

import { B4Activity, useB4ChatSlots } from "@b4run/ag-ui/react/copilotkit"
import { CopilotChat, useAgent, UseAgentUpdate } from "@copilotkit/react-core/v2"
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent } from "react"
import type { ProjectEntry } from "../page"
import { ScenarioMap } from "./ScenarioMap"
import { DEFAULT_MAP_SETTINGS, type MapViewSettings } from "./ui-settings"
import { SettingsDialog } from "./SettingsDialog"
import { WorkflowStageView } from "./WorkflowStageViews"

const stages = [
  ["generate", "01", "初始态势"],
  ["plan", "02", "任务规划"],
  ["run", "03", "运行想定"],
  ["analyze", "04", "结果分析"],
  ["revise", "05", "策略修改"],
] as const
type Stage = (typeof stages)[number][0]
type Project = { title: string; stage: Stage; scene: Scene | null; plan: Record<string, unknown> | null; iterations?: Iteration[]; runs?: Run[] }
type Scene = { title?: string; platforms?: Array<Record<string, unknown>>; areas?: Array<Record<string, unknown>> }
type Iteration = { id: number; round: number; strategy: string; runId: string; exitCode: number | null; durationMs: number | null; summary: Record<string, unknown> | null; objectives: Array<{ goal: string; status: string; detail: string }> | null; createdAt: string }
type Run = { runId: string; status: string; progress: string; exitCode: number | null; durationMs: number | null; summary: Record<string, unknown> | null }
type ResizeSide = "left" | "right"
type WorkbenchProps = {
  threadId?: string
  mobilePane: "projects" | "workspace" | "chat"
  onMobilePaneChange: (pane: "projects" | "workspace" | "chat") => void
  projects: ProjectEntry[]
  onSelectProject: (id: string) => void
  onCreateProject: () => void
  onDeleteProject: (entry: ProjectEntry) => void
  onUpdateProjectTitle: (id: string, title: string) => void
}

function Conversation({ threadId }: { threadId: string }) {
  return <CopilotChat threadId={threadId} {...useB4ChatSlots()} className="chat-transcript" />
}

export function AfsimWorkbench({ threadId, mobilePane, onMobilePaneChange, projects, onSelectProject, onCreateProject, onDeleteProject, onUpdateProjectTitle }: WorkbenchProps) {
  const { agent } = useAgent({
    updates: [UseAgentUpdate.OnRunStatusChanged],
  })
  const [snapshot, setSnapshot] = useState<{ project: Project | null; stage: Stage; title: string; pendingSimulation: boolean }>()
  const [view, setView] = useState<{ from: Stage; stage: Stage }>()
  const [fitRequest, setFitRequest] = useState(0)
  const [mapStatus, setMapStatus] = useState("离线示意图")
  const [railWidth, setRailWidth] = useState(248)
  const [chatWidth, setChatWidth] = useState(380)
  const [isResizing, setIsResizing] = useState(false)
  const [projectMenu, setProjectMenu] = useState<{ id: string; left: number; top: number } | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [settingsLoaded, setSettingsLoaded] = useState(false)
  const [mapSettings, setMapSettings] = useState<MapViewSettings>(DEFAULT_MAP_SETTINGS)
  const activeResize = useRef<ResizeSide | null>(null)
  const project = snapshot?.project ?? null
  const currentStage = snapshot?.stage ?? "generate"
  const stage = view?.from === currentStage ? view.stage : currentStage
  const activeAgent = agent.threadId === threadId
  const running = activeAgent && agent.isRunning
  const entry = projects.find((item) => item.threadId === threadId)
  const projectTitle = entry?.userNamed ? entry.title : snapshot?.title || (entry?.title !== "新建工程" ? entry?.title : undefined)
  const iterations = (project?.iterations as Iteration[] | undefined) ?? []
  const runs = (project?.runs as Run[] | undefined) ?? []

  useEffect(() => {
    if (!threadId) return
    const controller = new AbortController()
    let inFlight = false
    const refresh = async () => {
      if (inFlight || controller.signal.aborted) return
      inFlight = true
      try {
        const response = await fetch(`/api/projects/${encodeURIComponent(threadId)}`, { signal: controller.signal })
        if (response.ok) {
          const result = await response.json()
          if (!controller.signal.aborted) setSnapshot(result)
        } else if (response.status === 404 && !controller.signal.aborted) {
          setSnapshot({ title: "", stage: "generate", project: null, pendingSimulation: false })
        }
      } catch { /* A later poll or turn can retry without interrupting chat. */ }
      finally { inFlight = false }
    }
    void refresh()
    const timer = running ? window.setInterval(refresh, 1200) : window.setTimeout(refresh, 700)
    return () => {
      controller.abort()
      window.clearInterval(timer)
      window.clearTimeout(timer)
    }
  }, [threadId, running])

  useEffect(() => {
    if (snapshot && threadId) onUpdateProjectTitle(threadId, snapshot.title || "新建工程")
  }, [onUpdateProjectTitle, snapshot, threadId])
  useEffect(() => {
    try {
      const saved = localStorage.getItem("afsim-planner-ui-settings-v1")
      if (saved) {
        const parsed = JSON.parse(saved) as Partial<MapViewSettings>
        setMapSettings({ ...DEFAULT_MAP_SETTINGS, ...parsed })
      }
    } catch { /* Keep the defaults if browser storage is invalid. */ }
    setSettingsLoaded(true)
  }, [])
  useEffect(() => {
    if (settingsLoaded) localStorage.setItem("afsim-planner-ui-settings-v1", JSON.stringify(mapSettings))
  }, [mapSettings, settingsLoaded])

  useEffect(() => {
    if (!projectMenu) return
    const close = (event: MouseEvent) => {
      const target = event.target as Element
      if (!target.closest(".project-actions") && !target.closest(".project-menu")) setProjectMenu(null)
    }
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setProjectMenu(null) }
    document.addEventListener("click", close)
    document.addEventListener("keydown", escape)
    return () => { document.removeEventListener("click", close); document.removeEventListener("keydown", escape) }
  }, [projectMenu])

  function beginResize(side: ResizeSide, event: ReactPointerEvent<HTMLDivElement>) {
    event.preventDefault()
    activeResize.current = side
    setIsResizing(true)
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  function moveResize(event: ReactPointerEvent<HTMLElement>) {
    if (activeResize.current === "left") setRailWidth(Math.min(340, Math.max(190, event.clientX)))
    if (activeResize.current === "right") setChatWidth(Math.min(520, Math.max(300, window.innerWidth - event.clientX)))
  }
  function endResize() { activeResize.current = null; setIsResizing(false) }
  function resizeByKeyboard(side: ResizeSide, event: ReactKeyboardEvent<HTMLDivElement>) {
    const direction = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0
    if (!direction) return
    event.preventDefault()
    if (side === "left") setRailWidth((width) => Math.min(340, Math.max(190, width + direction * 16)))
    else setChatWidth((width) => Math.min(520, Math.max(300, width - direction * 16)))
  }

  return (
    <main data-mobile-pane={mobilePane} className={`app-shell${isResizing ? " is-resizing" : ""}`} style={{ "--rail-width": `${railWidth}px`, "--chat-width": `${chatWidth}px` } as CSSProperties} onPointerMove={moveResize} onPointerUp={endResize} onPointerCancel={endResize}>
      <nav className="mobile-panes" aria-label="工作台视图">
        <button aria-pressed={mobilePane === "projects"} onClick={() => onMobilePaneChange("projects")}>工程</button>
        <button aria-pressed={mobilePane === "workspace"} onClick={() => onMobilePaneChange("workspace")}>工作区</button>
        <button aria-pressed={mobilePane === "chat"} onClick={() => onMobilePaneChange("chat")}>对话</button>
      </nav>
      <aside className="project-rail">
        <div className="brand"><span className="brand-mark">A</span><span><b>AFSIM</b><small>PLANNER WORKBENCH</small></span></div>
        <div className="rail-section-header"><span>工程列表</span><span className="project-count">{projects.length}</span></div>
        <div className="project-list" aria-label="工程列表">
          {projects.map((item) => <div key={item.threadId} className={item.threadId === threadId ? "project-item active" : "project-item"}>
            <button className="project-select" onClick={() => { setProjectMenu(null); onSelectProject(item.threadId) }} aria-current={item.threadId === threadId ? "true" : undefined} title={item.title}>
              <span className="project-item-icon">▱</span><span className="project-item-copy"><b>{(item.userNamed || (item.title && item.title !== "新建工程")) ? item.title : `未命名工程 · ${item.threadId.slice(-4)}`}</b><small>{new Date(item.updatedAt).toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit" })} 更新</small></span>{item.threadId === threadId && <i className="project-active-mark" />}
            </button>
            <div className="project-actions"><button className="project-menu-button" aria-label={`工程 ${item.title} 的操作`} aria-haspopup="menu" aria-expanded={projectMenu?.id === item.threadId} onClick={(event) => {
              const box = event.currentTarget.getBoundingClientRect()
              setProjectMenu(projectMenu?.id === item.threadId ? null : { id: item.threadId, left: Math.max(8, box.right - 104), top: Math.min(box.bottom, window.innerHeight - 58) })
            }}>⋯</button></div>
          </div>)}
          {!projects.length && <div className="project-list-empty">还没有工程</div>}
        </div>
        {projectMenu && <div className="project-menu" role="menu" style={{ left: projectMenu.left, top: projectMenu.top }}><button role="menuitem" onClick={() => {
          const selected = projects.find((project) => project.threadId === projectMenu.id)
          setProjectMenu(null)
          if (selected) onDeleteProject(selected)
        }}>删除工程</button></div>}
        <button className="new-project" onClick={onCreateProject}><span>＋</span> 新建工程</button>
        <div className="rail-spacer" />
        <button className="settings-button" onClick={() => setSettingsOpen(true)}><span className="settings-gear">⚙</span><span>配置</span><span className="settings-chevron">›</span></button>
        <div className="rail-footer"><span className="status-dot" />B4 Agent</div>
      </aside>

      <div className="pane-splitter" role="separator" aria-orientation="vertical" aria-label="调整工程列表宽度" aria-valuemin={190} aria-valuemax={340} aria-valuenow={railWidth} tabIndex={0} onPointerDown={(event) => beginResize("left", event)} onKeyDown={(event) => resizeByKeyboard("left", event)} />

      <section className="workspace-column">
        <header className="workspace-header"><div><span className="eyebrow">AFSIM SCENARIO WORKSPACE</span><h1>{stages.find(([id]) => id === stage)?.[2]}</h1></div><div className="header-actions"><span className="connection-pill"><i />{snapshot?.pendingSimulation ? "等待运行审批" : `当前 · ${stages.find(([id]) => id === currentStage)?.[2]}`}</span></div></header>
        <div className="stage-tabs">{stages.map(([id, n, label]) => <button key={id} className={stage === id ? "stage-tab active" : "stage-tab"} aria-pressed={stage === id} onClick={() => setView({ from: currentStage, stage: id })}><span>{n}</span>{label}{currentStage === id && <i className="stage-current-dot" aria-label="当前工程阶段" />}</button>)}</div>
        {stage === "generate" ? <>
          <div className="map-toolbar"><div><b>{project?.scene?.title || "态势地图"}</b><span> · {project?.scene?.platforms?.length ?? 0} 个平台 · {project?.scene?.areas?.length ?? 0} 个区域</span></div><div><span className="map-mode">{mapStatus}</span><button className="small-button" onClick={() => setFitRequest((request) => request + 1)}>适应视图</button></div></div>
          <div className="map-frame"><ScenarioMap scene={project?.scene ?? null} settings={mapSettings} fitRequest={fitRequest} onStatus={setMapStatus} /><div className="map-legend"><span><i className="legend-red" />红方</span><span><i className="legend-blue" />蓝方</span><span><i className="legend-green" />区域</span><span><i style={{ background: "#f6b84c" }} />交战线</span></div>{!project?.scene && <div className="map-empty"><span className="empty-cross">＋</span><b>在对话中描述你的想定</b><p>Agent 生成后，平台、航迹和区域会显示在这里</p></div>}</div>
          <section className="result-panel"><div className="result-heading"><div><span className="eyebrow">PROJECT OUTPUT</span><h2>场景实体</h2></div><span className="quiet-tag">{project?.scene ? "已保存" : "等待输入"}</span></div>
            {project?.scene ? <div className="entity-list">{(project.scene.platforms ?? []).map((p, i) => <div className="entity-row" key={`${String(p.name)}-${i}`}><span className={p.side === "blue" || p.side === "蓝方" ? "entity-dot blue" : "entity-dot red"} /><b>{String(p.name ?? `平台 ${i + 1}`)}</b><small>{String(p.type ?? "AFSIM platform")}</small><span>{p.lat != null && p.lon != null ? `${String(p.lat)}, ${String(p.lon)}` : "位置已记录"}</span></div>)}</div> : <div className="empty-output">在对话中描述想定，生成后的平台、航迹和区域会显示在这里。</div>}
          </section>
        </> : <WorkflowStageView stage={stage} threadId={threadId} project={project} runs={runs} iterations={iterations} mapSettings={mapSettings} />}
      <footer className="workspace-footer"><span>本地工程数据 · 版本化保存</span><span>{iterations.length} 轮记录 · AFSIM Planner / B4.run</span></footer>
      </section>

      <div className="pane-splitter" role="separator" aria-orientation="vertical" aria-label="调整对话栏宽度" aria-valuemin={300} aria-valuemax={520} aria-valuenow={chatWidth} tabIndex={0} onPointerDown={(event) => beginResize("right", event)} onKeyDown={(event) => resizeByKeyboard("right", event)} />

      <aside className="agent-column"><div className="agent-header"><div><span className="agent-avatar">✳</span><span><b>AFSIM Agent</b><small>场景规划与分析</small></span></div><button className="icon-button" title="对话选项">···</button></div><div className="agent-context"><span className="context-spark">✦</span><span>当前工程上下文</span><b>{projectTitle || "尚未生成工程"}</b></div>{threadId ? <B4Activity key={threadId}><Conversation threadId={threadId} /></B4Activity> : <div className="chat-loading">请先新建工程</div>}<div className="agent-hint">Agent 生成的结果会写入工程，并同步到工作区。</div></aside>
      {settingsOpen && <SettingsDialog settings={mapSettings} onChange={setMapSettings} onClose={() => setSettingsOpen(false)} />}
    </main>
  )
}
