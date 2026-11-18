import assert from "node:assert/strict"
import test from "node:test"
import { RunErrorEventSchema } from "@ag-ui/core/schemas"
import { historyFetch, isHistoricalRunError, markHistoricalErrors } from "../web/lib/replay-errors.ts"

const failure = { type: "RUN_ERROR", message: "Missing credentials", runId: "old-run", timestamp: 1 }

test("history preserves failed runs and subsequent successes, with a schema-compatible replay marker", () => {
  const success = { type: "RUN_FINISHED", threadId: "thread", runId: "new-run" }
  const original = { events: [failure, success], warnings: [] }
  const marked = markHistoricalErrors(original)
  const restored = RunErrorEventSchema.parse(marked.events[0])
  assert.equal(restored.type, "RUN_ERROR")
  assert.equal(restored.message, failure.message)
  assert.equal(isHistoricalRunError("agent_run_error_event", { event: restored }), true)
  assert.equal(marked.events[1], success)
  assert.equal(original.events[0].rawEvent, undefined)
})

test("live failures, unmarked old timestamps and other errors are never suppressed", () => {
  assert.equal(isHistoricalRunError("agent_run_error_event", { event: failure }), false)
  assert.equal(isHistoricalRunError("agent_connect_failed", { event: markHistoricalErrors({ events: [failure] }).events[0] }), false)
  assert.equal(isHistoricalRunError("agent_run_error_event", {}), false)
})

test("history transport retains request authentication and cancellation", async () => {
  const init = { headers: { "x-internal-token": "test-token" }, signal: new AbortController().signal }
  const read = historyFetch(async (url, received) => {
    assert.equal(url, "http://local/threads/thread/events")
    assert.equal(received, init)
    return Response.json({ events: [failure] }, { headers: { "content-length": "1" } })
  })
  const response = await read("http://local/threads/thread/events", init)
  assert.equal(response.headers.has("content-length"), false)
  const body = await response.json()
  assert.equal(body.events[0].rawEvent.b4HistoricalReplay, true)
})

test("authorization and missing-thread responses pass through unchanged", async () => {
  for (const status of [401, 404, 409, 500]) {
    const response = new Response("unavailable", { status })
    assert.equal(await historyFetch(async () => response)("http://local/history"), response)
  }
})
