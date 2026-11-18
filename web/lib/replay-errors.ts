type RecordValue = Record<string, unknown>

function record(value: unknown): value is RecordValue {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

// Only the runner's checkpoint read calls this. Live SSE events are untouched.
export function markHistoricalErrors(body: unknown): unknown {
  if (!record(body) || !Array.isArray(body.events)) return body
  return {
    ...body,
    events: body.events.map((event: unknown) => {
      if (!record(event) || event.type !== "RUN_ERROR") return event
      return { ...event, rawEvent: { ...(record(event.rawEvent) ? event.rawEvent : {}), b4HistoricalReplay: true } }
    }),
  }
}

export function isHistoricalRunError(code: string, context: RecordValue): boolean {
  const event = context.event
  return code === "agent_run_error_event" && record(event) && event.type === "RUN_ERROR" &&
    record(event.rawEvent) && event.rawEvent.b4HistoricalReplay === true
}

export function historyFetch(upstream: typeof fetch): typeof fetch {
  return async (input, init) => {
    const response = await upstream(input, init)
    if (!response.ok) return response
    const body = markHistoricalErrors(await response.json())
    const headers = new Headers(response.headers)
    headers.delete("content-length")
    headers.delete("content-encoding")
    return Response.json(body, { status: response.status, headers })
  }
}
