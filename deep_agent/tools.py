"""Only these typed operations can change a project."""

import asyncio
import json
import math
from typing import Literal
from uuid import uuid4

from langchain_core.tools import StructuredTool
from langgraph.config import get_stream_writer

from .scenario import Generate, Input, Preview, render
from .simulation import Run, simulate
from .sampling import LessonRequest, create_lesson
from .storage import RESOURCES, dump, now, scoped, version, write_json


class Task(Input):
    phase: str = ""
    name: str = ""
    goal: str = ""
    platform: str = ""
    area: str = ""
    start: str = ""
    end: str = ""
    note: str = ""


class Plan(Input):
    title: str
    intent: str
    constraints: str
    tasks: list[Task]


class Entry(Input):
    name: str
    platformType: str
    lat: float
    lon: float
    altM: float = 0
    side: str = "blue"
    sensors: str = ""
    weapons: str = ""
    region: str = ""
    notes: str = ""


class Search(Input):
    region: str = ""
    platformType: str = ""
    lat: float | None = None
    lon: float | None = None
    radiusKm: float | None = None


class Analysis(Input):
    runId: str


class Skill(Input):
    name: Literal["afsim-skill"]


def save_plan(project, request):
    data = project.snapshot()
    plan = request.model_dump(exclude_unset=True)
    dest = project.file("plans", version())
    dest.mkdir(parents=True)
    lines = [
        "# " + request.title,
        "",
        "## 意图",
        "",
        request.intent or "（未填写）",
        "",
        "## 约束",
        "",
        request.constraints or "（未填写）",
        "",
        "## 任务",
    ]
    for i, task in enumerate(plan["tasks"], 1):
        title = task.get("name") or task.get("goal") or f"任务 {i}"
        if task.get("phase"):
            title += f"（{task['phase']}）"
        lines.extend(["", f"### {i}. {title}"])
        lines.extend(f"- {k}: {v}" for k, v in task.items() if v and k not in ("name", "goal", "phase"))
    write_json(dest / "plan.json", plan)
    (dest / "plan.md").write_text("\n".join(lines) + "\n", "utf8")
    write_json(dest / "meta.json", dict(projectId=project.thread, createdAt=now()))
    result = dict(projectId=project.thread, plan=plan, planPath=project.relative(dest))
    project.save({**data, **result, "title": request.title, "stage": "plan"})
    return dict(ok=True, **result, files=["plan.json", "plan.md", "meta.json"], **project.export(dest))


def knowledge(project, request):
    path = scoped(project.workspace, "private", project.owner, "blue-force.json")
    entries = json.loads(path.read_text("utf8")) if path.exists() else []
    if isinstance(request, Entry):
        if not 1 <= len(request.name.strip()) <= 200 or abs(request.lat) > 90 or abs(request.lon) > 180:
            raise ValueError("平台名称或坐标无效")
        entry = dict(**request.model_dump(), id=str(uuid4()), createdAt=now())
        entry["name"] = request.name.strip()
        entries.append(entry)
        write_json(path, entries)
        return dict(ok=True, entry=entry)

    def matches(row):
        if any(
            getattr(request, k).casefold() not in row[k].casefold() for k in ("region", "platformType")
        ):
            return False
        if None in (request.lat, request.lon, request.radiusKm):
            return True
        return (
            111.32
            * math.hypot(
                row["lat"] - request.lat,
                (row["lon"] - request.lon) * math.cos(math.radians(request.lat)),
            )
            <= request.radiusKm
        )

    return list(filter(matches, entries))


def analyze(project, request):
    data = project.snapshot()
    run = next((r for r in data["runs"] if r["runId"] == request.runId), None)
    if not run or run["status"] != "succeeded":
        raise ValueError("只能分析成功完成的仿真")
    item = next(r for r in data["iterations"] if r["runId"] == request.runId)
    counts = run["summary"].get("summary", run["summary"])
    evidence = run["summary"].get("sampling")
    objectives = [evidence] if evidence else []
    tasks = [] if evidence else (item.get("plan") or {}).get("tasks", [])
    for i, task in enumerate(tasks, 1):
        name = task.get("name") or task.get("goal") or f"目标 {i}"
        phase = task.get("phase")
        if phase == "警戒" or "巡逻" in name:
            count = counts.get("detections", 0)
            detail = f"检测到 {count} 个目标" if count else "无检测事件"
        elif phase == "拦截" or "拦截" in name:
            count = counts.get("weaponEvents", 0)
            detail = f"记录到 {count} 次武器事件" if count else "无武器事件"
        else:
            count, detail = None, "现有事件规则不能自动判定，需人工复核"
        objectives.append(
            dict(
                goal=name,
                status="unknown" if count is None else "met" if count else "not_met",
                detail=detail,
            )
        )
    item["objectives"] = objectives
    data["stage"] = "analyze"
    project.save(data)
    return dict(
        ok=True,
        runId=request.runId,
        round=item["round"],
        objectives=objectives,
        summary=counts,
        allMet=bool(objectives) and all(v["status"] == "met" for v in objectives),
    )


TOOLS = {
    "createSamplingLesson": (
        LessonRequest,
        "Use the configured MCP planner to build a fixed-station sampling clock example. "
        "Preview by default. Set save=true only on a request to save. Does not run mission.",
        create_lesson,
    ),
    "previewScenario": (
        Preview,
        "Validate a scenario in memory only.",
        lambda p, r: render(p, r, False),
    ),
    "generateScenario": (
        Generate,
        "Save a validated new scenario version.",
        lambda p, r: render(p, r, True),
    ),
    "savePlan": (Plan, "Save a structured mission plan as a new version.", save_plan),
    "runScenario": (Run, "Run an exact generated scenario after approval.", simulate),
    "analyzeRun": (Analysis, "Assess a completed simulation against its plan.", analyze),
    "addBlueForce": (Entry, "Save a platform in the user's private knowledge base.", knowledge),
    "searchBlueForce": (Search, "Find previously saved platforms.", knowledge),
    "readSkill": (
        Skill,
        "Read afsim-skill for AFSIM syntax, templates and diagnosis.",
        lambda p, r: (RESOURCES / "SKILL.md").read_text("utf8"),
    ),
}


def bind_tools(project):
    lock = asyncio.Lock()

    def build(name, schema, description, operation):
        async def call(**kwargs):
            request = schema(**kwargs)
            async with lock:
                try:
                    if name == "createSamplingLesson":
                        result = await operation(project, request)
                    elif name == "runScenario":
                        writer = get_stream_writer()
                        result = await operation(
                            project, request, lambda label: writer({"progress": label})
                        )
                    else:
                        result = operation(project, request)
                    return result if isinstance(result, str) else dump(result)
                except (ValueError, OSError, KeyError, StopIteration) as exc:
                    return dump({"ok": False, "error": str(exc) or "工程数据不完整"})

        return StructuredTool.from_function(
            coroutine=call,
            name=name,
            description=description,
            args_schema=schema,
            handle_validation_error=lambda e: str(e),
        )

    return [build(name, *spec) for name, spec in TOOLS.items()]
