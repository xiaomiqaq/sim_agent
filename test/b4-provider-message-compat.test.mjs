import assert from "node:assert/strict"
import path from "node:path"
import { pathToFileURL } from "node:url"
import { test } from "node:test"

import "../server/scripts/b4-checkpoint-compat.mjs"

const messages = await import("@langchain/core/messages")
const providerMessageUrl = pathToFileURL(path.resolve("node_modules/@b4run/langchain/dist/provider-message.js")).href
const { persistProviderMessage } = await import(providerMessageUrl)

test("normalizes a roleless reasoning-first GLM aggregate to AIMessage", () => {
  const input = new messages.ChatMessageChunk({
    role: undefined,
    content: "",
    additional_kwargs: { reasoning_content: "先推理，再给出 assistant 角色" },
    response_metadata: { model_provider: "openai" },
    id: "glm-reasoning-first",
  })

  const result = persistProviderMessage(input, "openai")

  assert.equal(messages.AIMessage.isInstance(result), true)
  assert.equal(result.id, "glm-reasoning-first")
  assert.equal(result.additional_kwargs.reasoning_content, "先推理，再给出 assistant 角色")
})

test("preserves tool calls while normalizing a generic assistant chunk", () => {
  const input = new messages.ChatMessageChunk({
    role: "assistant",
    content: "",
    additional_kwargs: {
      tool_calls: [{
        id: "call-list-dir",
        type: "function",
        function: { name: "listDir", arguments: '{"path":"projects"}' },
      }],
    },
  })

  const result = persistProviderMessage(input, "openai")

  assert.equal(messages.AIMessage.isInstance(result), true)
  assert.deepEqual(result.tool_calls.map((call) => ({ id: call.id, name: call.name, args: call.args })), [
    { id: "call-list-dir", name: "listDir", args: { path: "projects" } },
  ])
})

test("does not coerce an explicitly non-assistant generic message", () => {
  const input = new messages.ChatMessageChunk({ role: "user", content: "hello" })
  const result = persistProviderMessage(input, "openai")

  assert.equal(result, input)
  assert.equal(messages.AIMessage.isInstance(result), false)
})
