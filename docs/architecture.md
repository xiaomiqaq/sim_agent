# Architecture

## Decision

Use the B4 NavLog demo's architecture and interaction model:

```text
Next.js / React / CopilotKit
       │ same-origin Next route; AG-UI SSE
       ▼
B4.run Node runtime (TypeScript)
  ├─ Agent route, typed tools, approval gates
  ├─ SQLite thread/checkpoint persistence
  ├─ project snapshots in B4 ctx.fs workspace
  ├─ TypeScript scenario, plan, run and analysis modules
  └─ Node child processes for configured AFSIM executables
```

The Python service created in the first prototype is retained only as migration reference. Neither the web app nor the B4 runtime starts it or calls it.

## Responsibilities

### Web client

- Owns the workbench presentation: browser-local project list, chat, five-step flow, MapLibre scene, plans, run status, per-round analysis cards and settings.
- Uses CopilotKit for chat state and `@b4run/ag-ui` activity rendering, following the B4 NavLog client.
- Uses a same-origin Next.js proxy to the B4 runtime; the browser does not need the Agent server's address or model-provider secrets.
- Reads the current project from B4 agent state, restored from thread checkpoints.
- Uses the native CopilotKit v2 provider with explicit error reporting. The checkpoint-history fetch marks restored `RUN_ERROR` events as historical; activity rendering retains their failure status, while only new errors trigger the current-error banner and console error. Live run streams are not filtered or rewritten.

### B4.run server

- Owns Agent prompts, model selection, tool schemas, thread/run identity, streaming, persistence and approvals.
- Typed tools call framework-independent TypeScript domain modules and use the scoped `ctx.fs` workspace for project artifacts.
- Constructs project paths from the trusted B4 thread and principal context. Model arguments never supply filesystem paths or owner identities.
- Invokes AFSIM executables only through allowlisted local configuration and Node child-process APIs.

### Workspace and persistence

- B4 SQLite checkpoints own the conversation state and restore the project's compact snapshot into the workbench.
- B4 `ctx.fs` owns versioned scenario/plan files, run manifests/logs and owner-scoped knowledge data.
- Each new run adds a round record with its plan snapshot, strategy, run status, result summary, failure reason and objective assessments. Older rounds created before plan snapshots were added may not have recoverable plan details.
- Preserve prior scenario, plan and run versions. The snapshot is a view/index; versioned artifacts remain the audit record.

## Request flow

1. CopilotKit sends a run to the Next `/api/copilotkit` route.
2. Next's B4 HTTP agent forwards it to `/agui/<encoded-route-id>`.
3. B4.run executes the Agent, emits AG-UI text/tool/activity/approval events and checkpoints the thread.
4. A typed tool runs deterministic TypeScript domain logic and writes through its scoped `ctx.fs` handle.
5. The tool returns a structured result and a project state patch. The B4 checkpoint persists that state; the UI map and panels update from it.
6. For simulations, B4 gates `runScenario` for approval, then the Node runner launches the configured AFSIM binaries and records logs and a manifest.

## Language and runtime boundary

The new runtime requires Node.js 24 and npm 11. Python is not a prerequisite. `python_service/` and vendored Python scripts are retained for reference while their domain behavior is ported to TypeScript; they are not imported by the application. A feature is not considered migrated until its TypeScript path and acceptance evidence exist.

The B4 playground previously exposed a Windows workspace-root normalization problem. This project uses B4's scoped workspace filesystem and still needs a complete Windows end-to-end run before claiming that issue is resolved.
