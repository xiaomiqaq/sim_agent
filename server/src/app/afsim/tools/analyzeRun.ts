import type { B4ToolContext, ToolDisplay } from "@b4run/sdk"
import { readProject, writeProject } from "../../../lib/project-store.js"

interface ObjectiveReport {
  ok: true
  runId: string
  round: number
  allMet: boolean
  objectives: Array<{ goal: string; status: "met" | "not_met" | "unknown"; detail: string }>
  summary: Record<string, unknown>
}

/** Assess the latest completed simulation against the saved mission objectives. */
export default async (input: { readonly runId: string }, ctx: B4ToolContext): Promise<{ result: ObjectiveReport; state: { project: Record<string, unknown> } }> => {
  const project = await readProject(ctx)
  const run = project.runs.find((item) => item.runId === input.runId)
  if (!run || run.status !== "succeeded") throw new Error("Only a successful run can be analyzed")
  const iteration = project.iterations.find((item) => item.runId === input.runId)
  const summary = (run.summary ?? {}) as Record<string, unknown>
  const counts = (summary.summary ?? summary) as Record<string, unknown>
  const plan = (iteration?.plan as Record<string, unknown> | null | undefined) ?? project.plan
  const tasks = Array.isArray(plan?.tasks) ? plan.tasks as Array<Record<string, unknown>> : []
  const objectives = tasks.map((task,index) => {
    const name = String(task.name ?? task.goal ?? `目标 ${index+1}`)
    const phase = String(task.phase ?? "")
    if (phase === "警戒" || name.includes("巡逻")) {
      const count=Number(counts.detections ?? 0)
      return {goal:name,status:count>0?"met" as const:"not_met" as const,detail:count?`检测到 ${count} 个目标`:"无检测事件"}
    }
    if (phase === "拦截" || name.includes("拦截")) {
      const count=Number(counts.weaponEvents ?? 0)
      return {goal:name,status:count>0?"met" as const:"not_met" as const,detail:count?`记录到 ${count} 次武器事件`:"无武器事件"}
    }
    return {goal:name,status:"unknown" as const,detail:"现有事件规则不能自动判定，需人工复核"}
  })
  const round = Number(iteration?.round ?? project.iterations.length)
  const next = { ...project, stage:"analyze" as const, iterations: project.iterations.map((item) => item.runId === input.runId ? { ...item, objectives } : item) }
  const saved = await writeProject(ctx,next)
  return { result:{ok:true,runId:input.runId,round,allMet:objectives.length>0&&objectives.every(x=>x.status==="met"),objectives,summary:counts},state:saved.state }
}

export const display = {
  icon: "chart",
  running: () => "Comparing simulation evidence with mission objectives",
  done: (_input, output) => `Analyzed iteration ${output.result.round}: ${output.result.objectives.length} objectives`,
  failed: () => "Objective analysis failed",
} satisfies ToolDisplay<{ readonly runId: string }, { result: ObjectiveReport; state: { project: Record<string, unknown> } }>
