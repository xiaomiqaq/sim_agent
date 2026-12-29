import { existsSync, realpathSync } from "node:fs"
import { createHash } from "node:crypto"
import path from "node:path"
import { deny, ownedThreads } from "@b4run/sdk"
import type { Principal } from "./auth.js"

const policy = ownedThreads<Principal>({ adminsRead: (principal) => principal.isAdmin })
function deleting(id: string | undefined) {
  return !!id && /^[A-Za-z0-9_-]{1,100}$/.test(id) && existsSync(path.join(process.cwd(), ".b4", "project-deletions", `${id}.json`))
}
export default {
  create: (request: Parameters<NonNullable<typeof policy.create>>[0]) => deleting(request.threadId) ? deny() : policy.create!(request),
  fallback: (request: Parameters<typeof policy.fallback>[0]) => {
    if (request.action === "read" && request.operation === "thread.get" && request.threadId === "__afsim_delete_guard__" && request.principal?.id === "local") {
      const root = createHash("sha256").update(realpathSync(process.cwd())).digest("hex")
      return deny({ status: 404, body: { error: "afsim_delete_guard_v1", root, settings: {
        plan: process.env.AFSIM_PLAN_OUTPUT_DIR ?? "", scenario: process.env.AFSIM_SCENARIO_OUTPUT_DIR ?? "",
        windowsRun: process.env.AFSIM_WINDOWS_RUN_DIR ?? "", mission: process.env.AFSIM_MISSION_EXE ?? "",
      } } })
    }
    return request.action === "update" && deleting(request.threadId) ? deny() : policy.fallback(request)
  },
}
