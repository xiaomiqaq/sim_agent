import { timingSafeEqual } from "node:crypto"
import { defineAuth, reject } from "@b4run/sdk"

export interface Principal {
  readonly id: string
  readonly isAdmin: boolean
}

const ID = /^v-[A-Za-z0-9_-]{8,64}$/
const localPrincipal: Principal = { id: "local", isAdmin: true }

export default defineAuth({
  authenticate: async ({ headers }) => {
    const expected = process.env.B4_INTERNAL_TOKEN
    if (!expected) return localPrincipal
    const presented = headers["x-internal-token"]
    const visitor = headers["x-b4-visitor"]
    if (!presented || !visitor || !ID.test(visitor)) return reject(401, { error: "unauthorized" })
    const a = Buffer.from(presented)
    const b = Buffer.from(expected)
    if (a.length !== b.length || !timingSafeEqual(a, b)) return reject(401, { error: "unauthorized" })
    return { id: visitor, isAdmin: false } satisfies Principal
  },
})
