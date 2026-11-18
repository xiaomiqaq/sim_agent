import type { Metadata, Viewport } from "next"
import type { ReactNode } from "react"
import "@copilotkit/react-core/v2/styles.css"
import "@b4run/ag-ui/styles.css"
import "maplibre-gl/dist/maplibre-gl.css"
import "./styles/workbench.css"

export const metadata: Metadata = {
  title: "AFSIM Planner",
  description: "AFSIM scenario planning and analysis workbench",
}

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#111923" }

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="zh-CN" className="dark" data-b4-theme="dark"><body>{children}</body></html>
}
