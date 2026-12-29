# Architecture

[文档索引](README.md) · [需求文档](requirements.md) · [功能文档](features.md) · [运行时入口](runtime.md)

## Decision

Use the B4 NavLog demo's architecture and interaction model:

```text
Next.js / React / CopilotKit
       │ same-origin Next route; AG-UI SSE
       ▼
B4.run Node runtime (TypeScript)
  ├─ AG-UI route ↔ private stdio ↔ Python Deep Agents
  ├─ Typed tools, approval gates
  ├─ SQLite thread/checkpoint persistence
  ├─ project snapshots in B4 ctx.fs workspace
  ├─ TypeScript scenario, plan, run and analysis modules
  └─ Node child processes for configured AFSIM executables
```

## Responsibilities

### Web client

- Owns the workbench presentation: browser-local project list, chat, five-step flow, MapLibre scene, plans, run status, per-round analysis cards and settings.
- Uses CopilotKit for chat state and `@b4run/ag-ui` activity rendering, following the B4 NavLog client.
- Uses a same-origin Next.js proxy to FastAPI. The browser does not need the Agent server's address or model-provider secrets.
- Reads the current project from the project snapshot exposed by the thread state endpoint.
- Uses the native CopilotKit v2 provider with explicit error reporting. The checkpoint-history fetch marks restored `RUN_ERROR` events as historical; activity rendering retains their failure status, while only new errors trigger the current-error banner and console error. Live run streams are not filtered or rewritten.

### Python Deep Agents (R19)

- `deep_agent/agent.py` constructs a graph with `create_deep_agent`, an OpenAI-compatible model, task planning and typed domain tools. The model has no shell or unrestricted filesystem access.
- `conversation.py` uses a single active run per owner and thread. Simulation calls pause at a persisted LangGraph interrupt. The client must answer each outstanding ID once. The backend checks the action and arguments against the checkpoint before resuming.
- `tools.py` binds Pydantic schemas to domain functions. The request principal and thread identify the workspace. Only administrator settings select executable and export paths.
- R04 follows an enforced sequence. Main `createMetadata` saves the authoritative
  scene model and `sceneRef`. The existing workbench polls project state and
  displays the map. `planner-agent` reads that version, discovers the configured
  MCP tool's JSON Schema, validates arguments locally, calls it and saves a plan
  pinned to `sceneRef`. `afsim-agent` can publish only after this pin matches
  the current scene. Its private draft holds the WSF source tree. Publishing
  records a source digest, the source metadata reference, plan path and version.
  The existing runner verifies digest and stages those exact saved bytes.
- The structured preview accepts ordered, numeric platform `route` waypoints and an
  optional exact `targetArea` name. A moving platform without a route must name
  its target area; the generator never falls back to the first area. Platform
  classification uses an explicit archetype or platform name/type only, never
  weapon text.
- `previewScenario` validates a structured XML preview in memory. It creates
  no scenario directory, exports no files and leaves the project snapshot intact.

### Workspace and persistence

- `.deep-agent/graph.sqlite` stores LangGraph checkpoints, and `.deep-agent/events.sqlite` stores the transcript, pending approvals and replay events.
- On first access, `history.py` checks ownership and imports the latest compatible B4 0.15.8 checkpoint if available. New conversation data stays in the Python stores. See [migration limits](../deep_agent/README.md).
- `storage.py` manages snapshots, scenario and plan versions, run manifests, logs and owner-scoped knowledge under `workspace`.
- Each new run adds a round record with its plan snapshot, strategy, run status, result summary, failure reason and objective assessments. Older rounds created before plan snapshots were added may not have recoverable plan details.
- After a plan or scenario is saved, the backend can export a copy to a configured absolute directory. The export retains owner/thread/version partitioning and leaves the workspace as the source of truth.
- Preserve prior scenario, plan and run versions. The snapshot is a view/index; versioned artifacts remain the audit record.

## 工程移除与数据删除

工程列表保存在浏览器 localStorage。默认移除只改浏览器索引。用户选择永久清理时，Next 先校验本机服务目录和配置，再写入 `.b4/project-deletions/` 标记并请求 Python 删除该会话的检查点、历史以及属于同一用户的旧版记录。Next 随后清理工作区、已配置导出目录和运行中转目录中的对应工程。共享知识库、独立备份和用户自行复制的文件保留。

标记用于阻止重建和支持清理重试。运行中的工程拒绝清理。该功能仅适用于本机单用户且保留原 `server` 目录布局的部署。现有 Web 代理尚未完整透传 visitor。

## Request flow

1. CopilotKit sends a run to the Next `/api/copilotkit` route.
2. The existing HTTP client forwards it to `/agui/%2Fafsim%23agent` on FastAPI.
3. Deep Agents streams messages and tool calls. The Python adapter emits AG-UI text, activity, approval and result events.
4. Domain tools persist versioned artifacts and update the project snapshot. The workbench refreshes via `/threads/{id}/state`.
5. After approval, the Python runner reloads the requested scenario, launches configured Windows executables, and records the input hash, logs, exit status and manifest.

## Language and runtime boundary

The backend runs on Python 3.13.12 in a single process. Node.js 24 and npm 11 serve the web project and client integration tests. The legacy server source remains for comparison. The Python service can run with its own resources and data root. Real AFSIM and offline deployment acceptance remain open.
