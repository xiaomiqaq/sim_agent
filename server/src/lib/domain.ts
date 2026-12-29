export interface ScenarioWaypoint {
  readonly lat: number
  readonly lon: number
  readonly altM?: number
  readonly type?: "IP" | "TurnPoint" | "TARGET"
  readonly label?: string
}

export interface ScenarioPlatform {
  readonly side: string
  readonly name: string
  readonly type?: string
  readonly archetype?: "air" | "ship" | "ground" | "awacs"
  readonly sensors?: string
  readonly weapons?: string
  /** Backward-compatible single start position. Prefer route[0] for moving platforms. */
  readonly position?: string
  /** Ordered route. The first waypoint is the platform's initial position. */
  readonly route?: readonly ScenarioWaypoint[]
  /** Exact ScenarioArea.name. Required when route is omitted. */
  readonly targetArea?: string
  readonly stationary?: boolean
}

export interface ScenarioArea {
  readonly kind: string
  readonly name: string
  readonly position: string
  readonly shape?: string
  readonly size?: string
}

export interface MissionTask {
  readonly phase?: string
  readonly name?: string
  readonly goal?: string
  readonly platform?: string
  readonly area?: string
  readonly start?: string
  readonly end?: string
  readonly note?: string
}
