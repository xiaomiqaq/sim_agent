import { exportArtifact } from "../../../lib/artifact-export.js"
import type { B4ToolContext, ToolDisplay } from "@b4run/sdk"
import { randomUUID } from "node:crypto"
import { projectFile, readProject, writeProject } from "../../../lib/project-store.js"
import type { MissionTask } from "../../../lib/domain.js"

interface SavedPlan {
  ok: true
  exportPath?: string
  exportWarning?: string
  projectId: string
  plan: Record<string, unknown>
  planPath: string
  files: string[]
}
type SavePlanInput = { readonly title: string; readonly intent: string; readonly constraints: string; readonly tasks: readonly MissionTask[] }
type SavePlanOutput = { result: SavedPlan; state: { project: Record<string, unknown> } }

/** Save a structured mission plan as a versioned project artifact. */
export default async (
  input: SavePlanInput,
  ctx: B4ToolContext,
): Promise<SavePlanOutput> => {
  const project = await readProject(ctx)
  const planPath = `${projectFile(ctx, `plans/${new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z")}-${randomUUID().slice(0, 8)}`)}`
  const plan = { ...input, tasks: [...input.tasks] }
  const markdown = [
    `# ${plan.title}`,
    "",
    "## 意图",
    "",
    plan.intent || "（未填写）",
    "",
    "## 约束",
    "",
    plan.constraints || "（未填写）",
    "",
    "## 任务",
    ...plan.tasks.flatMap((task, index) => ["", `### ${index + 1}. ${task.name ?? task.goal ?? `任务 ${index + 1}`}${task.phase ? `（${task.phase}）` : ""}`, ...Object.entries(task).filter(([key, value]) => !["name", "goal", "phase"].includes(key) && value != null && value !== "").map(([key, value]) => `- ${key}: ${String(value)}`)]),
    "",
  ].join("\n")
  await ctx.fs.writeFile(`${planPath}/plan.json`, `${JSON.stringify(plan, null, 2)}\n`)
  await ctx.fs.writeFile(`${planPath}/plan.md`, markdown)
  await ctx.fs.writeFile(`${planPath}/meta.json`, `${JSON.stringify({ projectId: project.projectId, createdAt: new Date().toISOString() }, null, 2)}\n`)
  const next = { ...project, title: plan.title, stage: "plan" as const, plan, planPath }
  const saved = await writeProject(ctx, next)
  const exported = await exportArtifact("plans", planPath)
  return { result: { ok: true, ...exported, projectId: project.projectId, plan, planPath, files: ["plan.json", "plan.md", "meta.json"] }, state: saved.state }
}

export const display = {
  icon: "write",
  running: ({ title }) => `Saving mission plan: ${title}`,
  done: (_input, { result }) => [
    `Saved ${result.files.join(", ")} to ${result.planPath}`,
    result.exportPath ? `已导出到 ${result.exportPath}` : result.exportWarning,
  ].filter(Boolean).join(" · "),
  failed: (input) => `Could not save mission plan: ${input.title}`,
} satisfies ToolDisplay<SavePlanInput, SavePlanOutput>
