"use client"

import { useState } from "react"
import { McpSettings } from "./McpSettings"
import { DEFAULT_MAP_SETTINGS, type MapViewSettings } from "./ui-settings"

type SettingsDialogProps = {
  settings: MapViewSettings
  onChange: (settings: MapViewSettings) => void
  onClose: () => void
}

export function SettingsDialog({ settings, onChange, onClose }: SettingsDialogProps) {
  const [tab, setTab] = useState<"map" | "mcp" | "agent">("map")

  return (
    <div className="settings-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="settings-dialog" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <header className="settings-header">
          <div><span className="eyebrow">WORKBENCH PREFERENCES</span><h2 id="settings-title">配置</h2></div>
          <button className="icon-button" aria-label="关闭配置" onClick={onClose}>×</button>
        </header>
        <nav className="settings-tabs" aria-label="配置分类">
          <button className={tab === "map" ? "settings-tab active" : "settings-tab"} onClick={() => setTab("map")}>地图</button>
          <button className={tab === "mcp" ? "settings-tab active" : "settings-tab"} onClick={() => setTab("mcp")}>MCP</button>
          <button className={tab === "agent" ? "settings-tab active" : "settings-tab"} onClick={() => setTab("agent")}>Agent 与连接</button>
        </nav>
        {tab === "mcp" ? <McpSettings /> : tab === "map" ? (
          <div className="settings-content">
            <div className="settings-section-title"><b>默认视图</b><span>新建或没有场景数据时使用</span></div>
            <div className="settings-fields">
              <label>中心纬度<input type="number" min={-90} max={90} step={0.1} value={settings.centerLat} onChange={(event) => onChange({ ...settings, centerLat: clamp(Number(event.target.value), -90, 90) })} /></label>
              <label>中心经度<input type="number" min={-180} max={180} step={0.1} value={settings.centerLon} onChange={(event) => onChange({ ...settings, centerLon: clamp(Number(event.target.value), -180, 180) })} /></label>
            </div>
            <label className="settings-range">默认缩放 <span>{settings.zoom.toFixed(1)}</span><input type="range" min={1} max={9} step={0.1} value={settings.zoom} onChange={(event) => onChange({ ...settings, zoom: Number(event.target.value) })} /></label>
            <label className="settings-toggle"><span><b>显示平台名称</b><small>在地图平台标记旁显示名称</small></span><input type="checkbox" checked={settings.showLabels} onChange={(event) => onChange({ ...settings, showLabels: event.target.checked })} /></label>
            <button className="settings-reset" onClick={() => onChange(DEFAULT_MAP_SETTINGS)}>恢复地图默认值</button>
          </div>
        ) : (
          <div className="settings-content">
            <div className="settings-section-title"><b>服务连接</b><span>聊天请求经由本地 Web API 转发</span></div>
            <div className="settings-info-row"><span>Agent 后端</span><b><i className="status-dot" /> B4.run · 本机服务</b></div>
            <div className="settings-info-row"><span>聊天接口</span><code>/api/copilotkit</code></div>
            <div className="settings-note"><b>模型与密钥在服务端管理</b><p>为了避免在浏览器暴露 API Key，请在 WSL 的 <code>~/b4run-planner/server/.env</code> 中配置 <code>OPENAI_API_KEY</code> 和可选的 <code>B4_MODEL</code>，然后重启 B4 服务。</p></div>
          </div>
        )}
        <footer className="settings-footer">
          <span>{tab === "map" ? "地图设置保存在此浏览器" : tab === "mcp" ? "保存后对本机所有工程生效" : "后端设置在服务重启后生效"}</span>
          <button className="settings-done" onClick={onClose}>{tab === "mcp" ? "关闭" : "完成"}</button>
        </footer>
      </section>
    </div>
  )
}

function clamp(value: number, min: number, max: number) {
  if (!Number.isFinite(value)) return min
  return Math.min(max, Math.max(min, value))
}
