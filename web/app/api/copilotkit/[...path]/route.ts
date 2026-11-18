import { B4HttpAgent } from "@b4run/ag-ui/client"
import { createB4AgentRunner } from "@b4run/ag-ui/copilotkit-runtime"
import { CopilotRuntime, createCopilotRuntimeHandler, InMemoryAgentRunner } from "@copilotkit/runtime/v2"
import { historyFetch } from "../../../../lib/replay-errors"

export const runtime = "nodejs"
export const dynamic = "force-dynamic"

const baseUrl = process.env.B4_SERVER_URL ?? "http://127.0.0.1:3003"
const upstream = process.env.B4_INTERNAL_TOKEN
  ? (input: RequestInfo | URL, init?: RequestInit) => {
      const headers = new Headers(init?.headers)
      headers.set("x-internal-token", process.env.B4_INTERNAL_TOKEN!)
      return fetch(input, { ...init, headers })
    }
  : undefined
const agent = new B4HttpAgent({
  url: `${baseUrl}/agui/${encodeURIComponent("/afsim#agent")}`,
  ...(upstream ? { fetch: upstream } : {}),
})
const handler = createCopilotRuntimeHandler({
  runtime: new CopilotRuntime({
    agents: { default: agent },
    runner: createB4AgentRunner(InMemoryAgentRunner, { url: baseUrl, fetch: historyFetch(upstream ?? fetch) }),
  }),
  basePath: "/api/copilotkit",
})

export const GET = handler
export const POST = handler
