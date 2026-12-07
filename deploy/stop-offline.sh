#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
run_dir="$root/.run"
stopped=0
for name in backend frontend; do
  pid_file="$run_dir/$name.pid"
  if [[ -f "$pid_file" ]]; then
    pid=$(cat -- "$pid_file")
    if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      echo "已停止 $name (PID $pid)"
      stopped=1
    fi
    rm -f -- "$pid_file"
  fi
done
if [[ "$stopped" -eq 0 ]]; then echo "没有发现由离线启动脚本登记的运行进程。"; fi
