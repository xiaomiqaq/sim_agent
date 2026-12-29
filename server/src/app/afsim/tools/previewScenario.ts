import type { B4ToolContext, ToolDisplay } from "@b4run/sdk"
import type { ScenarioArea, ScenarioPlatform } from "../../../lib/domain.js"
import { previewScenario } from "../../../lib/scenario-generator.js"

type PreviewInput = {
  readonly title: string
  readonly deployment: readonly ScenarioPlatform[]
  readonly areas: readonly ScenarioArea[]
  readonly purpose?: string
}

type PreviewOutput = {
  result: {
    ok: true
    persisted: false
    models: number
    tracks: number
    files: string[]
    warnings: string[]
    scene: { title: string; platforms: unknown[]; areas: unknown[] }
    checks: { xmlParsed: boolean; referencesValid: boolean; templateFilesPreserved: boolean }
  }
}

/** Validate and preview structured scenario input without creating a version or changing the current project. */
export default async (input: PreviewInput, ctx: B4ToolContext): Promise<PreviewOutput> => {
  const preview = await previewScenario(ctx,input.title,input.deployment,input.areas)
  return { result: { ok: true, persisted: false, ...preview } }
}

export const display = {
  icon: "tool",
  running: ({ title }) => `Previewing scenario: ${title}`,
  done: (_input, { result }) => `Validated ${result.models} models and ${result.tracks} tracks without saving`,
  failed: (input) => `Scenario preview failed: ${input.title}`,
} satisfies ToolDisplay<PreviewInput, PreviewOutput>
