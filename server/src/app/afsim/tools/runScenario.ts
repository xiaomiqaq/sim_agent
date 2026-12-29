import type { B4ToolContext, ToolDisplay } from "@b4run/sdk"
import { executeScenario } from "../../../lib/afsim-runner.js"

interface RunRecord {
  runId: string
  projectId: string
  scenarioId: string
  status: string
  progress: string
  exitCode?: number | null
  durationMs?: number | null
  projectEntryPath: string
  inputFiles: string[]
  exportPath?: string
  exportWarning?: string
  stdoutPath: string | null
  stderrPath: string | null
  afsimVersion?: string | null
  summary?: Record<string, unknown> | null
}
type RunInput = { readonly scenarioId: string; readonly endTimeSeconds?: number; readonly strategy?: string }
type RunOutput = { result: RunRecord; state: { project: Record<string, unknown> } }

/** Run one exact saved scenario version. */
export default async (
  input: RunInput,
  ctx: B4ToolContext,
): Promise<RunOutput> => executeScenario(ctx,input)

export const display = {
  icon: "tool",
  running: () => "Running AFSIM simulation",
  done: (_input, { result }) => [
    `AFSIM run ${result.status} (exit ${result.exitCode ?? "—"})`,
    result.exportPath ? `工程已导出到 ${result.exportPath}` : `工程入口 ${result.projectEntryPath}`,
    result.exportWarning,
  ].filter(Boolean).join(" · "),
  failed: () => "AFSIM simulation failed",
} satisfies ToolDisplay<RunInput, RunOutput>
