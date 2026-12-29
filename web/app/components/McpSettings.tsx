"use client"

import { useEffect, useState } from "react"
import styles from "./mcp-settings.module.css"

type Mode = "demo" | "http" | "off"
type DiscoveredTool = { name: string; description?: string; required?: string[] }
type Saved = { mode: Mode; url: string; tool: string; hasToken: boolean; source: "web" | "env" }
type Draft = Pick<Saved, "mode" | "url" | "tool"> & { token: string; clearToken: boolean }
type Action = "GET" | "POST" | "PUT" | "DELETE"
type Notice = { kind: "success" | "error"; text: string }
const options = [
  ["demo", "本地参考", "stdio"],
  ["http", "外部服务", "Streamable HTTP"],
  ["off", "停用", "不连接"],
] as const

async function request(method: Action, draft?: Draft, signal?: AbortSignal) {
  const response = await fetch("/api/settings/mcp", {
    method, cache: "no-store", signal,
    headers: { "Content-Type": "application/json" },
    body: draft ? JSON.stringify(draft.mode === "http" ? draft : {mode: draft.mode}) : undefined,
  })
  const data = await response.json()
  if (!response.ok) throw new Error(data.error || "无法完成操作，请重试")
  return data
}

export function McpSettings() {
  const [saved, setSaved] = useState<Saved>()
  const [draft, setDraft] = useState<Draft>()
  const [busy, setBusy] = useState<Action | null>("GET")
  const [notice, setNotice] = useState<Notice>()
  const [discovered, setDiscovered] = useState<DiscoveredTool[]>([])
  const [reset, setReset] = useState(false)

  function accept(data: Saved) {
    setSaved(data)
    setDraft({ mode: data.mode, url: data.url, tool: data.tool, token: "", clearToken: false })
  }

  function change(patch: Partial<Draft>) {
    setDraft(previous => previous && { ...previous, ...patch })
    setNotice(undefined)
    setReset(false)
  }

  async function perform(action: Action, signal?: AbortSignal) {
    setBusy(action)
    setNotice(undefined)
    setReset(false)
    try {
      const result = await request(action, action === "POST" || action === "PUT" ? draft : undefined, signal)
      if (action === "POST") {
        const list = Array.isArray(result.tools) ? result.tools as DiscoveredTool[] : []
        setDiscovered(list)
        setNotice({
          kind: "success",
          text: list.length > 1
            ? `连接成功，发现 ${list.length} 个只读规划工具（默认 ${result.tool}），未执行规划。`
            : `连接成功，已找到工具 ${result.tool}，未执行规划。`,
        })
      } else {
        accept(result)
        if (action !== "GET") setNotice({kind:"success", text:action === "DELETE"
          ? "已恢复服务端环境配置。" : "配置已保存，下次 MCP 请求生效。"})
      }
    } catch (error) {
      if (!signal?.aborted) setNotice({kind:"error", text:error instanceof Error ? error.message : "请求失败"})
    } finally {
      if (!signal?.aborted) setBusy(null)
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    void perform("GET", controller.signal)
    return () => controller.abort()
  }, [])

  const external = draft?.mode === "http"
  const changedUrl = draft?.url.trim() !== saved?.url
  const keepToken = saved?.hasToken && !changedUrl
  const invalid = external && !draft?.url.trim()
  const dirty = saved && draft && (draft.mode !== saved.mode || (external &&
    (changedUrl || draft.tool.trim() !== saved.tool || Boolean(draft.token) || draft.clearToken)))

  return <div className={styles.panel} aria-busy={Boolean(busy)}>
    <div className={styles.heading}>
      <strong>MCP 规划服务</strong>
      {saved && <span>{dirty ? "未保存" : saved.source === "web" ? "工作台配置" : "环境配置"}</span>}
    </div>
    {draft && <fieldset className={styles.fields} disabled={Boolean(busy)}>
      <legend>连接方式</legend>
      <div className={styles.modes}>
        {options.map(([mode, title, subtitle]) => <button key={mode} type="button"
          aria-pressed={draft.mode === mode} onClick={() => { setDiscovered([]); change({mode}) }}>
          <b>{title}</b><small>{subtitle}</small>
        </button>)}
      </div>
      {external ? <>
        <label>服务地址
          <input type="url" value={draft.url} placeholder="https://planner.example.com/mcp" autoComplete="off"
            onChange={event => { setDiscovered([]); change({url:event.target.value, token:"", clearToken:false}) }} />
          <small>远程服务使用 HTTPS，本机可使用 HTTP（Streamable HTTP 协议）。请勿在地址中填写密钥。</small>
        </label>
        <label>规划工具名（可选）
          <input value={draft.tool} placeholder="留空表示自动发现服务端全部只读工具" spellCheck={false} maxLength={128}
            onChange={event => change({tool:event.target.value})} />
          <small>可先点击“测试连接”发现服务端工具列表，或指定单个固定工具名。</small>
        </label>
        <label>访问令牌（可选）
          <input value={draft.token} type="password" autoComplete="new-password" maxLength={4096}
            placeholder={keepToken ? "已配置，留空保留" : "Bearer 令牌，无需填写 Bearer 前缀"}
            disabled={draft.clearToken} onChange={event => change({token:event.target.value})} />
          {changedUrl && saved?.hasToken && <small>地址已更改，原令牌不会发送到新地址。</small>}
        </label>
        {keepToken && <label className={styles.clear}><input type="checkbox" checked={draft.clearToken}
          onChange={event => change({clearToken:event.target.checked, token:""})} />保存时清除令牌</label>}
      </> : <p className={styles.hint}>{draft.mode === "demo"
        ? "使用内置参考规划器 plan_project（本地 stdio MCP），便于无外部服务时联调完整闭环。"
        : "暂停外部规划 MCP。保留已保存的连接信息，其他对话功能不受影响。"}</p>}
    </fieldset>}
    {discovered.length > 0 && <div className={styles.hint} aria-label="发现的 MCP 工具">
      <b>已发现只读工具（{discovered.length}）：</b>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", marginTop: "6px" }}>
        {external && <button type="button" className="small-button" onClick={() => change({ tool: "" })}>
          自动发现全部
        </button>}
        {discovered.map((item) => <button key={item.name} type="button" className="small-button"
          title={item.description || item.name}
          onClick={() => external && change({ tool: item.name })}>
          {item.name}{item.required?.length ? ` (${item.required.join(", ")})` : ""}
        </button>)}
      </div>
    </div>}
    {notice && <p role={notice.kind === "error" ? "alert" : "status"} className={styles[notice.kind]}>{notice.text}</p>}
    {reset && <p role="status" className={styles.hint}>恢复后会删除工作台保存的连接和令牌，重新使用服务端环境配置。</p>}
    <div className={styles.actions}>
      {busy === "GET" ? <span>正在读取设置…</span> : !draft ?
        <button onClick={() => perform("GET")}>重新加载</button> : null}
      {(saved?.source === "web" || !saved && !busy) && <button type="button" className={styles.reset}
        disabled={Boolean(busy)} onClick={() => reset ? perform("DELETE") : setReset(true)}>
        {reset ? "确认恢复" : busy === "DELETE" ? "恢复中…" : "恢复环境配置"}
      </button>}
      {reset ? <button onClick={() => setReset(false)}>取消</button> : draft && <>
        {draft.mode !== "off" && <button type="button" disabled={Boolean(busy || invalid)}
          onClick={() => perform("POST")}>{busy === "POST" ? "测试中…" : "测试连接"}</button>}
        <button type="button" className={styles.save} disabled={Boolean(busy || invalid || !dirty)}
          onClick={() => perform("PUT")}>{busy === "PUT" ? "保存中…" : "保存配置"}</button>
      </>}
    </div>
  </div>
}
