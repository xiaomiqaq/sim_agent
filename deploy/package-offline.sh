#!/usr/bin/env bash
set -euo pipefail

# Build a self-contained Linux x64 package from this repository.
# Run this script from WSL, or from any bash environment that can see the repo.

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
default_map="$repo/var/offline-map-extract/web/public/world-z6.pmtiles"
default_output="$repo/release-current"
force=0
map=""
output=""

for arg in "$@"; do
  case "$arg" in
    --force) force=1 ;;
    *)
      if [[ -z "$map" ]]; then map=$arg
      elif [[ -z "$output" ]]; then output=$arg
      else
        echo "用法: bash deploy/package-offline.sh [地图文件] [输出目录] [--force]" >&2
        exit 2
      fi
      ;;
  esac
done

map=${map:-$default_map}
output=${output:-$default_output}
map=$(realpath -m -- "$map")
output=$(realpath -m -- "$output")
archive="$output/b4run-offline-linux-x64.tar.gz"
checksum="$archive.sha256"

if [[ ! -f "$map" ]]; then
  echo "找不到离线地图文件: $map" >&2
  echo "请传入 world-z6.pmtiles 路径，例如:" >&2
  echo "  bash deploy/package-offline.sh /mnt/c/path/world-z6.pmtiles" >&2
  exit 1
fi

mkdir -p -- "$output"
if [[ "$force" -eq 1 ]]; then
  rm -f -- "$archive" "$checksum"
elif [[ -e "$archive" || -e "$checksum" ]]; then
  echo "输出目录已有旧包: $output" >&2
  echo "确认覆盖时添加 --force；旧文件只会删除这两个明确的包文件。" >&2
  exit 1
fi

exec bash "$repo/deploy/build-offline.sh" "$map" "$output"
