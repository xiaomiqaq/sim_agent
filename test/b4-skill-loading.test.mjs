import assert from "node:assert/strict"
import path from "node:path"
import { test } from "node:test"
import { createSkillsMarker } from "@b4run/core"
import { nodeMarkerFs } from "@b4run/core/node"

test("B4 discovers and loads the AFSIM route skill", async () => {
  const routeDir = path.resolve("server/src/app/afsim")
  const contribution = await createSkillsMarker().load(routeDir, { markerFs: nodeMarkerFs })
  const readSkill = contribution.tools.find((tool) => tool.name === "readSkill")

  assert.ok(readSkill)
  const body = await readSkill.run({ name: "afsim-skill" })
  assert.match(body, /AFSIM Skill/)
  assert.match(contribution.promptFragment.render(), /afsim-skill/)
})
