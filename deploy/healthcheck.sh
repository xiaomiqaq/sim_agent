#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
node="$root/runtime/bin/node"
test -x "$node"

check_url() {
  local url=$1
  local expected=${2:-}
  "$node" -e '
    const [url, expected] = process.argv.slice(1)
    fetch(url).then(async (res) => {
      const body = await res.text()
      if (!res.ok) throw new Error(`${url}: HTTP ${res.status} ${body.slice(0, 200)}`)
      if (expected && !body.includes(expected)) throw new Error(`${url}: unexpected response ${body.slice(0, 200)}`)
      console.log(`${url}: OK (${res.status})`)
    }).catch((error) => { console.error(error.message); process.exitCode = 1 })
  ' "$url" "$expected"
}

check_url http://127.0.0.1:3003/healthz ready
check_url http://127.0.0.1:3011/ AFSIM
echo "健康检查通过。"
