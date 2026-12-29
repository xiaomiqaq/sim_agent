"""AG-UI 1.0 event encoding used by the existing CopilotKit client."""

import json
import time
from uuid import uuid4

from .storage import dump


def uid():
    return str(uuid4())


def stamp():
    return int(time.time() * 1000)


def started(thread, run, user=None, resume=None):
    payload = dict(
        threadId=thread,
        runId=run,
        messages=[user] if user else [],
        tools=[],
        context=[],
        state={},
        forwardedProps={},
    )
    if resume:
        payload["resume"] = resume
    return dict(type="RUN_STARTED", threadId=thread, runId=run, protocolVersion="1.0", input=payload)


def finished(thread, run, interrupts=None, cancelled=False):
    outcome = {"type": "cancelled" if cancelled else "success"}
    if interrupts:
        outcome = {"type": "interrupt", "interrupts": interrupts}
    return dict(type="RUN_FINISHED", threadId=thread, runId=run, outcome=outcome)


def approval(call, id):
    detail = dict(toolName="runScenario", argsPreview=dump(call["args"]), suggestedPattern="runScenario")
    metadata = dict(
        interruptId=id,
        type="permission-request",
        kind="tool",
        allowAlways=False,
        toolCallId=call["id"],
        step={"icon": "tool", "label": "运行 AFSIM 仿真"},
        detail=detail,
    )
    return dict(
        id=id,
        reason="tool",
        toolCallId=call["id"],
        metadata=metadata,
        responseSchema={"type": "string", "enum": ["once", "deny"]},
    )


def text_start(id):
    return dict(type="TEXT_MESSAGE_START", messageId=id, role="assistant")


def text_delta(id, text):
    return dict(type="TEXT_MESSAGE_CONTENT", messageId=id, delta=text)


def text_end(id):
    return dict(type="TEXT_MESSAGE_END", messageId=id)


def tool_events(message_id, call):
    key = call["id"]
    yield dict(
        type="TOOL_CALL_START", toolCallId=key, toolCallName=call["name"], parentMessageId=message_id
    )
    yield dict(type="TOOL_CALL_ARGS", toolCallId=key, delta=dump(call["args"]))
    yield dict(type="TOOL_CALL_END", toolCallId=key)


LABELS = {
    "createMetadata": "生成场景元数据",
    "updateMetadata": "更新场景元数据",
    "getProjectState": "读取工程状态",
    "createSamplingLesson": "MCP 规划与采样实验",
    "task": "委派子任务",
    "previewScenario": "预览场景",
    "savePlan": "保存计划",
    "runScenario": "运行 AFSIM",
    "analyzeRun": "分析结果",
    "readSkill": "读取 AFSIM 技能",
    "addBlueForce": "保存知识条目",
    "searchBlueForce": "检索知识库",
    "write_todos": "更新待办",
}


def step_event(id, step):
    return dict(type="CUSTOM", name="b4.step", value={**step, "toolCallId": id})


def step(name, status, start, label=None):
    icon = {"savePlan": "write", "analyzeRun": "chart", "searchBlueForce": "search"}.get(name, "tool")
    data = dict(
        v=1,
        kind="server",
        icon=icon,
        label=(label or LABELS.get(name, name))[:120],
        status=status,
        startedAt=start,
    )
    if status != "running":
        data["settledAt"] = stamp()
    return data


def result_events(message, start, denied=False):
    content = message["content"]
    text = content if isinstance(content, str) else dump(content)
    key, name = message["tool_call_id"], message.get("name", "tool")
    try:
        value = json.loads(text)
    except ValueError:
        value = None
    status = "failed" if message.get("status") == "error" else "completed"
    label = LABELS.get(name, name)
    if isinstance(value, dict):
        if value.get("ok") is False or value.get("status") in ("failed", "cancelled", "timed_out"):
            status = "failed"
        detail = next(
            (
                value[k]
                for k in (
                    "error",
                    "exportWarning",
                    "exportPath",
                    "projectEntryPath",
                    "scenarioPath",
                    "planPath",
                )
                if value.get(k)
            ),
            "",
        )
        if (
            name == "task"
            and value.get("persisted")
            and str(value.get("scenarioId", "")).startswith("wsf-")
        ):
            check = value.get("check") or {}
            run_info = value.get("run") or {}
            if run_info.get("status") == "succeeded":
                label = "AFSIM 工程已保存并运行完成"
            elif run_info.get("status"):
                label = f"AFSIM 工程已保存 · 运行状态 {run_info.get('status')}"
            else:
                label = {
                    "passed": "AFSIM 工程已保存 · 语法校验通过",
                    "source_only": "AFSIM 工程已保存 · 仅保存源码",
                }.get(check.get("status"), "AFSIM 工程已保存 · 未校验语法")
            detail = run_info.get("error") or check.get("reason") or detail
        elif name == "task" and value.get("persisted") and value.get("verdict"):
            verdict_label = {
                "met": "目标已达成",
                "partial": "部分达成",
                "not_met": "目标未达成",
                "failed": "运行失败",
            }.get(value.get("verdict"), str(value.get("verdict")))
            label = f"第 {value.get('round', '?')} 轮结果分析 · {verdict_label}"
            detail = value.get("analysisSummary") or detail
        if detail:
            label += " · " + str(detail)
    if denied:
        status, label = "denied", "已拒绝运行"
    item = message.get("step") or step(name, status, start, label)
    yield step_event(key, item)
    yield dict(
        type="TOOL_CALL_RESULT",
        toolCallId=key,
        messageId=message.get("id") or uid(),
        content=text,
        metadata={"b4.step": item},
    )


def replay(thread, messages, pending):
    events, run = [], None
    for msg in messages:
        role = msg["role"]
        if role == "user":
            if run:
                events.append(finished(thread, run))
            run = msg["id"]
            events.append(started(thread, run, msg))
        elif role == "assistant":
            if msg.get("content") and isinstance(msg["content"], str):
                mid = msg["id"]
                events.extend([text_start(mid), text_delta(mid, msg["content"]), text_end(mid)])
            for call in msg.get("tool_calls", []):
                events.extend(tool_events(msg["id"], call))
        elif role == "tool":
            events.extend(result_events(msg, stamp()))
    if run:
        events.append(finished(thread, run, pending))
    return events
