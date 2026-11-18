import type { B4ToolContext } from "@b4run/sdk"
import { randomUUID } from "node:crypto"
import { privateFile } from "../../../lib/project-store.js"

interface KnowledgeEntry {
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
  createdAt: string
}

/** Save a blue-force platform to the current user's private knowledge base. */
export default async (input: {
  readonly name: string
  readonly platformType: string
  readonly lat: number
  readonly lon: number
  readonly altM?: number
  readonly side?: string
  readonly sensors?: string
  readonly weapons?: string
  readonly region?: string
  readonly notes?: string
}, ctx: B4ToolContext): Promise<{ ok: true; entry: KnowledgeEntry }> => {
  if (!input.name.trim() || input.name.length > 200) throw new Error("A platform name of 1–200 characters is required")
  if (input.lat < -90 || input.lat > 90 || input.lon < -180 || input.lon > 180) throw new Error("Coordinates are outside valid bounds")
  const path=privateFile(ctx,"blue-force.json")
  const raw=await ctx.fs.readFile(path).catch(()=>"[]")
  let entries:KnowledgeEntry[]
  try { entries=JSON.parse(raw) as KnowledgeEntry[] } catch { throw new Error("Blue-force knowledge data is invalid") }
  const entry:KnowledgeEntry={id:randomUUID(),name:input.name.trim(),platformType:input.platformType,lat:input.lat,lon:input.lon,altM:input.altM??0,side:input.side??"blue",sensors:input.sensors??"",weapons:input.weapons??"",region:input.region??"",notes:input.notes??"",createdAt:new Date().toISOString()}
  entries.push(entry)
  await ctx.fs.writeFile(path,`${JSON.stringify(entries,null,2)}\n`)
  return {ok:true,entry}
}
