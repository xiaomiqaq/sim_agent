import path from "node:path"
import { removeProjectData } from "../../../../lib/project-deletion"
import { summarizeCheckpoint } from "../../../../lib/project-view"

export const runtime = "nodejs"

const backend = (process.env.B4_SERVER_URL ?? "http://127.0.0.1:3003").replace(/\/+$/, "")

export async function GET(request: Request, { params }: { params: Promise<{ threadId: string }> }) {
  const { threadId } = await params
  if (!/^[\w-]{1,100}$/.test(threadId)) return Response.json(null, { status: 400 })

  try {
    const headers = new Headers({ accept: "application/json" })
    if (process.env.B4_INTERNAL_TOKEN) headers.set("x-internal-token", process.env.B4_INTERNAL_TOKEN)
    const upstream = await fetch(`${backend}/threads/${encodeURIComponent(threadId)}/state`, {
      headers, cache: "no-store", signal: request.signal,
    })
    if (!upstream.ok) {
      await upstream.body?.cancel()
      return Response.json(null, { status: upstream.status === 404 ? 404 : 502 })
    }
    const snapshot = summarizeCheckpoint(await upstream.json(), threadId)
    const summary = new URL(request.url).searchParams.has("summary")
    return Response.json(summary ? { title: snapshot.title } : snapshot, {
      headers: { "Cache-Control": "no-store" },
    })
  } catch {
    return Response.json(null, { status: 502 })
  }
}

export async function DELETE(request: Request, { params }: { params: Promise<{ threadId: string }> }) {
  const origin = request.headers.get("origin")
  try {
    const parsed = new URL(origin || "")
    if (!origin || !["http:", "https:"].includes(parsed.protocol) || parsed.host !== request.headers.get("host")) throw new Error("origin mismatch")
  } catch { return Response.json({ error: "请求来源无效" }, { status: 403 }) }
  const { threadId } = await params
  if (!/^[\w-]{1,100}$/.test(threadId)) return Response.json({ error: "无效的工程标识" }, { status: 400 })
  try {
    await removeProjectData(threadId, path.resolve(process.cwd(), "../server"), backend)
    return Response.json({ ok: true }, { headers: { "Cache-Control": "no-store" } })
  } catch (error) {
    const message = error instanceof Error ? error.message : "删除失败，请重试"
    return Response.json({ error: message }, { status: 409, headers: { "Cache-Control": "no-store" } })
  }
}
