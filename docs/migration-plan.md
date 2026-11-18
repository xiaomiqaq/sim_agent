# Migration plan

## Phase 0 — Lock the boundaries

- Keep all changes under this directory; preserve the DSH implementation untouched.
- Pin B4, CopilotKit and Next dependencies and remove Python from startup requirements.
- Follow the B4 demo's Agent, typed tool, checkpoint, workspace and AG-UI patterns.
- Retain the first Python service as reference only until its behavior has TypeScript parity.

## Phase 1 — Runnable B4 shell

- B4 Agent route, tool approval, thread persistence and same-origin AG-UI proxy.
- Next.js workbench and offline map.
- Restore the active project snapshot from B4 thread state.
- Remaining: clean Windows B4 startup, real model turn, and streamed activity evidence.

## Phase 2 — Project state and initial situation

- Port thread/project binding and structured scene persistence to typed B4 tools.
- Port scenario generation and XML validation to TypeScript with safe versioned workspace outputs.
- Rebuild preview, entity list, map rendering and refresh restoration from checkpoint state.

## Phase 3 — Planning and simulation

- Persist versioned mission plans and port the WSF generator to TypeScript.
- Implement executable configuration, scenario validation, process launch, cancellation, progress and run manifests.
- Tie every run to project, scene hash and plan revision; preserve all output directories.

## Phase 4 — Analysis, objectives and iteration

- Port the event parser and objective rules to TypeScript.
- Persist summaries and objective assessments and render evidence-backed results.
- Add strategy iteration without overwriting prior runs.

## Phase 5 — Knowledge, settings and MCP

- Port blue-force knowledge CRUD/query to typed tools and workspace storage.
- Build model/provider and AFSIM settings with secrets stored server-side.
- Implement explicit MCP configuration and allowlisting.

## Phase 6 — Acceptance and migration

- Run the feature parity matrix against fixtures and a user-configured local AFSIM installation.
- Validate Windows paths, approval, cancellation, thread restoration and one complete model run.
- Document data import/export and recovery; leave the DSH bundle untouched until accepted parity.

No phase is complete until its artifacts and acceptance evidence are recorded.
