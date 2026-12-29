# B4Run Planner — agent instructions

This directory is the independent AFSIM Planner implementation. It must not import or require DSH packages, profiles, sessions, or services.

## Architecture

- `web/`: Next.js + React + CopilotKit, following the B4 NavLog demo's web architecture and visual language.
- `deep_agent/`: active Python 3.13 FastAPI, Deep Agents and LangGraph runtime. It owns AG-UI, typed tools, project state, persistence and AFSIM process orchestration.
- `server/`: retained B4.run TypeScript compatibility and migration reference. It is not the active agent service.
- `web/`: Next.js/CopilotKit workbench, following the B4 NavLog demo's same-origin proxy and activity patterns. Keep this frontend and its AG-UI contract.
- Keep domain calculations and AFSIM subprocess handling in typed Python tools and modules, not in Agent prompts.
- Keep project data under this app's configured data directory. Never accept arbitrary output paths from model arguments.

## Product invariants

- Preserve the five-step flow: initial situation, mission plan, run scenario, analyze results, revise strategy.
- Persist conversation checkpoints with LangGraph's SQLite store and project artifacts in the configured workspace with owner/thread isolation. Read compatible B4 checkpoints only during migration.
- Treat typed tool output and workspace state as authoritative; never infer success from model prose.
- Keep AFSIM invocation and parsing deterministic and auditable (command, version, input hash, exit code, duration, logs).
- Provide cancellation, progress, visible errors and source paths for operations.
- Do not commit credentials, real force data, generated scenarios, run outputs, or user databases.

## Working rules

- Maintain `docs/requirements.md` for user needs and acceptance criteria and `docs/features.md` for current behavior, limitations and verification evidence. Use matching requirement IDs in both documents. Start at `docs/README.md`.
- Read `docs/architecture.md`, `docs/feature-parity.md` and `docs/migration-plan.md` before changing boundaries or schemas.
- Do not modify the legacy DSH bundle as part of this refactor. New work stays in this directory.
- Pin B4.run, CopilotKit, Next.js, Python and API dependencies; do not use `latest` in the deliverable.
- Keep Python domain logic framework-independent where practical; FastAPI and AG-UI are adapters, not the domain layer. Retained TypeScript code is migration reference unless a change explicitly targets compatibility.
- When behavior or API contracts change, update the corresponding feature entries, review their acceptance criteria and check the legacy mapping in `docs/feature-parity.md`. Keep implementation status in `docs/features.md`.
- Never describe a phase as complete until its acceptance evidence exists.
