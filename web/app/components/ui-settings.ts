export type MapViewSettings = {
  centerLat: number
  centerLon: number
  zoom: number
  basemap: "auto" | "offline" | "custom"
  basemapUrl: string
  showLabels: boolean
}

export const DEFAULT_MAP_SETTINGS: MapViewSettings = {
  centerLat: 31,
  centerLon: 124,
  zoom: 3.2,
  basemap: "auto",
  basemapUrl: "",
  showLabels: true,
}
