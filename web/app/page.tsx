"use client"

import { CopilotChatConfigurationProvider, CopilotKitProvider } from "@copilotkit/react-core/v2"
import { isHistoricalRunError } from "../lib/replay-errors"
import { useCallback, useEffect, useState } from "react"
import { AfsimWorkbench } from "./components/AfsimWorkbench"

export type ProjectEntry = { threadId: string; title: string; updatedAt: number }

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
  const [chatError, setChatError] = useState<string | null>(null)

  useEffect(() => {
    const saved = readProjects()
    const legacyThread = localStorage.getItem(ACTIVE_KEY)
    let next = saved
    if (!next.length && legacyThread) {
      next = [{ threadId: legacyThread, title: "新建工程", updatedAt: Date.now() }]
    }
    const active = localStorage.getItem(ACTIVE_KEY)
    if (!active || !next.some((project) => project.threadId === active)) {
      const first = next[0] ?? { threadId: crypto.randomUUID(), title: "新建工程", updatedAt: Date.now() }
      if (!next.length) next = [first]
      localStorage.setItem(ACTIVE_KEY, first.threadId)
      setThreadId(first.threadId)
    } else {
      setThreadId(active)
    }
    localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
    setProjects(next)
  }, [])

  const selectProject = useCallback((id: string) => {
    localStorage.setItem(ACTIVE_KEY, id)
    setProjects((current) => {
      const next = current.map((project) => project.threadId === id ? { ...project, updatedAt: Date.now() } : project).sort((a, b) => b.updatedAt - a.updatedAt)
      localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
      return next
    })
    setThreadId(id)
  }, [])

  const createProject = useCallback(() => {
    const entry = { threadId: crypto.randomUUID(), title: "新建工程", updatedAt: Date.now() }
    setProjects((current) => {
      const next = [entry, ...current]
      localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
      return next
    })
    localStorage.setItem(ACTIVE_KEY, entry.threadId)
    setThreadId(entry.threadId)
  }, [])

  const updateProjectTitle = useCallback((id: string, title: string) => {
    setProjects((current) => {
      const next = current.map((project) => project.threadId === id ? { ...project, title, updatedAt: Date.now() } : project).sort((a, b) => b.updatedAt - a.updatedAt)
      localStorage.setItem(PROJECTS_KEY, JSON.stringify(next))
      return next
    })
  }, [])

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
          projects={projects}
          onSelectProject={selectProject}
          onCreateProject={createProject}
          onUpdateProjectTitle={updateProjectTitle}
        />
      </CopilotChatConfigurationProvider>
    </CopilotKitProvider>
  )
}
