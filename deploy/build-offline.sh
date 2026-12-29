#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 || "$(uname -m)" != x86_64 ]]; then
  echo "Usage on Linux x64: bash deploy/build-offline.sh /path/to/world-z6.pmtiles /path/to/output-dir" >&2
  exit 2
fi

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
map=$(realpath -- "$1")
mkdir -p -- "$2"
release=$(realpath -- "$2")
test -f "$map"
name=b4run-offline-linux-x64.tar.gz
test ! -e "$release/$name" || { echo "Archive already exists: $release/$name" >&2; exit 1; }
stage=$(mktemp -d /tmp/b4run-offline.XXXXXXXX)
trap 'case "$stage" in /tmp/b4run-offline.*) rm -rf -- "$stage";; esac' EXIT

app="$stage/b4run"
mkdir -p "$app/server/workspace" "$app/web" "$app/runtime" "$app/deploy"
cp "$repo"/{package.json,package-lock.json,README.md,AGENTS.md} "$app/"
cp -R "$repo"/{docs,test} "$app/"
cp "$repo/deploy"/{部署说明.md,package-offline.sh,deploy-wsl.sh,start-offline.sh,stop-offline.sh,healthcheck.sh} "$app/deploy/"
cp "$repo/server"/{.env.example,b4.config.ts,package.json,tsconfig.json} "$app/server/"
cp -R "$repo/server"/{scripts,src} "$app/server/"
cp -R "$repo/server/workspace/templates" "$app/server/workspace/"
cp "$repo/web"/{.env.example,package.json,tsconfig.json,next-env.d.ts,next.config.ts} "$app/web/"
cp -R "$repo/web"/{app,lib,public} "$app/web/"
cp -- "$map" "$app/web/public/world-z6.pmtiles"

# Build and ship a Linux Node distribution with the prepared Linux dependencies.
node_archive=node-v24.14.0-linux-x64.tar.xz
curl --silent --show-error --fail --location --retry 2 --connect-timeout 15 --max-time 300 \
  "https://nodejs.org/download/release/v24.14.0/$node_archive" -o "$stage/$node_archive"
(cd "$stage" && printf '%s  %s\n' 41cd79bb7877c81605a9e68ec4c91547774f46a40c67a17e34d7179ef11729df "$node_archive" | sha256sum -c -)
tar -xJf "$stage/$node_archive" -C "$app/runtime" --strip-components=1

export PATH="$app/runtime/bin:$PATH"
export NEXT_TELEMETRY_DISABLED=1 B4_TELEMETRY_DISABLED=1 COPILOTKIT_TELEMETRY_DISABLED=1
touch "$stage/npm-user.conf" "$stage/npm-global.conf"
export npm_config_userconfig="$stage/npm-user.conf" npm_config_globalconfig="$stage/npm-global.conf"
unset B4_SERVER_URL B4_INTERNAL_TOKEN OPENAI_API_KEY OPENAI_BASE_URL B4_MODEL NODE_OPTIONS
cd "$app"
node --version
npm --version
# Keep the B4 backend's LangChain dependency tree isolated from the web
# workspace. CopilotKit currently resolves a newer LangChain line; B4.run
# 0.15.8 is tested with the exact versions pinned in the root package.json.
npm ci --include=optional --install-strategy=nested --no-audit --no-fund --fetch-retries=1
npm run check
node --import tsx --test test/*.test.mjs
npm run build --workspace server
if ! npm run build --workspace web -- --webpack 2>&1 | tee "$stage/web-build.log"; then
  grep -Fq "Error [SecurityFatalError]" "$stage/web-build.log" || exit 1
  npm run build --workspace web -- --webpack
fi

tar --exclude=web/.next/cache --exclude=./web/.next/cache \
  --exclude=./runtime/include --exclude='*.tsbuildinfo' --exclude='*.sqlite*' \
  --exclude='*.log' --exclude='.env' -czf "$stage/$name" -C "$app" .
mv -- "$stage/$name" "$release/$name"
(cd "$release" && sha256sum "$name" > "$name.sha256")
