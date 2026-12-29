"use client"

import { CopilotChatConfigurationProvider, CopilotKitProvider } from "@copilotkit/react-core/v2"
import { isHistoricalRunError } from "../lib/replay-errors"
import { useCallback, useEffect, useRef, useState } from "react"
import { ProjectNameDialog } from "./components/ProjectNameDialog"
import { DeleteProjectDialog } from "./components/DeleteProjectDialog"
import { AfsimWorkbench } from "./components/AfsimWorkbench"

export type ProjectEntry = { threadId: string; title: string; updatedAt: number; userNamed?: boolean }

const PROJECTS_KEY = "afsim-planner-projects-v1"
const ACTIVE_KEY = "afsim-planner-thread-v1"

function readProjects(): ProjectEntry[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(PROJECTS_KEY) ?? "[]")
    if (!Array.isArray(value)) return []
    return value.filter((item): item is ProjectEntry =>
      !!item && typeof item === "object" && typeof item.threadId === "string" &&
      typeof item.title === "string" && typeof item.updatedAt === "number",
    )
  } catch {
    return []
  }
}

export default function Home() {
  const [threadId, setThreadId] = useState<string>()
  const [projects, setProjects] = useState<ProjectEntry[]>([])
  const [mobilePane, setMobilePane] = useState<"projects" | "workspace" | "chat">("chat")
  const [namingProject, setNamingProject] = useState(false)
  const [deletingProject, setDeletingProject] = useState<ProjectEntry | null>(null)
  const [chatError, setChatError] = useState<string | null>(null)

  const checkedTitles = useRef(new Set<string>())

  useEffect(() => {
    const saved = readProjects()
    const legacyThread = localStorage.getItem(ACTIVE_KEY)
    let next = saved
    if (!next.length && legacyThread) {
      next = [{ threadId: legacyThread, title: "新建工程", updatedAt: Date.now() }]
    }
    const active = localStorage.getItem(ACTIVE_KEY)
    if (!active || !next.some((project) => project.threadId === active)) {
      const first = next[0]
      if (first) {
        localStorage.setItem(ACTIVE_KEY, first.threadId)
        setThreadId(first.threadId)
      } else {
        setMobilePane("projects")
      }
    } else {
      setThreadId(active)
    }
    localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
    setProjects(next)
  }, [])

  const selectProject = useCallback((id: string) => {
    localStorage.setItem(ACTIVE_KEY, id)
    setChatError(null)
    setProjects((current) => {
      const next = current.map((project) => project.threadId === id ? { ...project, updatedAt: Date.now() } : project)
      localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
      return next
    })
    setThreadId(id)
  }, [])

  const createProject = useCallback((name: string) => {
    const title = name.trim()
    if (!title) return
    const entry: ProjectEntry = { threadId: crypto.randomUUID(), title, updatedAt: Date.now(), userNamed: true }
    setProjects((current) => {
      const next = [entry, ...current]
      localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
      return next
    })
    localStorage.setItem(ACTIVE_KEY, entry.threadId)
    setThreadId(entry.threadId)
    setMobilePane("chat")
    setNamingProject(false)
    setChatError(null)
  }, [])

  const deleteProject = useCallback(async (entry: ProjectEntry, deleteData: boolean) => {
    if (deleteData) {
      const response = await fetch(`/api/projects/${encodeURIComponent(entry.threadId)}`, { method: "DELETE" })
      if (!response.ok) {
        const result = await response.json().catch(() => ({})) as { error?: string }
        throw new Error(result.error || "删除数据失败，请重试")
      }
    }
    const current = readProjects()
    const next = current.filter((project) => project.threadId !== entry.threadId)
    localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
    setProjects(next)
    checkedTitles.current.delete(entry.threadId)
    if (localStorage.getItem(ACTIVE_KEY) === entry.threadId) {
      const replacement = next[0]?.threadId
      if (replacement) localStorage.setItem(ACTIVE_KEY, replacement)
      else localStorage.removeItem(ACTIVE_KEY)
      setThreadId(replacement)
      setChatError(null)
      if (!replacement) setMobilePane("projects")
    }
    setDeletingProject(null)
  }, [])

  const updateProjectTitle = useCallback((id: string, title: string) => {
    setProjects((current) => {
      if (!current.some((project) => project.threadId === id && !project.userNamed && project.title !== title)) return current
      const next = current.map((project) => project.threadId === id && !project.userNamed ? { ...project, title } : project)
      localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
      return next
    })
  }, [])

  useEffect(() => {
    for (const { threadId: id, userNamed } of projects) {
      if (userNamed || id === threadId || checkedTitles.current.has(id)) continue
      checkedTitles.current.add(id)
      void fetch(`/api/projects/${encodeURIComponent(id)}?summary`)
        .then(async (response) => {
          if (response.status === 404) {
            updateProjectTitle(id, "新建工程")
          } else if (response.ok) {
            const { title } = await response.json() as { title?: string }
            updateProjectTitle(id, title || "新建工程")
          }
        })
        .catch(() => checkedTitles.current.delete(id))
    }
  }, [projects, threadId, updateProjectTitle])

  return (
    <CopilotKitProvider runtimeUrl="/api/copilotkit" useSingleEndpoint={false} defaultThrottleMs={100} enableInspector={false}
      onError={({ error, code, context }) => {
        // Historical failures still reach B4Activity and keep their failed status.
        if (isHistoricalRunError(code, context) || error.name === "AbortError") return
        console.error(`[AFSIM Agent] ${code}:`, error)
        setChatError(error.message)
      }}>
      {chatError && <div role="alert" className="agent-error-banner"><span>对话请求失败：{chatError}</span><button onClick={() => setChatError(null)} aria-label="关闭错误提示">关闭</button></div>}
      <CopilotChatConfigurationProvider key={threadId} threadId={threadId}>
        <AfsimWorkbench
          key={threadId}
          threadId={threadId}
          mobilePane={mobilePane}
          onMobilePaneChange={setMobilePane}
          projects={projects}
          onSelectProject={selectProject}
          onCreateProject={() => setNamingProject(true)}
          onDeleteProject={setDeletingProject}
          onUpdateProjectTitle={updateProjectTitle}
        />
      </CopilotChatConfigurationProvider>
      {deletingProject && <DeleteProjectDialog project={deletingProject} onDelete={deleteProject} onClose={() => setDeletingProject(null)} />}
      {namingProject && <ProjectNameDialog onCreate={createProject} onClose={() => setNamingProject(false)} />}
    </CopilotKitProvider>
  )
}
