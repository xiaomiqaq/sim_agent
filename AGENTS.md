# B4Run Planner — agent instructions

This directory is the independent AFSIM Planner implementation. It must not import or require DSH packages, profiles, sessions, or services.

## Architecture

- `web/`: Next.js + React + CopilotKit, following the B4 NavLog demo's web architecture and visual language.
- `server/`: B4.run TypeScript runtime, typed domain tools, AG-UI, project state, persistence and AFSIM process orchestration.
- `web/`: Next.js/CopilotKit workbench, following the B4 NavLog demo's same-origin proxy and activity patterns.
- `python_service/`: an earlier prototype retained for migration reference only; it is not part of install, startup or runtime.
- Keep domain calculations and AFSIM subprocess handling in typed B4 tools and pure TypeScript modules, not in Agent prompts.
- Keep project data under this app's configured data directory. Never accept arbitrary output paths from model arguments.

## Product invariants

- Preserve the five-step flow: initial situation, mission plan, run scenario, analyze results, revise strategy.
- Persist conversation checkpoints with B4's SQLite stores and project artifacts under the B4 `ctx.fs` workspace with owner/thread isolation.
- Treat typed B4 tool output and workspace state as authoritative; never infer success from model prose.
- Keep AFSIM invocation and parsing deterministic and auditable (command, version, input hash, exit code, duration, logs).
- Provide cancellation, progress, visible errors and source paths for operations.
- Do not commit credentials, real force data, generated scenarios, run outputs, or user databases.

## Working rules

- Read `docs/architecture.md`, `docs/feature-parity.md` and `docs/migration-plan.md` before changing boundaries or schemas.
- Do not modify the legacy DSH bundle as part of this refactor. New work stays in this directory.
- Pin B4.run, CopilotKit, Next.js, Python and API dependencies; do not use `latest` in the deliverable.
- Keep TypeScript domain logic framework-independent where practical; B4 tools are adapters, not the domain layer.
- Update the docs and feature-parity checklist whenever behavior or API contracts change.
- Never describe a phase as complete until its acceptance evidence exists.
