"""Drive one persisted Deep Agents graph and translate its stream to AG-UI."""

import asyncio
import logging

from langchain_core.messages import AIMessageChunk, ToolMessage, convert_to_messages
from langgraph.types import Command
from openai import APIConnectionError, APIStatusError

from . import protocol as ui
from .agent import build_agent
from .storage import dump

log = logging.getLogger(__name__)


def validate_resume(pending, resume):
    answers = {}
    for item in resume:
        key = item.get("interruptId")
        if not isinstance(key, str) or key in answers:
            raise ValueError("无效的审批 ID")
        if item.get("status") == "cancelled":
            answers[key] = "deny"
        elif item.get("status") == "resolved" and item.get("payload") in ("once", "deny"):
            answers[key] = item["payload"]
        else:
            raise ValueError("审批仅支持单次允许或拒绝")
    if set(answers) != {park["id"] for park in pending}:
        raise ValueError("审批已失效或存在未回答的审批，请刷新工程")
    return [answers[park["id"]] for park in pending]


def legacy_messages(messages):
    return convert_to_messages([{k: v for k, v in m.items() if k != "step"} for m in messages])


async def prepare(graph, config, state, user, decisions):
    if state["legacy"]:
        previous = legacy_messages(state["messages"])
        if decisions:
            # Rebuild only an unexecuted batch of simulation calls. Never replay
            # other tools from a partially completed legacy checkpoint.
            calls = previous[-1].tool_calls
            if [c["id"] for c in calls] != [p["toolCallId"] for p in state["pending"]]:
                raise ValueError("旧审批包含混合工具，请在旧版完成该审批后迁移")
            await graph.aupdate_state(config, {"messages": previous}, as_node="model")
            await graph.ainvoke(None, config)
        state["legacy"] = False
    else:
        previous = []
    if not decisions:
        return {"messages": [*previous, *convert_to_messages([user])]}
    snapshot = await graph.aget_state(config)
    if len(snapshot.interrupts) != 1:
        raise ValueError("检查点中没有对应的待审批操作")
    actions = snapshot.interrupts[0].value["action_requests"]
    if len(actions) != len(decisions):
        raise ValueError("审批请求数量不匹配")
    for request, park in zip(actions, state["pending"]):
        if (
            request["name"] != "runScenario"
            or dump(request["args"]) != park["metadata"]["detail"]["argsPreview"]
        ):
            raise ValueError("审批参数与检查点不一致")
    state["pending"] = []
    return Command(
        resume={
            "decisions": [
                {"type": "approve"}
                if answer == "once"
                else {"type": "reject", "message": "用户拒绝运行，请勿自动重试"}
                for answer in decisions
            ]
        }
    )


