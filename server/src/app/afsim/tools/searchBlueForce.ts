import type { B4ToolContext, ToolDisplay } from "@b4run/sdk"
import { privateFile } from "../../../lib/project-store.js"

interface Entry {
  id: string
  name: string
  platformType: string
  lat: number
  lon: number
  altM: number
  side: string
  sensors: string
  weapons: string
  region: string
  notes: string
}
type SearchInput = { readonly region?: string; readonly platformType?: string; readonly lat?: number; readonly lon?: number; readonly radiusKm?: number }

/** Find saved blue-force platforms and their known capabilities. */
export default async (
  input: SearchInput,
  ctx: B4ToolContext,
): Promise<Entry[]> => {
  const path=privateFile(ctx,"blue-force.json")
  const raw=await ctx.fs.readFile(path).catch(()=>"[]")
  let entries:Entry[]
  try { entries=JSON.parse(raw) as Entry[] } catch { throw new Error("Blue-force knowledge data is invalid") }
  return entries.filter((entry)=>
    (!input.region||entry.region.toLowerCase().includes(input.region.toLowerCase()))&&
    (!input.platformType||entry.platformType.toLowerCase().includes(input.platformType.toLowerCase()))&&
    (input.lat===undefined||input.lon===undefined||input.radiusKm===undefined||Math.hypot((entry.lat-input.lat)*111.32,(entry.lon-input.lon)*111.32*Math.cos(input.lat*Math.PI/180))<=input.radiusKm),
  )
}

export const display = {
  icon: "search",
  running: () => "Searching the blue-force knowledge base",
  done: (_input, output) => `Found ${output.length} knowledge-base entries`,
  failed: () => "Knowledge-base search failed",
} satisfies ToolDisplay<SearchInput, Entry[]>
