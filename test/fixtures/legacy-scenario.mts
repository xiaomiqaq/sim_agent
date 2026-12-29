// Regression fixture only. Production source authoring lives in deep_agent/afsim_agent.py.
import { exportArtifact } from "../../server/src/lib/artifact-export.js"
import type { B4ToolContext, ToolDisplay } from "@b4run/sdk"
import { readProject, writeProject } from "../../server/src/lib/project-store.js"
import { generateScenarioFiles } from "../../server/src/lib/scenario-generator.js"
import type { ScenarioArea, ScenarioPlatform } from "../../server/src/lib/domain.js"

interface ScenarioResult {
  ok: true
  exportPath?: string
  exportWarning?: string
  output: string
  scenarioId: string
  scenarioPath: string
  models: number
  tracks: number
  warnings: string[]
  scene: { title: string; platforms: unknown[]; areas: unknown[] }
  checks: { xmlParsed: boolean; referencesValid: boolean; templateFilesPreserved: boolean }
}
type ScenarioInput = { readonly title: string; readonly deployment: readonly ScenarioPlatform[]; readonly areas: readonly ScenarioArea[]; readonly task?: string }
type ScenarioOutput = { result: ScenarioResult; state: { project: Record<string, unknown> } }

/** Generate a new validated AFSIM scenario version from structured forces and areas. */
export default async (
  input: ScenarioInput,
  ctx: B4ToolContext,
): Promise<ScenarioOutput> => {
  const project = await readProject(ctx)
  const generated = await generateScenarioFiles(ctx,input.title,input.deployment,input.areas)
  const scene = generated.scene
  const next = { ...project, title: input.title, stage: "generate" as const, scene, scenarioId: generated.scenarioId, scenarioPath: generated.output }
  const saved = await writeProject(ctx, next)
  const exported = await exportArtifact("scenarios", generated.output)
  return {
    result: { ok: true, ...exported, output: generated.output, scenarioId: generated.scenarioId, scenarioPath: generated.output, models: generated.models, tracks: generated.tracks, warnings: generated.warnings, scene, checks: generated.checks },
    state: saved.state,
  }
}

export const display = {
  icon: "tool",
  running: ({ title }) => `Generating scenario: ${title}`,
  done: (_input, { result }) => [
    `Generated ${result.models} models and ${result.tracks} tracks`,
    result.exportPath ? `已导出到 ${result.exportPath}` : result.exportWarning,
  ].filter(Boolean).join(" · "),
  failed: (input) => `Scenario generation failed: ${input.title}`,
} satisfies ToolDisplay<ScenarioInput, ScenarioOutput>
