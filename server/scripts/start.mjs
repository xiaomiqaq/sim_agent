import { existsSync } from "node:fs"
import { fileURLToPath, pathToFileURL } from "node:url"

const cli = ["../node_modules", "../../node_modules"]
  .map((directory) => fileURLToPath(new URL(`${directory}/@b4run/cli/bin/b4.js`, import.meta.url)))
  .find(existsSync)

if (!cli) throw new Error("B4 CLI is missing. Run npm install from the project root.")
process.argv.splice(1, 1, cli, "start", "--host", "127.0.0.1", "--port", "3003")
await import(pathToFileURL(cli).href)
