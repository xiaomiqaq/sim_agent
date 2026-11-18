"use client"

import maplibregl, { type GeoJSONSource, type Map as MapLibreMap } from "maplibre-gl"
import { useEffect, useRef } from "react"
import type { MapViewSettings } from "./ui-settings"

type Scene = { platforms?: Array<Record<string, unknown>>; areas?: Array<Record<string, unknown>> }

const empty = { type: "FeatureCollection", features: [] }

export function ScenarioMap({ scene, settings }: { scene: Scene | null; settings: MapViewSettings }) {
  const element = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const current = useRef<Scene | null>(scene)
  const currentSettings = useRef<MapViewSettings>(settings)
  const sceneSignature = JSON.stringify(scene)
  const renderedSignature = useRef(sceneSignature)
  current.current = scene
  currentSettings.current = settings

  useEffect(() => {
    if (!element.current || map.current) return
    const instance = new maplibregl.Map({
      container: element.current,
      center: [settings.centerLon, settings.centerLat],
      zoom: settings.zoom,
      attributionControl: false,
      style: {
        version: 8,
        sources: {
          coast: { type: "geojson", data: "/coastline.json" },
          graticule: { type: "geojson", data: empty as never },
          entities: { type: "geojson", data: empty as never },
        },
        layers: [
          { id: "bg", type: "background", paint: { "background-color": "#0b131b" } },
          { id: "graticule", type: "line", source: "graticule", paint: { "line-color": "#20303c", "line-width": 1, "line-dasharray": [2, 3] } },
          { id: "coast-fill", type: "fill", source: "coast", paint: { "fill-color": "#172631", "fill-opacity": 0.8 } },
          { id: "coast-line", type: "line", source: "coast", paint: { "line-color": "#3b5666", "line-width": 1.2 } },
          { id: "areas-fill", type: "fill", source: "entities", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#58c89a", "fill-opacity": 0.16 } },
          { id: "areas-line", type: "line", source: "entities", filter: ["==", ["geometry-type"], "Polygon"], paint: { "line-color": "#58c89a", "line-width": 2, "line-dasharray": [2, 1] } },
          { id: "track-lines", type: "line", source: "entities", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": ["match", ["get", "side"], "blue", "#62a9ef", "蓝方", "#62a9ef", "#f27469"], "line-width": 2.5, "line-opacity": 0.85 } },
          { id: "platform-dots", type: "circle", source: "entities", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": 6, "circle-color": ["match", ["get", "side"], "blue", "#62a9ef", "蓝方", "#62a9ef", "#f27469"], "circle-stroke-color": "#e8f1f5", "circle-stroke-width": 1.5 } },
          { id: "platform-labels", type: "symbol", source: "entities", filter: ["==", ["geometry-type"], "Point"], layout: { "text-field": ["get", "name"], "text-offset": [0, 1.3], "text-size": 11 }, paint: { "text-color": "#d7e4eb", "text-halo-color": "#091119", "text-halo-width": 1.5 } },
        ],
      },
    })
    map.current = instance
    instance.addControl(new maplibregl.NavigationControl({ showCompass: true }), "top-right")
    instance.on("load", () => {
      const lines = { type: "FeatureCollection", features: Array.from({ length: 14 }, (_, i) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: i < 7 ? [[108 + i * 5, 12], [108 + i * 5, 52]] : [[100, 12 + (i - 7) * 6], [145, 12 + (i - 7) * 6]] } })) }
      ;(instance.getSource("graticule") as GeoJSONSource)?.setData(lines as never)
      instance.setLayoutProperty("platform-labels", "visibility", currentSettings.current.showLabels ? "visible" : "none")
      drawScene(instance, current.current)
    })
    const resize = new ResizeObserver(() => instance.resize())
    resize.observe(element.current)
    return () => { resize.disconnect(); instance.remove(); map.current = null }
  }, [])

  useEffect(() => {
    const instance = map.current
    if (!instance) return
    instance.easeTo({ center: [settings.centerLon, settings.centerLat], zoom: settings.zoom, duration: 250 })
    if (instance.getLayer("platform-labels")) {
      instance.setLayoutProperty("platform-labels", "visibility", settings.showLabels ? "visible" : "none")
    }
  }, [settings.centerLat, settings.centerLon, settings.showLabels, settings.zoom])

  useEffect(() => {
    if (!map.current?.isStyleLoaded() || renderedSignature.current === sceneSignature) return
    renderedSignature.current = sceneSignature
    drawScene(map.current, scene)
  }, [sceneSignature])
  return <div className="map-canvas" ref={element} aria-label="AFSIM 态势地图" />
}

function drawScene(map: MapLibreMap, scene: Scene | null) {
  const features: object[] = []
  for (const p of scene?.platforms ?? []) {
    const lat = Number(p.lat), lon = Number(p.lon)
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue
    features.push({ type: "Feature", properties: { name: String(p.name ?? "平台"), side: String(p.side ?? "red") }, geometry: { type: "Point", coordinates: [lon, lat] } })
    const track = Array.isArray(p.track) ? p.track : []
    const line = track.map((v) => [Number((v as Record<string, unknown>).lon), Number((v as Record<string, unknown>).lat)]).filter((v) => v.every(Number.isFinite))
    if (line.length > 1) features.push({ type: "Feature", properties: { name: String(p.name ?? "航迹"), side: String(p.side ?? "red") }, geometry: { type: "LineString", coordinates: line } })
  }
  for (const area of scene?.areas ?? []) {
    const polygon = Array.isArray(area.polygon) ? area.polygon.map((v) => [Number((v as Record<string, unknown>).lon), Number((v as Record<string, unknown>).lat)]) : []
    if (polygon.length > 2) features.push({ type: "Feature", properties: { name: String(area.name ?? "区域") }, geometry: { type: "Polygon", coordinates: [[...polygon, polygon[0]]] } })
  }
  const source = map.getSource("entities") as GeoJSONSource | undefined
  source?.setData({ type: "FeatureCollection", features } as never)
  if (!features.length) return
  const coordinates = features.flatMap((feature) => {
    const geometry = (feature as { geometry?: { coordinates?: unknown } }).geometry
    const out: [number, number][] = []
    const visit = (value: unknown) => {
      if (!Array.isArray(value)) return
      if (value.length === 2 && typeof value[0] === "number" && typeof value[1] === "number") out.push([value[0], value[1]])
      else value.forEach(visit)
    }
    visit(geometry?.coordinates)
    return out
  })
  if (coordinates.length) {
    const bounds = coordinates.reduce((b, point) => b.extend(point), new maplibregl.LngLatBounds(coordinates[0], coordinates[0]))
    map.fitBounds(bounds, { padding: 70, maxZoom: 8, duration: 500 })
  }
}
