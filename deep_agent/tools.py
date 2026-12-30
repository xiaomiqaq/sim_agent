"""Only these typed operations can change a project."""

import asyncio
import json
import math
from typing import Literal
from uuid import uuid4

from langchain_core.tools import StructuredTool
from langgraph.config import get_stream_writer
from pydantic import Field

from .module_registry import read_module_entry
from .scenario import Input, Preview, ScenePatch, apply_scene_patch, normalize_scene, render
from .simulation import Run, simulate
from .skills_loader import read_skill_file
from .storage import dump, now, scoped, version, write_json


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
    strategy: str = Field(default="", max_length=1000)
    revisionNotes: str = Field(default="", max_length=2000)
    sceneUpdates: ScenePatch | None = None


class ProjectStateQuery(Input):
    pass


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


class ModuleQuery(Input):
    moduleId: str = Field(default="", max_length=120)
    section: Literal["all", "overview", "config", "output", "troubleshooting", "example"] = "all"
    query: str = Field(default="", max_length=200)


class MetadataRequest(Preview):
    """Natural-language scene already normalized into typed map metadata."""

    purpose: str = Field(default="", max_length=2000)


def create_metadata(project, request):
    data = project.snapshot()
    scene, warnings = normalize_scene(request)
    scene["source"] = "initial"
    revision = "meta-" + version()
    update = {
        **data,
        "scenarioId": None,
        "scenarioPath": None,
        "sceneRef": revision,
        "initialSceneRef": revision,
        "scene": scene,
        "stage": "generate",
        "title": request.title,
    }
    if scene.get("missionGoal"):
        update["missionGoal"] = scene["missionGoal"]
    if scene.get("successCriteria"):
        update["successCriteria"] = scene["successCriteria"]
    project.save(update)
    return dict(
        ok=True,
        persisted=True,
        metadataId=revision,
        sceneRef=revision,
        scene=scene,
        warnings=warnings,
        next="planning",
    )


def update_metadata(project, request: ScenePatch):
    data = project.snapshot()
    if not data.get("sceneRef") or not data.get("scene"):
        raise ValueError("请先创建初始场景元数据，再进行增量修改")
    parent_ref = data["sceneRef"]
    scene, warnings = apply_scene_patch(data["scene"], request, parent_ref=parent_ref)
    revision = "meta-" + version()
    update = {
        **data,
        "scenarioId": None,
        "scenarioPath": None,
        "sceneRef": revision,
        "scene": scene,
        "title": scene.get("title") or data.get("title") or "AFSIM 工程",
    }
    if scene.get("missionGoal"):
        update["missionGoal"] = scene["missionGoal"]
    if scene.get("successCriteria") is not None:
        update["successCriteria"] = scene["successCriteria"]
    project.save(update)
    return dict(
        ok=True,
        persisted=True,
        metadataId=revision,
        sceneRef=revision,
        parentSceneRef=parent_ref,
        changeSummary=request.changeSummary,
        scene=scene,
        warnings=warnings,
    )


def get_project_state(project, _request=None):
    data = project.snapshot()
    scene = data.get("scene") or {}
    iterations = data.get("iterations") or []
    runs = data.get("runs") or []
    latest_iter = iterations[0] if iterations else None
    latest_run = runs[0] if runs else None
    return dict(
        ok=True,
        projectId=data["projectId"],
        title=data.get("title", ""),
        stage=data.get("stage", "generate"),
        missionGoal=data.get("missionGoal") or scene.get("missionGoal", ""),
        successCriteria=data.get("successCriteria") or scene.get("successCriteria", []),
        analysisRequirements=scene.get("analysisRequirements") or [],
        currentRound=len(iterations),
        currentStrategy=data.get("currentStrategy") or (data.get("plan") or {}).get("strategy", ""),
        sceneRef=data.get("sceneRef"),
        initialSceneRef=data.get("initialSceneRef"),
        planPath=data.get("planPath"),
        planSceneRef=data.get("planSceneRef"),
        scenarioId=data.get("scenarioId"),
        scenarioPath=data.get("scenarioPath"),
        platformCount=len(scene.get("platforms", [])),
        areaCount=len(scene.get("areas", [])),
        latestRun=(
            dict(
                runId=latest_run["runId"],
                scenarioId=latest_run.get("scenarioId"),
                status=latest_run.get("status"),
                exitCode=latest_run.get("exitCode"),
                durationMs=latest_run.get("durationMs"),
                error=latest_run.get("error"),
            )
            if latest_run
            else None
        ),
        latestAnalysis=(
            dict(
                round=latest_iter["round"],
                strategy=latest_iter.get("strategy", ""),
                verdict=latest_iter.get("verdict"),
                analysisSummary=latest_iter.get("analysisSummary"),
                failureReason=latest_iter.get("failureReason"),
                advice=latest_iter.get("advice"),
                shouldIterate=latest_iter.get("shouldIterate"),
            )
            if latest_iter
            else None
        ),
    )