async def run_graph(project, saver, state, user, decisions):
    graph = build_agent(project, saver, state["response"], force_approval=bool(decisions))
    config = {"configurable": {"thread_id": project.key}, "recursion_limit": 120}
    resumed = state["pending"]
    data = await prepare(graph, config, state, user, decisions)
    if user:
        state["messages"].append(user)
    denied = {p["toolCallId"] for p, d in zip(resumed, decisions) if d == "deny"}
    active = {p["toolCallId"]: ui.stamp() for p in resumed}
    for key in active.keys() - denied:
        yield ui.step_event(key, ui.step("runScenario", "running", active[key]))
    mid = None
    pending_calls = []
    async for mode, event in graph.astream(
        data, config, stream_mode=["messages", "updates", "custom"], version="v1", durability="sync"
    ):
        if mode == "messages":
            chunk, meta = event
            if (
                meta.get("langgraph_node") == "model"
                and isinstance(chunk, AIMessageChunk)
                and chunk.text
            ):
                if not mid:
                    mid = ui.uid()
                    yield ui.text_start(mid)
                yield ui.text_delta(mid, chunk.text)
        elif mode == "custom" and isinstance(event, dict) and "progress" in event:
            for key in active.keys() - denied:
                yield ui.step_event(
                    key, ui.step("runScenario", "running", active[key], event["progress"])
                )
        elif mode == "updates":
            if "model" in event:
                msg = event["model"]["messages"][-1]
                if msg.invalid_tool_calls:
                    raise ValueError("模型返回的工具参数无效")
                message_id = mid or ui.uid()
                if mid:
                    yield ui.text_end(mid)
                    mid = None
                elif msg.text:
                    yield ui.text_start(message_id)
                    yield ui.text_delta(message_id, msg.text)
                    yield ui.text_end(message_id)
                calls = msg.tool_calls
                state["messages"].append(
                    dict(id=message_id, role="assistant", content=msg.text, tool_calls=calls)
                )
                require_approval = project.settings.get("AFSIM_REQUIRE_RUN_APPROVAL", "0") == "1"
                pending_calls = [c for c in calls if require_approval and c["name"] == "runScenario"]
                for call in calls:
                    for frame in ui.tool_events(message_id, call):
                        yield frame
                    active[call["id"]] = ui.stamp()
                    if not pending_calls:
                        yield ui.step_event(
                            call["id"], ui.step(call["name"], "running", active[call["id"]])
                        )
            elif "__interrupt__" in event:
                if not pending_calls:
                    raise ValueError("未知的审批请求")
                state["pending"] = [ui.approval(c, ui.uid()) for c in pending_calls]
            else:
                for update in event.values():
                    if not isinstance(update, dict):
                        continue
                    for msg in update.get("messages", []):
                        if not isinstance(msg, ToolMessage):
                            continue
                        key = msg.tool_call_id
                        item = dict(
                            id=msg.id or ui.uid(),
                            role="tool",
                            name=msg.name,
                            content=msg.content,
                            tool_call_id=key,
                            status=msg.status,
                        )
                        state["messages"].append(item)
                        for frame in ui.result_events(item, active.pop(key, ui.stamp()), key in denied):
                            yield frame


def error_message(exc):
    if isinstance(exc, APIStatusError):
        return f"模型接口返回 HTTP {exc.status_code}，请检查模型名称和凭据"
    if isinstance(exc, APIConnectionError):
        return "无法连接模型服务，请检查 OPENAI_BASE_URL"
    if isinstance(exc, ValueError):
        return str(exc)[:400]
    log.exception("Deep Agents invocation failed (%s)", type(exc).__name__)
    return "智能体执行异常，请检查模型服务和工程配置后重试"


async def produce(queue, app, project, state, run_id, user, resume, decisions):
    frames = [ui.started(project.thread, run_id, user, resume)]
    end = ui.finished(project.thread, run_id, cancelled=True)
    try:
        queue.put_nowait({k: v for k, v in frames[0].items() if k != "input"})
        async for event in run_graph(project, app.saver, state, user, decisions):
            frames.append(event)
            queue.put_nowait(event)
        end = ui.finished(project.thread, run_id, state["pending"])
    except asyncio.CancelledError:
        steps = {e["value"]["toolCallId"]: e["value"] for e in frames if e.get("name") == "b4.step"}
        for key, step in steps.items():
            if step["status"] == "running":
                event = ui.step_event(
                    key, {**step, "status": "cancelled", "label": "已取消", "settledAt": ui.stamp()}
                )
                frames.append(event)
                queue.put_nowait(event)
    except Exception as exc:
        end = {"type": "RUN_ERROR", "message": error_message(exc)}
    finally:
        app.active.pop(project.key, None)
        frames.append(end)
        app.history.finish(project, state, frames)
    queue.put_nowait(end)


def stream(app, project, *args):
    # Keep LangGraph outside Starlette's repeated disconnect cancellation.
    # One cancellation lets the model socket and any simulator exit cleanly.
    queue = asyncio.Queue()
    task = asyncio.create_task(produce(queue, app, project, *args))
    app.active[project.key] = task

    def finished(done):
        if app.active.get(project.key) is done:
            app.active.pop(project.key)
        queue.put_nowait(None)

    task.add_done_callback(finished)

    async def read():
        try:
            while (event := await queue.get()) is not None:
                yield "data: " + dump(event) + "\n\n"
            if not task.cancelled():
                task.result()
        finally:
            if not task.done():
                task.cancel()

    return read()
