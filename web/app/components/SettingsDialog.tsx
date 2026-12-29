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
  const [mapUrl, setMapUrl] = useState(settings.basemapUrl)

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
          <button className={tab === "agent" ? "settings-tab active" : "settings-tab"} onClick={() => setTab("agent")}>后端配置</button>
        </nav>
        {tab === "mcp" ? <McpSettings /> : tab === "map" ? (
          <div className="settings-content">
            <div className="settings-section-title"><b>底图来源</b><span>自动模式优先使用本机 DSH 地图服务</span></div>
            <div className="settings-fields basemap-fields">
              <label>底图模式<select value={settings.basemap} onChange={(event) => onChange({ ...settings, basemap: event.target.value as MapViewSettings["basemap"] })}>
                <option value="auto">自动 · 本机地图服务</option>
                <option value="offline">离线示意图</option>
                <option value="custom">自定义地址</option>
              </select></label>
              {settings.basemap === "custom" && <label>底图地址<input type="url" value={mapUrl} placeholder="PMTiles / Style JSON / XYZ" onChange={(event) => setMapUrl(event.target.value)} /></label>}
            </div>
            {settings.basemap === "custom" && <button className="settings-reset" disabled={!/^(?:pmtiles:\/\/)?https?:\/\//i.test(mapUrl.trim())} onClick={() => onChange({ ...settings, basemapUrl: mapUrl.trim() })}>应用底图地址</button>}
            <div className="settings-section-title"><b>默认视图</b><span>新建或没有场景数据时使用</span></div>
            <div className="settings-fields">
              <label>中心纬度<input type="number" min={-90} max={90} step={0.1} value={settings.centerLat} onChange={(event) => onChange({ ...settings, centerLat: clamp(Number(event.target.value), -90, 90) })} /></label>
              <label>中心经度<input type="number" min={-180} max={180} step={0.1} value={settings.centerLon} onChange={(event) => onChange({ ...settings, centerLon: clamp(Number(event.target.value), -180, 180) })} /></label>
            </div>
            <label className="settings-range">默认缩放 <span>{settings.zoom.toFixed(1)}</span><input type="range" min={1} max={9} step={0.1} value={settings.zoom} onChange={(event) => onChange({ ...settings, zoom: Number(event.target.value) })} /></label>
            <label className="settings-toggle"><span><b>显示平台名称</b><small>在地图平台标记旁显示名称</small></span><input type="checkbox" checked={settings.showLabels} onChange={(event) => onChange({ ...settings, showLabels: event.target.checked })} /></label>
            <button className="settings-reset" onClick={() => { setMapUrl(DEFAULT_MAP_SETTINGS.basemapUrl); onChange(DEFAULT_MAP_SETTINGS) }}>恢复地图默认值</button>
          </div>
        ) : (
          <div className="settings-content">
            <div className="settings-section-title"><b>服务连接</b><span>聊天请求经由本地 Web API 转发</span></div>
            <div className="settings-info-row"><span>Agent 后端</span><b><i className="status-dot" /> B4.run · 本机服务</b></div>
            <div className="settings-info-row"><span>聊天接口</span><code>/api/copilotkit</code></div>
            <div className="settings-note">
              <b>配置文件</b>
              <p>修改运行 B4 的 <code>server/.env</code>。当前项目使用 Windows 原生服务。首次配置可复制同目录的 <code>.env.example</code>，保存后重启后端。</p>
            </div>
            <div className="settings-note">
              <b>规划与场景输出</b>
              <p><code>AFSIM_PLAN_OUTPUT_DIR</code> 和 <code>AFSIM_SCENARIO_OUTPUT_DIR</code> 分别指定规划和场景的导出目录。请填写 Windows 绝对路径，例如 <code>C:\\afsim-data\\plans</code>。</p>
            </div>
            <div className="settings-note">
              <b>AFSIM 可执行文件</b>
              <p><code>AFSIM_MISSION_EXE</code> 填写主程序的完整路径，<code>AFSIM_SCENARIO_CHECK_EXE</code> 可选填检查程序路径。</p>
            </div>
            <div className="settings-note">
              <b>自定义模型</b>
              <p><code>B4_MODEL</code> 填写模型 ID，<code>OPENAI_BASE_URL</code> 填写兼容接口地址；本地且不鉴权的接口可以留空 <code>OPENAI_API_KEY</code>。</p>
            </div>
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
