import { addProtocol, type StyleSpecification } from "maplibre-gl"
import { Protocol } from "pmtiles"

export const LOCAL_MAP_HEALTH = "http://127.0.0.1:8091/health"
export const LOCAL_PMTILES = "http://127.0.0.1:8091/world-z6.pmtiles"
let registered = false

export function mapStyle(url: string): StyleSpecification | string {
  const address = url.trim()
  if (address.startsWith("pmtiles://") || /\.pmtiles(?:[?#]|$)/i.test(address)) {
    if (!registered) {
      const protocol = new Protocol()
      addProtocol("pmtiles", protocol.tile)
      registered = true
    }
    const source = address.startsWith("pmtiles://") ? address : `pmtiles://${address}`
    return {
      version: 8,
      sources: { basemap: { type: "vector", url: source, attribution: "© OpenStreetMap contributors" } },
      layers: [
        { id: "map-bg", type: "background", paint: { "background-color": "#0c1926" } },
        { id: "land", type: "fill", source: "basemap", "source-layer": "earth", paint: { "fill-color": "#263b50" } },
        { id: "cover", type: "fill", source: "basemap", "source-layer": "landcover", paint: { "fill-color": "#344f46", "fill-opacity": 0.45 } },
        { id: "water", type: "fill", source: "basemap", "source-layer": "water", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#102338" } },
        { id: "rivers", type: "line", source: "basemap", "source-layer": "water", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": "#32607d", "line-width": 1 } },
        { id: "roads", type: "line", source: "basemap", "source-layer": "roads", paint: { "line-color": "#617485", "line-width": 1 } },
        { id: "boundaries", type: "line", source: "basemap", "source-layer": "boundaries", paint: { "line-color": "#6a8193", "line-width": 1, "line-dasharray": [3, 2] } },
      ],
    }
  }
  if (["{z}", "{x}", "{y}"].every((token) => address.includes(token))) {
    return {
      version: 8,
      sources: { basemap: { type: "raster", tiles: [address], tileSize: 256 } },
      layers: [{ id: "raster-basemap", type: "raster", source: "basemap" }],
    }
  }
  return address
}
