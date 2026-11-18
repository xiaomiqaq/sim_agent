# AFSIM Planner — B4.run edition

Independent rebuild of AFSIM Planner. The legacy DSH bundle remains untouched. The new app follows the B4 NavLog demo's architecture: B4.run owns the TypeScript Agent, typed tools, thread checkpoints, approvals and AG-UI; Next.js/CopilotKit renders the workbench. Python is not required.

The original Python/FastAPI prototype is retained under `python_service/` for migration reference only. It is not installed, started or called by this app. See [architecture](docs/architecture.md), [feature parity](docs/feature-parity.md) and the [migration plan](docs/migration-plan.md).

## Preserved workflow

1. Describe forces/areas in chat, generate an AFSIM scenario and preview it on the map.
2. Create and version a mission plan.
3. Run AFSIM after approval, retain logs/manifests and show status.
4. Parse results and compare mission objectives with simulation evidence.
5. Revise strategy while retaining earlier iterations.

Blue-force knowledge, model/MCP configuration, project isolation and map settings remain parity goals. The inventory records what has and has not been ported.

## Current status

The B4 server and web preview run locally on Node.js 24/npm 11. Scenario generation and plan persistence now have TypeScript/B4 workspace paths. The TypeScript runner, WSF generation, event analysis and complete feature parity still need end-to-end acceptance. The first Python implementation remains a reference and must not be described as the new runtime.

## Run locally (PowerShell)

From this directory:

```powershell
npm install
Copy-Item server\.env.example server\.env
notepad server\.env
```

Set `OPENAI_API_KEY` for live Agent turns. Set `AFSIM_MISSION_EXE` and optionally `AFSIM_SCENARIO_CHECK_EXE` to run a local AFSIM installation. Do not commit `server/.env` or real scenario data.

In separate terminals, start B4 first and then the web app:

```powershell
npm run dev:server
```

```powershell
npm run dev:web
```

Open <http://127.0.0.1:3011>. The local B4 server uses <http://127.0.0.1:3003>. The server command builds once and starts the runtime without the file watcher, which currently loops on a generated SQLite sidecar on this Windows setup. After changing server source, stop it and rerun `npm run dev:server`. If the ports are occupied, update the scripts and `B4_SERVER_URL` together.

The current AFSIM template is copied to `server/workspace/templates/测试223`; project artifacts and thread snapshots are written under the B4 workspace. See the feature-parity checklist for unfinished settings, MCP and acceptance work.

## Engineering documentation

See [ai_docs](ai_docs/README.md) for the Chinese engineering guide, storage snapshot and verification checklist.
