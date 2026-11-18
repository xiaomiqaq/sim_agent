import { ownedThreads } from "@b4run/sdk"
import type { Principal } from "./auth.js"

export default ownedThreads<Principal>({ adminsRead: (principal) => principal.isAdmin })
