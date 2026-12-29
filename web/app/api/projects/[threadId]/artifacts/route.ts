export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const backend = (process.env.B4_SERVER_URL ?? "http://127.0.0.1:3003").replace(/\/+$/, "")

export async function GET(request: Request, { params }: { params: Promise<{ threadId: string }> }) {
  const { threadId } = await params
  if (!/^[\w-]{1,100}$/.test(threadId)) return Response.json({ error: "无效工程 ID" }, { status: 400 })
  const url = new URL(request.url)
  const kind = url.searchParams.get("kind")
  let target: string
  if (kind === "scenario") {
    const id = url.searchParams.get("id") || ""
    if (!/^[\w-]{1,100}$/.test(id)) return Response.json({ error: "无效场景版本 ID" }, { status: 400 })
    target = `${backend}/threads/${encodeURIComponent(threadId)}/scenarios/${encodeURIComponent(id)}/files`
  } else if (kind === "logs") {
    const runId = url.searchParams.get("runId") || ""
    const stream = url.searchParams.get("stream") || "stdout"
    if (!/^[\w-]{1,100}$/.test(runId) || !["stdout", "stderr", "events"].includes(stream)) {
      return Response.json({ error: "无效日志参数" }, { status: 400 })
    }
    const offset = Number(url.searchParams.get("offset") || "0") || 0
    const limit = Number(url.searchParams.get("limit") || "120") || 120
    target = `${backend}/threads/${encodeURIComponent(threadId)}/runs/${encodeURIComponent(runId)}/logs?stream=${stream}&offset=${offset}&limit=${limit}`
  } else {
    return Response.json({ error: "不支持的查询类型" }, { status: 400 })
  }
  try {
    const headers = new Headers({ accept: "application/json" })
    if (process.env.B4_INTERNAL_TOKEN) headers.set("x-internal-token", process.env.B4_INTERNAL_TOKEN)
    const upstream = await fetch(target, { headers, cache: "no-store", signal: request.signal })
    const data = await upstream.json().catch(() => ({ error: "无法读取后端内容" }))
    return Response.json(data, { status: upstream.status, headers: { "Cache-Control": "no-store" } })
  } catch {
    return Response.json({ error: "连接后端失败" }, { status: 502 })
  }
}
