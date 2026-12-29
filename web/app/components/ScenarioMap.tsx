"use client"

import maplibregl, { type GeoJSONSource, type LayerSpecification, type Map as MapLibreMap, type StyleSpecification } from "maplibre-gl"
import { useEffect, useRef, useState } from "react"
import { LOCAL_MAP_HEALTH, LOCAL_PMTILES, mapStyle } from "./map-basemaps"
import type { MapViewSettings } from "./ui-settings"

type Scene = { platforms?: Array<Record<string, unknown>>; areas?: Array<Record<string, unknown>> }
type Coordinate = [number, number]

const sceneSource = "afp-scene"
const empty = { type: "FeatureCollection" as const, features: [] }
const offlineStyle: StyleSpecification = {
  version: 8,
  sources: { coast: { type: "geojson", data: "/coastline.json" } },
  layers: [
    { id: "background", type: "background", paint: { "background-color": "#102133" } },
    { id: "coast-fill", type: "fill", source: "coast", paint: { "fill-color": "#283e50" } },
    { id: "coast-line", type: "line", source: "coast", paint: { "line-color": "#54748a", "line-width": 1.2 } },
  ],
}
const overlayLayers: LayerSpecification[] = [
  { id: "afp-area-fill", type: "fill", source: sceneSource, filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#79d5b4", "fill-opacity": 0.2 } },
  { id: "afp-area-line", type: "line", source: sceneSource, filter: ["==", ["geometry-type"], "Polygon"], paint: { "line-color": "#79d5b4", "line-width": 2, "line-dasharray": [2, 1] } },
  { id: "afp-track-lines", type: "line", source: sceneSource, filter: ["all", ["==", ["geometry-type"], "LineString"], ["==", ["get", "kind"], "track"]], paint: { "line-color": ["get", "color"], "line-width": 2.5, "line-opacity": 0.9 } },
  { id: "afp-engagement-lines", type: "line", source: sceneSource, filter: ["all", ["==", ["geometry-type"], "LineString"], ["==", ["get", "kind"], "engagement"]], paint: { "line-color": "#f6b84c", "line-width": 2, "line-dasharray": [4, 3], "line-opacity": 0.95 } },
  { id: "afp-waypoint-dots", type: "circle", source: sceneSource, filter: ["all", ["==", ["geometry-type"], "Point"], ["==", ["get", "kind"], "waypoint"]], paint: { "circle-radius": 3.5, "circle-color": ["get", "color"], "circle-stroke-color": "#0d1a26", "circle-stroke-width": 1 } },
  { id: "afp-platform-dots", type: "circle", source: sceneSource, filter: ["all", ["==", ["geometry-type"], "Point"], ["==", ["get", "kind"], "platform"]], paint: { "circle-radius": 6.5, "circle-color": ["get", "color"], "circle-stroke-color": "#edf3f7", "circle-stroke-width": 1.6 } },
]

export function ScenarioMap({ scene, settings, fitRequest, onStatus }: {
  scene: Scene | null
  settings: MapViewSettings
  fitRequest: number
  onStatus: (status: string) => void
}) {
  const element = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const markers = useRef<maplibregl.Marker[]>([])
  const bounds = useRef<maplibregl.LngLatBounds | null>(null)
  const [automaticUrl, setAutomaticUrl] = useState("")
  const [failedUrl, setFailedUrl] = useState("")
  const [selectedPlatform, setSelectedPlatform] = useState<Record<string, unknown> | null>(null)
  const current = useRef({ scene, settings })
  current.current = { scene, settings }
  const signature = JSON.stringify(scene)
  const lastScene = useRef(signature)

  useEffect(() => {
    if (settings.basemap !== "auto") return
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 3000)
    async function detectBasemap() {
      const bundled = new URL("/world-z6.pmtiles", window.location.origin)
      const response = await fetch(bundled, {
        headers: { Range: "bytes=0-126" }, signal: controller.signal, cache: "no-store",
      })
      const available = response.status === 206 && response.headers.get("content-range")?.startsWith("bytes 0-126/")
      await response.body?.cancel()
      if (available) return bundled.href
      const legacy = await fetch(LOCAL_MAP_HEALTH, { signal: controller.signal, cache: "no-store" })
      return legacy.ok ? LOCAL_PMTILES : ""
    }
    detectBasemap()
      .then((url) => { if (!controller.signal.aborted) setAutomaticUrl(url) })
      .catch(() => { if (!controller.signal.aborted) setAutomaticUrl("") })
      .finally(() => window.clearTimeout(timeout))
    return () => { controller.abort(); window.clearTimeout(timeout) }
  }, [settings.basemap])

  const requestedUrl = settings.basemap === "custom" ? settings.basemapUrl :
    settings.basemap === "auto" ? automaticUrl : ""
  const url = failedUrl === requestedUrl ? "" : requestedUrl

  useEffect(() => {
    const container = element.current
    if (!container) return
    let instance: MapLibreMap | undefined
    let loaded = false
    let timeout: number | undefined
    function create() {
      if (!container || !container.clientWidth || !container.clientHeight) return
      if (instance) { instance.resize(); return }
      const { settings: initial } = current.current
      try {
        instance = new maplibregl.Map({
          container, center: [initial.centerLon, initial.centerLat], zoom: initial.zoom,
          style: url ? mapStyle(url) : offlineStyle,
        })
      } catch {
        if (url) setFailedUrl(url)
        else onStatus("地图无法初始化")
        return
      }
      const active = instance
      map.current = active
      active.addControl(new maplibregl.NavigationControl({ showCompass: true }), "top-right")
      if (url) {
        timeout = window.setTimeout(() => { if (!loaded) setFailedUrl(url) }, 6500)
        active.on("error", () => { if (!loaded) setFailedUrl(url) })
      }
      active.on("load", () => {
        window.clearTimeout(timeout)
        loaded = true
        onStatus(url ? (current.current.settings.basemap === "auto" ? "离线瓦片底图" : "自定义底图") : requestedUrl ? "离线底图 · 瓦片不可用" : "离线示意图")
        active.addSource(sceneSource, { type: "geojson", data: empty })
        for (const layer of overlayLayers) active.addLayer(layer)
        active.on("click", "afp-platform-dots", (event) => {
          const idx = Number(event.features?.[0]?.properties?.platformIndex)
          const list = current.current.scene?.platforms ?? []
          if (Number.isInteger(idx) && list[idx]) setSelectedPlatform(list[idx])
        })
        active.on("mouseenter", "afp-platform-dots", () => { active.getCanvas().style.cursor = "pointer" })
        active.on("mouseleave", "afp-platform-dots", () => { active.getCanvas().style.cursor = "" })
        lastScene.current = JSON.stringify(current.current.scene)
        updateScene(active, current.current.scene, current.current.settings.showLabels)
        fit()
      })
    }

    const resize = new ResizeObserver(create)
    resize.observe(container)
    create()
    return () => {
      window.clearTimeout(timeout)
      resize.disconnect()
      markers.current.forEach((marker) => marker.remove())
      markers.current = []
      bounds.current = null
      instance?.remove()
      map.current = null
    }
  }, [url, requestedUrl, onStatus])

  function updateScene(instance: MapLibreMap, value: Scene | null, showLabels: boolean) {
    const rendered = sceneFeatures(value)
    const source = instance.getSource(sceneSource) as GeoJSONSource
    source.setData({ type: "FeatureCollection", features: rendered.features })
    markers.current.forEach((marker) => marker.remove())
    markers.current = showLabels ? rendered.labels.map(({ coordinate, title }) => {
      const label = document.createElement("span")
      label.className = "map-platform-label"
      label.textContent = title
      return new maplibregl.Marker({ element: label, anchor: "top", offset: [0, 10] })
        .setLngLat(coordinate).addTo(instance)
    }) : []
    bounds.current = rendered.points.length ?
      rendered.points.reduce((box, point) => box.extend(point), new maplibregl.LngLatBounds()) : null
  }

  function fit() {
    const instance = map.current
    if (!instance) return
    const { settings: view } = current.current
    if (bounds.current) {
      const padding = Math.min(70, Math.floor(Math.min(instance.getContainer().clientWidth, instance.getContainer().clientHeight) / 5))
      instance.fitBounds(bounds.current, { padding, maxZoom: 8, duration: 450 })
    } else {
      instance.easeTo({ center: [view.centerLon, view.centerLat], zoom: view.zoom, duration: 250 })
    }
  }

  useEffect(() => {
    const instance = map.current
    if (!instance?.getSource(sceneSource)) return
    const changed = lastScene.current !== signature
    lastScene.current = signature
    updateScene(instance, current.current.scene, settings.showLabels)
    if (changed) fit()
  }, [signature, settings.showLabels])

  useEffect(() => {
    map.current?.easeTo({ center: [settings.centerLon, settings.centerLat], zoom: settings.zoom, duration: 250 })
  }, [settings.centerLat, settings.centerLon, settings.zoom])

  useEffect(() => { if (fitRequest) fit() }, [fitRequest])
  useEffect(() => { setSelectedPlatform(null) }, [signature])
  const engagement = selectedPlatform && typeof selectedPlatform.engagement === "object" && selectedPlatform.engagement !== null
    ? selectedPlatform.engagement as Record<string, unknown> : null
  return <div style={{ position: "relative", width: "100%", height: "100%" }}>
    <div className="map-canvas" ref={element} aria-label="AFSIM 态势地图" />
    {selectedPlatform && <div style={{
      position: "absolute", right: 12, bottom: 44, zIndex: 10, maxWidth: 280,
      background: "rgba(13, 24, 36, 0.94)", border: "1px solid rgba(120, 168, 210, 0.35)",
      borderRadius: 8, padding: "10px 12px", fontSize: 12, color: "#e6eff8",
      boxShadow: "0 8px 24px rgba(0,0,0,0.45)",
    }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
        <strong>{String(selectedPlatform.name ?? "平台")}</strong>
        <button type="button" className="small-button" onClick={() => setSelectedPlatform(null)}>关闭</button>
      </div>
      <div style={{ display: "grid", gap: 3, color: "#b6cadc" }}>
        <span>阵营 / 类型：{String(selectedPlatform.side ?? "—")} / {String(selectedPlatform.type || selectedPlatform.archetype || "—")}</span>
        <span>坐标：{String(selectedPlatform.lat ?? "—")}, {String(selectedPlatform.lon ?? "—")}（高度 {String(selectedPlatform.alt_m ?? 0)} m）</span>
        <span>速度：{String(selectedPlatform.speed ?? 0)} m/s{selectedPlatform.stationary ? "（静止）" : ""}</span>
        {Boolean(selectedPlatform.role) && <span>角色：{String(selectedPlatform.role)}</span>}
        {Boolean(selectedPlatform.sensors) && <span>传感器：{String(selectedPlatform.sensors)}</span>}
        {Boolean(selectedPlatform.weapons) && <span>武器：{String(selectedPlatform.weapons)}</span>}
        {Boolean(selectedPlatform.behavior) && <span>动态行为：{String(selectedPlatform.behavior)}</span>}
        {engagement && <span style={{ color: "#f6b84c" }}>
          攻击/任务方案：{String(engagement.action || "目标")} → {String(engagement.targetName || "未指定")}{engagement.weapon ? ` (${String(engagement.weapon)})` : ""}
        </span>}
      </div>
    </div>}
  </div>
}

function position(value: unknown): Coordinate | null {
  if (!value || typeof value !== "object") return null
  const { lat, lon } = value as Record<string, unknown>
  if (lat == null || lon == null || lat === "" || lon === "") return null
  const latitude = Number(lat), longitude = Number(lon)
  return Number.isFinite(latitude) && Math.abs(latitude) <= 90 &&
    Number.isFinite(longitude) && Math.abs(longitude) <= 180 ? [longitude, latitude] : null
}

function sceneFeatures(scene: Scene | null) {
  type Geometry =
    | { type: "Point"; coordinates: Coordinate }
    | { type: "LineString"; coordinates: Coordinate[] }
    | { type: "Polygon"; coordinates: Coordinate[][] }
  const features: Array<{ type: "Feature"; properties: Record<string, string | number>; geometry: Geometry }> = []
  const points: Coordinate[] = []
  const labels: Array<{ coordinate: Coordinate; title: string }> = []
  const namedLocations = new Map<string, Coordinate>()
  for (const platform of scene?.platforms ?? []) {
    const coord = position(platform)
    if (coord && typeof platform.name === "string") namedLocations.set(platform.name, coord)
  }
  for (const area of scene?.areas ?? []) {
    const center = position(area.center)
    if (center && typeof area.name === "string") namedLocations.set(area.name, center)
  }
  for (const [index, platform] of (scene?.platforms ?? []).entries()) {
    const coordinate = position(platform)
    if (!coordinate) continue
    const title = String(platform.name ?? "平台")
    const color = platform.side === "blue" || platform.side === "蓝方" ? "#74baff" :
      platform.side === "white" ? "#d9e4ee" : "#f8897a"
    points.push(coordinate)
    labels.push({ coordinate, title })
    features.push({
      type: "Feature",
      properties: { kind: "platform", color, platformIndex: index, name: title },
      geometry: { type: "Point", coordinates: coordinate },
    })
    const rawTrack = Array.isArray(platform.track) ? platform.track : []
    const track = rawTrack.map(position).filter((point): point is Coordinate => point !== null)
    if (track.length > 1) {
      points.push(...track)
      features.push({
        type: "Feature",
        properties: { kind: "track", color },
        geometry: { type: "LineString", coordinates: track },
      })
      for (let wpIndex = 1; wpIndex < rawTrack.length; wpIndex++) {
        const wpCoord = position(rawTrack[wpIndex])
        if (!wpCoord) continue
        const wpType = String((rawTrack[wpIndex] as Record<string, unknown>)?.type ?? "")
        features.push({
          type: "Feature",
          properties: { kind: "waypoint", color: wpType === "TARGET" ? "#f6b84c" : color },
          geometry: { type: "Point", coordinates: wpCoord },
        })
      }
    }
    const engagement = typeof platform.engagement === "object" && platform.engagement !== null
      ? platform.engagement as Record<string, unknown> : null
    const targetName = typeof engagement?.targetName === "string" ? engagement.targetName : ""
    const targetCoord = targetName ? namedLocations.get(targetName) : undefined
    if (targetCoord) {
      const origin = track.length > 1 ? track[track.length - 1]! : coordinate
      features.push({
        type: "Feature",
        properties: { kind: "engagement", color: "#f6b84c" },
        geometry: { type: "LineString", coordinates: [origin, targetCoord] },
      })
    }
  }
  for (const area of scene?.areas ?? []) {
    const polygon = (Array.isArray(area.polygon) ? area.polygon : []).map(position).filter((point): point is Coordinate => point !== null)
    if (polygon.length > 2) {
      points.push(...polygon)
      features.push({ type: "Feature", properties: { kind: "area" }, geometry: { type: "Polygon", coordinates: [[...polygon, polygon[0]!]] } })
    }
  }
  return { features, points, labels }
}
