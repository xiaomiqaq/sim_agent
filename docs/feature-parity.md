# Feature parity and migration checklist

Status key: `pending` means not yet implemented in this workspace. The legacy DSH implementation is the reference for behavior.

| Area | Required behavior | Reference | New project status |
|---|---|---|---|
| Runtime | No DSH dependency; B4.run Agent runtime; separate web workbench | `dsh_plugin/afsim-planner-dsh` and `b4run-playground` | TypeScript B4 + Next scaffolded; Windows full chat not verified |
| Sessions/projects | Isolated project per conversation; restore project, stage, artifacts and status after refresh; fork-safe IDs | `project-api.js`, `project-store.js`, `project-session.js` | B4 checkpoint/workspace snapshot and browser-local project switcher implemented; importing all server threads pending |
| Initial situation | Natural-language and structured scenario input; template prompts; generate/update scenario; preview; entity list; map rendering | DSH Client and scenario generator | B4 tool, versioned TypeScript generator and offline map scaffolded; template picker/settings pending |
| Scenario generation | Preserve models.xml/TrackLines template behavior, validation, warnings, file inventory and output isolation | `afsim-scenario-skill/scripts/generate_scenario_project.py` | TypeScript generator started; parity and AFSIM validation pending |
| Mission plan | Capture intent, constraints, tasks; save versioned `plan.json`, `plan.md`, `meta.json`; display summary | DSH `afsim_save_plan` and project API | B4 tool writes versioned workspace artifacts; plan view displays intent, constraints and tasks; end-to-end verification pending |
| Generate from plan | Convert plan to scenario; optional blue-force KB selection; generate WSF inputs | IMPL2 K2 / existing tool | pending |
| Simulation | Run configured `scenario_check`/`mission`; timeout/cancel; progress/errors; retain stdout/stderr, exit code, duration, version and input hash | IMPL2 K3 / `generate_wsf_scenario.py` | Node runner/approval tool scaffolded; WSF generation and verification pending |
| Analysis | Parse run outputs; summarize events/platforms; assess objectives from plan; source each result to run artifacts | `parse_run_output.py`, `afsim_analyze_objectives` | Basic TypeScript event parser/objective tool; analysis view has per-round plan/result/failure cards and event/objective summaries; platform attribution and source evidence pending |
| Iterations | Preserve every run; strategy note; round number; before/after metrics and objective status; rerun action | SQLite `iterations` and current UI | New rounds persist plan snapshots, strategy, result summary, failure reason and objectives; per-round cards implemented; before/after comparison and rerun action pending. Legacy rounds may lack plan snapshots. |
| Blue-force KB | Search/add/list/delete entries; optional location/type filters; feed scenario generation | SQLite `kb_blue_force`, K5 | Owner-scoped TypeScript add/search tools started; delete/UI pending |
| Chat activities | Stream assistant text, progress/tool cards, errors, cancellation and approval states | DSH eventSource UI; B4 AG-UI activity model | pending |
| MCP | Configurable endpoint/status; expose allowlisted tools to Agent without hard-coded credentials | DSH native MCP configuration | pending; decide B4-side adapter/server design |
| Model settings | Configurable compatible provider/model/key; key stored server-side; connection check and clear errors | DSH model settings | pending |
| Map | MapLibre; offline schematic default; optional PMTiles/style/XYZ; scene entities, tracks, areas, selection and fit bounds | existing DSH MapLibre Client | pending |
| Safety | Constrain output paths; immutable versions; project ownership; no arbitrary shell/path execution; no sensitive data committed | AGENTS.md/core-beliefs | Thread/principal-scoped paths and run approval scaffolded; full security review pending |

## Source reuse

2026-11-17: Added explicit historical-error marking on checkpoint replay and native v2 provider error handling. Refreshing a conversation retains past failed turns without re-reporting them as current failures; new run/connection failures remain visible. Regression checks: `node --experimental-strip-types --test test/replay-errors.test.mjs`.

Copied into `vendor/afsim-scenario-skill/`: original scenario generator, WSF generator, run-output parser, reference docs, demo input and the `测试223` template. The template is copied into the B4 workspace; the Python scripts are retained as behavior references only. Changes to the TypeScript ports must preserve the source behavior and be tracked in this checklist.
