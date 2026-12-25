import assert from "node:assert/strict"
import test from "node:test"
import { savedPlanScene } from "../web/lib/plan-scene.ts"

test("the map uses the linked scene only, including after a scene change", () => {
  const first = { title: "展馆" }
  const project = { scene: first, sceneRef: "a", planSceneRef: "a" }
  assert.equal(savedPlanScene(project), first)
  const changed = { ...project, sceneRef: "b", scene: {title: "室外"} }
  assert.equal(savedPlanScene(changed), null)
  assert.equal(savedPlanScene({...changed, planScene: first}), first)
  assert.equal(savedPlanScene({scene: first}), null)
  assert.equal(savedPlanScene(null), null)
})
