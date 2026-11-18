import { config } from "@b4run/cli"

export default config({
  appDir: "src/app",
  agentsMd: { writable: false },
  // Project artifacts and snapshots are owned by the scoped B4 workspace.
  build: { targets: ["node"] },
  server: {
    // Only the brief's typed output is accepted from the web client. Project
    // identity comes from B4's trusted thread context, never forwarded JSON.
    agui: { clientForwardedProps: { "/afsim": ["responseSchema"] } },
  },
})
