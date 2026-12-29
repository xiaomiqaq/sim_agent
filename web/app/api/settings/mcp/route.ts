export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const loopback = new Set(["localhost", "127.0.0.1", "[::1]"])
const reply = (body: unknown, status: number) =>
  Response.json(body, { status, headers: { "Cache-Control": "no-store" } })

async function handle(request: Request) {
  const host = request.headers.get("host")
  const origin = request.headers.get("origin")
  const source = request.headers.get("sec-fetch-site")
  if (!host || !/^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/i.test(host) ||
    (source && source !== "same-origin") ||
    ((origin || request.method !== "GET") && origin !== new URL(request.url).protocol + "//" + host)) {
    return reply({ error: "仅允许本机工作台访问 MCP 配置" }, 403)
  }
  const hasDraft = request.method === "POST" || request.method === "PUT"
  if (hasDraft && request.headers.get("content-type")?.split(";")[0] !== "application/json") {
    return reply({ error: "请提交 JSON 配置" }, 415)
  }
  try {
    const backend = new URL(process.env.B4_SERVER_URL || "http://127.0.0.1:3003")
    if (!loopback.has(backend.hostname) || !["http:", "https:"].includes(backend.protocol) ||
        backend.username || backend.password || process.env.B4_INTERNAL_TOKEN) {
      return reply({ error: "仅本机单用户部署支持修改 MCP 设置" }, 403)
    }
    const body = hasDraft ? await request.text() : undefined
    if (body && body.length > 16384) return reply({ error: "配置内容过长" }, 413)
    const response = await fetch(new URL("/settings/mcp", backend), {
      method: request.method, body, cache: "no-store", redirect: "error",
      headers: { "Content-Type": "application/json", "X-Afsim-Settings": "workbench" },
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(25000)]),
    })
    const result = await response.json()
    if (!response.ok) {
      return reply({ error: result.error || "后端不支持 MCP 配置，请更新并重启服务" }, response.status)
    }
    if (request.method === "POST") {
      return reply({ ok: result.ok, tool: result.tool, tools: Array.isArray(result.tools) ? result.tools : [] }, 200)
    }
    const { mode, url, tool, hasToken, source } = result
    return reply({ mode, url, tool, hasToken, source }, 200)
  } catch {
    return reply({ error: "连接后端失败，请确认 Python 服务已启动并重试" }, 502)
  }
}

export { handle as GET, handle as POST, handle as PUT, handle as DELETE }
