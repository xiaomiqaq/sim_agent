import type { B4ToolContext } from "@b4run/sdk"
import { createHash } from "node:crypto"

export type ProjectStage = "generate" | "plan" | "run" | "analyze" | "revise"
export interface ProjectSnapshot {
  projectId: string
  title: string
  stage: ProjectStage
  scene: Record<string, unknown> | null
  plan: Record<string, unknown> | null
  scenarioPath: string | null
  scenarioId: string | null
  planPath: string | null
  runs: Array<Record<string, unknown>>
  iterations: Array<Record<string, unknown>>
  updatedAt: string
}

export function projectId(ctx: B4ToolContext): string {
  const id = ctx.threadId
  if (!id || !/^[A-Za-z0-9_-]{1,100}$/.test(id)) {
    throw new Error("This operation requires a valid active project thread")
  }
  return id
}

const ownerKey = (ctx: B4ToolContext) => createHash("sha256").update(ctx.principal?.id ?? "local").digest("hex").slice(0, 16)
const base = (ctx: B4ToolContext, id: string) => `projects/${ownerKey(ctx)}/${id}`
export const privateFile = (ctx: B4ToolContext, relative: string) => `private/${ownerKey(ctx)}/${relative}`

export function emptyProject(id: string): ProjectSnapshot {
  return {
    projectId: id,
    title: "AFSIM 工程",
    stage: "generate",
    scene: null,
    plan: null,
    scenarioPath: null,
    scenarioId: null,
    planPath: null,
    runs: [],
    iterations: [],
    updatedAt: new Date().toISOString(),
  }
}

export async function readProject(ctx: B4ToolContext): Promise<ProjectSnapshot> {
  const id = projectId(ctx)
  const raw = await ctx.fs.readFile(`${base(ctx, id)}/project.json`).catch(() => "")
  if (!raw) return emptyProject(id)
  const parsed: unknown = JSON.parse(raw)
  if (!parsed || typeof parsed !== "object" || (parsed as { projectId?: unknown }).projectId !== id) {
    throw new Error("Stored project data is invalid")
  }
  const stored = parsed as ProjectSnapshot
  if (stored.scenarioId !== undefined) return stored
  const candidate = typeof stored.scenarioPath === "string" ? stored.scenarioPath.split("/").at(-1) : undefined
  return { ...stored, scenarioId: candidate && /^[A-Za-z0-9_-]{1,100}$/.test(candidate) ? candidate : null }
}

export async function writeProject(ctx: B4ToolContext, project: ProjectSnapshot) {
  const id = projectId(ctx)
  if (project.projectId !== id) throw new Error("Project identity does not match the active thread")
  const next = { ...project, updatedAt: new Date().toISOString() }
  await ctx.fs.writeFile(`${base(ctx, id)}/project.json`, `${JSON.stringify(next, null, 2)}\n`)
  return { result: next, state: { project: next } }
}

export function projectFile(ctx: B4ToolContext, relative: string): string {
  return `${base(ctx, projectId(ctx))}/${relative}`
}

export function scenarioFile(ctx: B4ToolContext, scenarioId: string): string {
  if (!/^[A-Za-z0-9_-]{1,100}$/.test(scenarioId)) {
    throw new Error("scenarioId must identify a saved scenario version")
  }
  return projectFile(ctx, `scenarios/${scenarioId}`)
}
