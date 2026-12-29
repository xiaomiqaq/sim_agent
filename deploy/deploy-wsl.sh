#!/usr/bin/env bash
set -euo pipefail

# Install an offline package into a WSL home directory. Existing .env and
# server/workspace data are preserved when --force replaces an installation.

if [[ $# -lt 1 || $# -gt 3 ]]; then
  echo "用法: bash deploy/deploy-wsl.sh <离线包.tar.gz> [目标目录] [--force]" >&2
  echo "示例: bash deploy/deploy-wsl.sh /mnt/c/offline/b4run-offline-linux-x64.tar.gz ~/b4run --force" >&2
  exit 2
fi

archive=$(realpath -- "$1")
target=${2:-"$HOME/b4run"}
force=0
[[ "${3:-}" == "--force" ]] && force=1
target=$(realpath -m -- "$target")

if [[ "$(uname -m)" != x86_64 ]]; then
  echo "目标 WSL 必须是 x86_64，当前是 $(uname -m)。" >&2
  exit 1
fi
if [[ ! -f "$archive" ]]; then
  echo "找不到离线包: $archive" >&2
  exit 1
fi
if [[ "$target" == "/" || "$target" == "/home" || "$target" == "/mnt" || "$target" == "/usr" ]]; then
  echo "拒绝使用过于宽泛的部署目录: $target" >&2
  exit 1
fi

archive_dir=$(dirname -- "$archive")
checksum="$archive.sha256"
if [[ -f "$checksum" ]]; then
  (cd "$archive_dir" && sha256sum -c "$(basename -- "$checksum")")
else
  echo "警告：未找到校验文件 $checksum，将继续解压。" >&2
fi

stage=$(mktemp -d /tmp/b4run-deploy.XXXXXXXX)
backup=""
cleanup() {
  case "$stage" in
    /tmp/b4run-deploy.*) rm -rf -- "$stage" ;;
  esac
}
trap cleanup EXIT

mkdir -p "$stage/app"
tar --no-same-owner -xzf "$archive" -C "$stage/app"

if [[ -e "$target" ]]; then
  if [[ "$force" -ne 1 ]]; then
    echo "目标目录已存在: $target" >&2
    echo "为避免覆盖工程数据，请先备份或添加 --force。" >&2
    exit 1
  fi

  stamp=$(date +%Y%m%d-%H%M%S)
  backup="${target}.backup-${stamp}"
  if [[ -e "$backup" ]]; then
    echo "备份目录已存在，请稍后重试: $backup" >&2
    exit 1
  fi
  if [[ -f "$target/server/.env" ]]; then
    install -D -m 600 "$target/server/.env" "$stage/app/server/.env"
  fi
  if [[ -d "$target/server/workspace" ]]; then
    mkdir -p "$stage/app/server/workspace"
    cp -a "$target/server/workspace/." "$stage/app/server/workspace/"
  fi
  mv -- "$target" "$backup"
fi

mkdir -p -- "$(dirname -- "$target")"
mv -- "$stage/app" "$target"
echo "部署完成: $target"
if [[ -n "$backup" ]]; then
  echo "旧目录备份: $backup"
fi
echo "下一步："
echo "  cd $target"
echo "  nano server/.env"
echo "  bash deploy/start-offline.sh"
