#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
node="$root/runtime/bin/node"
run_dir="$root/.run"
test -x "$node"
test -f "$root/server/.b4/build/modules.mjs"
test -f "$root/web/.next/BUILD_ID"
mkdir -p -- "$run_dir"
export PATH="$root/runtime/bin:$PATH"
export NEXT_TELEMETRY_DISABLED=1 B4_TELEMETRY_DISABLED=1 COPILOTKIT_TELEMETRY_DISABLED=1

if [[ ! -f "$root/server/.env" ]]; then
  (
    umask 077
    set -o noclobber
    cat > "$root/server/.env" <<'ENV'
B4_MODEL=
OPENAI_BASE_URL=http://127.0.0.1:8000/v1
OPENAI_API_KEY=
AFSIM_PLAN_OUTPUT_DIR=
AFSIM_SCENARIO_OUTPUT_DIR=
AFSIM_MISSION_EXE=
AFSIM_SCENARIO_CHECK_EXE=
AFSIM_WINDOWS_RUN_DIR=
ENV
  )
fi

backend=
frontend=
cleanup() {
  trap - EXIT INT TERM
  if [[ -n "$frontend" ]]; then kill "$frontend" 2>/dev/null || true; fi
  if [[ -n "$backend" ]]; then kill "$backend" 2>/dev/null || true; fi
  wait 2>/dev/null || true
  rm -f -- "$run_dir/backend.pid" "$run_dir/frontend.pid"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
(
  cd "$root/server"
  exec "$node" --env-file=.env scripts/start.mjs
) &
backend=$!
printf '%s\n' "$backend" > "$run_dir/backend.pid"
(
  cd "$root/web"
  exec "$node" "$root/node_modules/next/dist/bin/next" start --hostname 127.0.0.1 -p 3011
) &
frontend=$!
printf '%s\n' "$frontend" > "$run_dir/frontend.pid"

echo "Workbench: http://127.0.0.1:3011/"
wait -n "$backend" "$frontend"
