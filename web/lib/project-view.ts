export const PROJECT_STAGES = ["generate", "plan", "run", "analyze", "revise"] as const
export type ProjectStage = (typeof PROJECT_STAGES)[number]

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}
}

export function projectTitleFromMessage(content: unknown) {
  const text = typeof content === "string" ? content : Array.isArray(content) ?
    content.map((part) => record(part).text).filter((part) => typeof part === "string").join(" ") : ""
  const line = text.trim().split(/\r?\n/, 1)[0]?.replace(/\s+/g, " ") ?? ""
  const explicitTitle = line.match(/^(?:请)?(?:创建|生成|新建).{0,12}?[「『“"]([^」』”"]+)[」』”"]/)?.[1]
  const title = explicitTitle ?? line
  const characters = Array.from(title)
  return characters.length > 32 ? characters.slice(0, 32).join("") + "…" : title
}

export function summarizeCheckpoint(checkpoint: unknown, threadId: string) {
  const state = record(checkpoint)
  const values = record(state.values)
  const saved = record(values.project)
  const project = saved.projectId === threadId ? saved : null
  const messages = (Array.isArray(values.messages) ? values.messages : []).map(record)
  const firstUser = messages.find((message) =>
    message.role === "user" || (Array.isArray(message.id) && message.id.at(-1) === "HumanMessage"),
  )
  const savedTitle = typeof project?.title === "string" ? project.title.trim() : ""
  const title = savedTitle && savedTitle !== "新建工程" && savedTitle !== "AFSIM 工程" ?
    savedTitle : projectTitleFromMessage(record(firstUser?.kwargs).content ?? firstUser?.content)

  const lastWithTools = messages.slice().reverse().find((message) => {
    const calls = record(message.kwargs).tool_calls ?? message.tool_calls
    return Array.isArray(calls) && calls.length > 0
  })
  const calls = record(lastWithTools?.kwargs).tool_calls ?? lastWithTools?.tool_calls
  const pendingSimulation = Array.isArray(state.next) && state.next.includes("__interrupt__") &&
    Array.isArray(calls) && calls.some((call) => record(call).name === "runScenario")
  const savedStage = project?.stage as ProjectStage | undefined
  const stage = pendingSimulation ? "run" : savedStage && PROJECT_STAGES.includes(savedStage) ? savedStage : "generate"
  return { title, stage, project, pendingSimulation }
}
