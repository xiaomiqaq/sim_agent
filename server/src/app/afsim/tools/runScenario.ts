import type { B4ToolContext, ToolDisplay } from "@b4run/sdk"
import { executeScenario } from "../../../lib/afsim-runner.js"

interface RunRecord {
  runId: string
  projectId: string
  status: string
  progress: string
  exitCode?: number | null
  durationMs?: number | null
  afsimVersion?: string | null
  summary?: Record<string, unknown> | null
}
type RunInput = { readonly endTimeSeconds?: number; readonly strategy?: string }
type RunOutput = { result: RunRecord; state: { project: Record<string, unknown> } }

/** Run the project's current scenario through the configured local AFSIM installation. */
export default async (
  input: RunInput,
  ctx: B4ToolContext,
): Promise<RunOutput> => executeScenario(ctx,input)

export const display = {
  icon: "tool",
  running: () => "Running AFSIM simulation",
  done: (_input, output) => `AFSIM run ${output.result.status} (exit ${output.result.exitCode ?? "—"})`,
  failed: () => "AFSIM simulation failed",
} satisfies ToolDisplay<RunInput, RunOutput>
