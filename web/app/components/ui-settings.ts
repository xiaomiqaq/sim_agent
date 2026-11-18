export type MapViewSettings = {
  centerLat: number
  centerLon: number
  zoom: number
  showLabels: boolean
}

export const DEFAULT_MAP_SETTINGS: MapViewSettings = {
  centerLat: 31,
  centerLon: 124,
  zoom: 3.2,
  showLabels: true,
}
