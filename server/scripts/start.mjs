import "./b4-checkpoint-compat.mjs"
import { existsSync } from "node:fs"
import { fileURLToPath, pathToFileURL } from "node:url"

// The OpenAI-compatible client validates that apiKey is non-empty even when
// a local vLLM/Ollama-compatible endpoint does not authenticate requests.
// Only use a placeholder for an explicitly configured custom endpoint; leave
// the default cloud endpoint untouched so a missing real key still fails loud.
if (process.env.OPENAI_BASE_URL?.trim() && !process.env.OPENAI_API_KEY?.trim()) {
  process.env.OPENAI_API_KEY = "local"
}

const cli = ["../node_modules", "../../node_modules"]
  .map((directory) => fileURLToPath(new URL(`${directory}/@b4run/cli/bin/b4.js`, import.meta.url)))
  .find(existsSync)

if (!cli) throw new Error("B4 CLI is missing. Run npm install from the project root.")
process.argv.splice(1, 1, cli, "start", "--host", "127.0.0.1", "--port", "3003")
await import(pathToFileURL(cli).href)
