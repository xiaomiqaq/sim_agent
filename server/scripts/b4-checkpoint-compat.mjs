import { registerHooks } from "node:module"

const pendingInterruptsPath = "/@b4run/cli/dist/lib/dev/pending-interrupts.js"
const pendingInterruptsGuard = "if (write.length < 3 || !isRecord(write[2]))"
const pendingInterruptsAssignment = "const value = write[2];"
const providerMessagePath = "/@b4run/langchain/dist/provider-message.js"
const providerMessageImport = 'import { AIMessage } from "@langchain/core/messages";'
const providerMessageFunction = "export function persistProviderMessage(message, provider) {"

function patchPendingInterrupts(source) {
  if (!source.includes(pendingInterruptsGuard) || !source.includes(pendingInterruptsAssignment)) {
    throw new Error("B4 checkpoint compatibility hook no longer matches the pinned CLI")
  }
  return source.replace(pendingInterruptsGuard, `const stored = write[2];
        const envelope = Array.isArray(stored) && stored.length === 1 ? stored[0] : stored;
        if (write.length < 3 || !isRecord(envelope))`)
    .replace(pendingInterruptsAssignment, "const value = envelope;")
}

function patchProviderMessages(source) {
  if (!source.includes(providerMessageImport) || !source.includes(providerMessageFunction)) {
    throw new Error("B4 provider-message compatibility hook no longer matches the pinned runtime")
  }
  return source.replace(
    providerMessageImport,
    'import { AIMessage, ChatMessage, ChatMessageChunk } from "@langchain/core/messages";',
  ).replace(providerMessageFunction, `function coerceAssistantLikeMessage(message) {
    if (AIMessage.isInstance(message)) return message;
    if (!ChatMessage.isInstance(message) && !ChatMessageChunk.isInstance(message)) return message;
    if (message.role !== undefined && message.role !== "" && message.role !== "assistant") return message;
    const fields = typeof message.toDict === "function" ? message.toDict().data : {};
    return new AIMessage({
        ...fields,
        content: message.content,
        additional_kwargs: message.additional_kwargs ?? {},
        response_metadata: message.response_metadata ?? {},
        ...(message.id !== undefined ? { id: message.id } : {}),
        ...(message.name !== undefined ? { name: message.name } : {}),
        ...(message.usage_metadata !== undefined ? { usage_metadata: message.usage_metadata } : {}),
        ...(Array.isArray(message.tool_calls) ? { tool_calls: message.tool_calls } : {}),
        ...(Array.isArray(message.invalid_tool_calls) ? { invalid_tool_calls: message.invalid_tool_calls } : {}),
    });
}

export function persistProviderMessage(message, provider) {
    message = coerceAssistantLikeMessage(message);`)
}

// B4 0.15.8 may persist one interrupt as a one-element array. Unwrap that
// storage envelope before the upstream parser validates IDs and decisions.
// OpenAI-compatible GLM streams may also aggregate a reasoning-first response
// into a roleless ChatMessageChunk. Normalize that model-only response before
// B4 stamps provider metadata so LangChain receives its required AIMessage.
registerHooks({
  load(url, context, nextLoad) {
    const loaded = nextLoad(url, context)
    if (!url.endsWith(pendingInterruptsPath) && !url.endsWith(providerMessagePath)) return loaded

    const source = typeof loaded.source === "string" ? loaded.source : Buffer.from(loaded.source ?? "").toString("utf8")
    return {
      ...loaded,
      source: url.endsWith(pendingInterruptsPath) ? patchPendingInterrupts(source) : patchProviderMessages(source),
    }
  },
})
