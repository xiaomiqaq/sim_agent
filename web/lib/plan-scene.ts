type Scene = { title?: string; missionGoal?: string; platforms?: Record<string, unknown>[]; areas?: Record<string, unknown>[] }

export type SceneViews = {
  sceneRef?: string | null
  scene?: Scene | null
  initialSceneRef?: string | null
  initialScene?: Scene | null
  planSceneRef?: string | null
  planScene?: Scene | null
}

export function savedPlanScene(project: SceneViews | null) {
  if (!project?.planSceneRef) return null
  return (project.planSceneRef === project.sceneRef ? project.scene : project.planScene) ?? null
}
