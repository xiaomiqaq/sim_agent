export interface ScenarioPlatform {
  readonly side: string
  readonly name: string
  readonly type?: string
  readonly sensors?: string
  readonly weapons?: string
  readonly position: string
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
