import { z } from "zod"

// The B4 thread checkpoint carries the current workbench snapshot. Durable
// artifacts also live in ctx.fs so they can be restored or inspected.
export default z.object({
  project: z.record(z.string(), z.unknown()).nullable().default(null),
})