def save_plan(project, request):
    data = project.snapshot()
    if not data.get("sceneRef") or not data.get("scene"):
        raise ValueError("请先创建场景元数据，再开始规划")
    base_scene_ref = data["sceneRef"]
    scene_ref = base_scene_ref
    scene = data["scene"]
    scene_warnings = []
    if request.sceneUpdates is not None:
        patch = request.sceneUpdates.model_copy(update={"source": "plan"})
        scene, scene_warnings = apply_scene_patch(scene, patch, parent_ref=base_scene_ref)
        scene_ref = "meta-" + version()
    plan = request.model_dump(exclude_unset=True, exclude={"sceneUpdates"})
    for optional_key in ("strategy", "revisionNotes"):
        if plan.get(optional_key) == "":
            plan.pop(optional_key, None)
    strategy = request.strategy.strip() if request.strategy else request.title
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
    ]
    if request.revisionNotes:
        lines.extend(["## 本轮调整说明", "", request.revisionNotes, ""])
    lines.append("## 任务")
    for i, task in enumerate(plan["tasks"], 1):
        title = task.get("name") or task.get("goal") or f"任务 {i}"
        if task.get("phase"):
            title += f"（{task['phase']}）"
        lines.extend(["", f"### {i}. {title}"])
        lines.extend(f"- {k}: {v}" for k, v in task.items() if v and k not in ("name", "goal", "phase"))
    write_json(dest / "plan.json", plan)
    (dest / "plan.md").write_text("\n".join(lines) + "\n", "utf8")
    meta = dict(
        projectId=project.thread,
        createdAt=now(),
        sceneRef=scene_ref,
        baseSceneRef=base_scene_ref,
    )
    write_json(dest / "meta.json", meta)
    result = dict(projectId=project.thread, plan=plan, planPath=project.relative(dest))
    updated_data = {
        **data,
        **result,
        "sceneRef": scene_ref,
        "scene": scene,
        "currentStrategy": strategy,
        "title": request.title,
        "stage": "plan",
    }
    if scene_ref != base_scene_ref:
        updated_data["scenarioId"] = None
        updated_data["scenarioPath"] = None
    project.save(updated_data, pin_scene=True)
    return dict(
        ok=True,
        **result,
        sceneRef=scene_ref,
        baseSceneRef=base_scene_ref,
        sceneUpdated=scene_ref != base_scene_ref,
        sceneWarnings=scene_warnings,
        files=["plan.json", "plan.md", "meta.json"],
        **project.export(dest),
    )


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
    "createMetadata": (
        MetadataRequest,
        "Create the authoritative initial scene metadata first. Updates the map and does not write WSF or run AFSIM.",
        create_metadata,
    ),
    "updateMetadata": (
        ScenePatch,
        "Incrementally update authoritative scene metadata (platforms, routes, engagements, areas, missionGoal) as a new immutable version.",
        update_metadata,
    ),
    "getProjectState": (
        ProjectStateQuery,
        "Read the authoritative project overview: missionGoal, stage, currentRound, currentStrategy, sceneRef, planPath, scenarioId, latest run and analysis.",
        get_project_state,
    ),
    "previewScenario": (
        Preview,
        "Validate a scenario in memory only.",
        render,
    ),
    "runScenario": (Run, "Run an exact generated scenario in AFSIM mission.exe.", simulate),
    "analyzeRun": (Analysis, "Assess a completed simulation against its plan using rule-based checks.", analyze),
    "addBlueForce": (Entry, "Save a platform in the user's private knowledge base.", knowledge),
    "searchBlueForce": (Search, "Find previously saved platforms.", knowledge),
    "readSkill": (
        Skill,
        "Read afsim-skill for AFSIM syntax, templates and diagnosis.",
        lambda p, r: read_skill_file("SKILL.md", max_lines=220)["content"],
    ),
    "readModule": (
        ModuleQuery,
        "List/search installed custom AFSIM modules (when moduleId is empty) or read one module's guide, schema, and examples.",
        lambda p, r: read_module_entry(r.moduleId, r.section, r.query, settings=p.settings),
    ),
}


def bind_tools(project):
    lock = asyncio.Lock()

    def build(name, schema, description, operation):
        async def call(**kwargs):
            request = schema(**kwargs)
            async with lock:
                try:
                    if name == "runScenario":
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
