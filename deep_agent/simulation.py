"""Deterministic four-file WSF project, local process lifecycle and audit record."""

import asyncio
import hashlib
import json
import math
import os
import re
import subprocess
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

from pydantic import Field

from .authoring import PREFIX, eligibility, load_sources
from .module_registry import collect_run_results, troubleshooting_for_error

from .scenario import Input, classify, coordinate, validate_route
from .sampling import LESSON, sampling_result, verify_lesson
from .storage import configured, copy_tree, dump, now, scoped, validate_id, version, write_json


class Run(Input):
    scenarioId: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    endTimeSeconds: int | None = Field(None, ge=1, le=86400, description="Omit to use the saved WSF duration.")
    strategy: str = ""


def render_wsf(platforms, duration):
    if not platforms:
        raise ValueError("想定中没有平台")
    movers = {"ship": "WSF_SURFACE_MOVER", "ground": "WSF_GROUND_MOVER", "air": "WSF_AIR_MOVER"}
    types, deployment = {}, []
    for index, p in enumerate(platforms, 1):
        side = p["side"] if p["side"] in ("red", "blue", "white") else "red"
        kind = p.get("archetype") or classify(p["name"])
        if kind not in movers:
            kind = "air"
        key = f"{side}_{kind}".upper() + "_TYPE"
        types[key] = "\n".join(
            [
                f"platform_type {key} WSF_PLATFORM",
                f"   side {side}",
                f"   mover {movers[kind]}",
                "      maximum_radial_acceleration 150 g",
                "      maximum_linear_acceleration 150 g",
                "   end_mover",
                "   sensor find WSF_GEOMETRIC_SENSOR",
                "      ignore_same_side",
                "      frame_time 10 sec",
                "      reports_location",
                "      on",
                "      track_quality 0.5",
                "   end_sensor",
                "end_platform_type",
                "",
            ]
        )
        name = " ".join(p["name"].splitlines())
        deployment.extend([f"# {name}", f"platform {side}_{kind}_{index} {key}", f"   side {side}"])
        points = [] if p.get("stationary") else p.get("track", [])
        if points or p.get("stationary") is False:
            validate_route(name, points)
            speed = max(1, math.floor((p.get("speed") or 60) * 1.94384 + 0.5))
            deployment.append("   route")
            for v in points:
                deployment.extend(
                    [
                        f"      position {coordinate(v)} altitude {math.floor(v.get('alt_m', 0) + 0.5)} m msl",
                        f"         speed {speed} kts",
                    ]
                )
            deployment.append("   end_route")
        else:
            deployment.append(
                f"   position {coordinate(p)} altitude {math.floor(p['alt_m'] + 0.5)} m msl"
            )
        deployment.extend(["end_platform", ""])
    modules = {
        "platforms/types.txt": "\n".join(types.values()),
        "scenario/deployment.txt": "\n".join(deployment),
        "config/run.txt": f"random_seed 1\nevent_output\n   file events.evt\n   enable all\nend_event_output\nend_time {duration} sec\n",
    }
    return {
        "scenario.txt": "# AFSIM project entry\n" + "".join(f"include_once {k}\n" for k in modules),
        **modules,
    }


_KEY_EVENTS = {
    "SIMULATION_STARTING",
    "SIMULATION_COMPLETE",
    "PLATFORM_ADDED",
    "PLATFORM_DELETED",
    "PLATFORM_KILLED",
    "PLATFORM_BROKEN",
    "SENSOR_TRACK_INITIATED",
    "SENSOR_TRACK_DROPPED",
    "WEAPON_FIRED",
    "WEAPON_HIT",
    "WEAPON_MISSED",
    "WEAPON_TERMINATED",
    "COMMENT",
}


def parse_events(lines):
    counts = Counter()
    events, duration = [], 0.0
    lost_platforms = set()
    completed = False
    for line in lines:
        match = re.match(r"^\s*(\d+(?:\.\d+)?)\s+([A-Za-z_]\w*)(?:\s+.*)?$", line)
        if not match:
            continue
        t, name = float(match[1]), match[2]
        duration = max(duration, t)
        counts[name] += 1
        parts = line.split()
        if name == "SIMULATION_COMPLETE":
            completed = True
        elif name in ("PLATFORM_KILLED", "PLATFORM_BROKEN") or (
            name == "PLATFORM_DELETED" and t > 0 and not completed
        ):
            if len(parts) > 2:
                lost_platforms.add(parts[2])
        if len(events) >= 300 or not (name in _KEY_EVENTS or name.startswith("WEAPON_")):
            continue
        event = dict(time=t, type=name, raw=line.strip())
        if name in ("SENSOR_TRACK_INITIATED", "SENSOR_TRACK_DROPPED") and len(parts) >= 4:
            event["tracker"], event["target"] = parts[2], parts[3]
        elif name in ("PLATFORM_ADDED", "PLATFORM_DELETED", "PLATFORM_KILLED", "PLATFORM_BROKEN") and len(parts) >= 3:
            event["platform"] = parts[2]
        elif name.startswith("WEAPON_") and len(parts) >= 3:
            event["weapon"] = parts[2]
            if len(parts) >= 4:
                event["target"] = parts[3]
        events.append(event)
    weapon_events = sum(n for k, n in counts.items() if "WEAPON" in k)
    return dict(
        events=events,
        summary=dict(
            totalEvents=counts.total(),
            byType=dict(counts),
            detections=counts["SENSOR_TRACK_INITIATED"],
            tracksDropped=counts["SENSOR_TRACK_DROPPED"],
            weaponFired=counts["WEAPON_FIRED"],
            weaponHits=counts["WEAPON_HIT"],
            weaponMisses=counts["WEAPON_MISSED"],
            weaponEvents=weapon_events,
            platformsAdded=counts["PLATFORM_ADDED"],
            platformsLost=len(lost_platforms) or (counts["PLATFORM_KILLED"] + counts["PLATFORM_BROKEN"]),
            lostPlatforms=sorted(lost_platforms),
            simulationDuration=duration,
            truncated=counts.total() > 300,
        ),
    )


def read_run_log(project, run_id: str, stream: str = "stdout", query: str = "", offset: int = 0, limit: int = 120):
    """Read a bounded slice of stdout, stderr or events.evt for a recorded run in this project."""
    data = project.snapshot()
    run = next((r for r in data.get("runs", []) if r.get("runId") == run_id), None)
    if not run:
        raise ValueError("未找到指定的运行记录")
    if stream == "stdout":
        rel = run.get("stdoutPath")
    elif stream == "stderr":
        rel = run.get("stderrPath")
    elif stream == "events":
        entry = run.get("projectEntryPath")
        rel = str(Path(entry).parent.as_posix() + "/events.evt") if entry else None
    else:
        raise ValueError("仅支持读取 stdout、stderr 或 events 日志")
    if not rel:
        return {"ok": True, "available": False, "stream": stream, "lines": [], "totalLines": 0}
    target = scoped(project.workspace, *rel.split("/"))
    if not target.is_file():
        return {"ok": True, "available": False, "stream": stream, "path": rel, "lines": [], "totalLines": 0}
    text = target.read_bytes()[: 2 * 1024 * 1024].decode("utf8", errors="replace")
    all_lines = text.splitlines()
    needle = query.strip().casefold()
    if needle:
        matched = [f"{i}: {line[:300]}" for i, line in enumerate(all_lines, 1) if needle in line.casefold()]
    else:
        matched = [f"{i}: {line[:300]}" for i, line in enumerate(all_lines, 1)]
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), 200))
    return {
        "ok": True,
        "available": True,
        "stream": stream,
        "path": rel,
        "totalLines": len(all_lines),
        "matchedLines": len(matched),
        "offset": offset,
        "lines": matched[offset : offset + limit],
    }


async def execute(command, folder, prefix, timeout):
    with (
        (folder / (prefix + "stdout.log")).open("wb") as out,
        (folder / (prefix + "stderr.log")).open("wb") as err,
    ):
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=folder,
            stdout=out,
            stderr=err,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        try:
            return await asyncio.wait_for(process.wait(), timeout)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


def extract_error_detail(text: str, limit: int = 1000) -> str:
    """Pull concise FATAL/ERROR diagnostic lines and file/line context from AFSIM logs."""
    lines = text.splitlines()
    snippets: list[str] = []
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        if "ERROR:" in line or "FATAL:" in line:
            block = [line.strip()]
            for extra in lines[idx + 1 : idx + 3]:
                stripped = extra.strip()
                if stripped:
                    block.append(stripped)
            snippets.append(" | ".join(block))
            idx += 3
            if len(snippets) >= 3:
                break
            continue
        idx += 1
    if not snippets:
        return ""
    return "\n".join(snippets)[:limit]


def commit_iteration(
    project,
    record,
    *,
    strategy="",
    plan=None,
    plan_path=None,
    scene_ref=None,
    attempts=1,
):
    """Record one strategy iteration pointing at the final run of that strategy."""
    data = project.snapshot()
    active_plan = plan if plan is not None else data.get("plan")
    active_plan_path = plan_path if plan_path is not None else record.get("planPath") or data.get("planPath")
    analysis = record.get("summary") or {}
    summary = analysis.get("summary") if isinstance(analysis, dict) and isinstance(analysis.get("summary"), dict) else analysis
    iteration = dict(
        round=len(data["iterations"]) + 1,
        strategy=strategy
        or (active_plan or {}).get("strategy")
        or (active_plan or {}).get("title")
        or f"Round {len(data['iterations']) + 1}",
        plan=active_plan,
        planPath=active_plan_path,
        scenarioId=record.get("scenarioId"),
        sceneRef=scene_ref or data.get("sceneRef"),
        runId=record["runId"],
        status=record.get("status"),
        exitCode=record.get("exitCode"),
        durationMs=record.get("durationMs"),
        summary=summary,
        failureReason=record.get("error"),
        objectives=[analysis["sampling"]] if isinstance(analysis, dict) and "sampling" in analysis else None,
        attempts=max(1, int(attempts)),
        createdAt=record.get("startedAt") or now(),
    )
    data["iterations"].insert(0, iteration)
    data["currentRound"] = iteration["round"]
    data["currentStrategy"] = iteration["strategy"]
    data["stage"] = "analyze"
    project.save(data)
    return iteration


async def simulate(project, request, progress, *, record_iteration=True):
    data = project.snapshot()
    ident = validate_id(request.scenarioId)
    scene = project.file("scenarios", ident, "afsim-scene.json")
    saved = json.loads(scene.read_text("utf8"))
    schedule = None
    duration_seconds = request.endTimeSeconds or 7200
    plan_path, plan = data.get("planPath"), data["plan"]
    if ident.startswith(PREFIX):
        files = load_sources(project, ident)
        duration_seconds, reason = eligibility(files)
        if not duration_seconds:
            raise ValueError(reason)
        if request.endTimeSeconds is not None and request.endTimeSeconds != duration_seconds:
            raise ValueError("请使用 WSF 源码中保存的时长，变更时请另存新版本")
    elif saved.get("lesson") == LESSON or project.file("scenarios", ident, "sampling.json").exists():
        schedule, files, plan_path, plan = verify_lesson(project, ident)
        duration_seconds = schedule["durationSeconds"]
        if request.endTimeSeconds is not None and request.endTimeSeconds != duration_seconds:
            raise ValueError("请使用本次实验保存的仿真时长")
    else:
        files = render_wsf(saved["platforms"], duration_seconds)
    get = project.settings.get
    if not get("AFSIM_MISSION_EXE"):
        raise ValueError("请先设置 AFSIM_MISSION_EXE")
    mission = configured(get("AFSIM_MISSION_EXE"))
    if mission.suffix.lower() != ".exe" or not mission.is_file():
        raise ValueError("请检查 AFSIM_MISSION_EXE 的 .exe 路径")
    stage = configured(get("AFSIM_WINDOWS_RUN_DIR", str(Path(mission.anchor) / "b4run-afsim-runs")))
    if stage.resolve().is_relative_to(project.workspace):
        raise ValueError("中转目录必须位于工作区之外")
    dest = project.file("scenarios", ident, "runs", version())
    relative = project.relative(dest)
    folder = scoped(stage.resolve(), *relative.split("/"))
    folder.mkdir(parents=True)
    for name, text in files.items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(text.encode())
    entry = str(folder / "scenario.txt")
    command = [str(mission), "-es", entry]
    started = time.monotonic()
    record = dict(
        runId=str(uuid4()),
        projectId=project.thread,
        scenarioId=ident,
        status="running",
        projectEntryPath=relative + "/scenario.txt",
        inputFiles=list(files),
        planPath=plan_path,
    )
    manifest = dict(
        scenarioPath=project.relative(scene.parent),
        runPath=relative,
        command=command,
        execDir=str(folder),
        inputSha256=hashlib.sha256(dump(files).encode()).hexdigest(),
        endTimeSeconds=duration_seconds,
        startedAt=now(),
    )
    write_json(folder / "manifest.json", {**manifest, **record})
    code, error = None, None
    try:
        progress("正在运行 AFSIM（含语法检查与执行）")
        code = await execute(command, folder, "", 300)
        status = "succeeded" if code == 0 else "failed"
        if code:
            error = f"mission.exe exited with code {code}"
    except asyncio.CancelledError:
        status, error = "cancelled", "已取消运行"
    except TimeoutError:
        status, error = "timed_out", "运行超时"
    except (ValueError, OSError) as exc:
        status, error = "failed", str(exc)
    output = folder / "stdout.log"
    events = folder / "events.evt"
    source = events if events.is_file() else output
    with source.open(encoding="utf8", errors="replace") as lines:
        analysis = parse_events(lines)
    with output.open(encoding="utf8", errors="replace") as log:
        program = re.search(r"WSF Version:\s*([\d.]+)", log.read(65536))
        if schedule and status == "succeeded":
            log.seek(0)
            analysis["sampling"] = sampling_result(schedule, log)
    if status == "succeeded":
        progress("正在校验自定义模块结果")
        try:
            module_records, summary_updates, record_fields = collect_run_results(
                files, saved, folder, relative, settings=project.settings
            )
        except (ValueError, OSError) as exc:
            status, error = "failed", str(exc)
        else:
            if summary_updates:
                for key, val in summary_updates.items():
                    analysis[key] = val
                    analysis["summary"][key] = val
            if record_fields:
                record.update(record_fields)
            if module_records:
                record["modules"] = module_records
    if status != "succeeded":
        diag_parts = [error or ""]
        for log_name in ("stderr.log", "stdout.log"):
            log_path = folder / log_name
            if log_path.is_file():
                try:
                    raw = log_path.read_bytes()
                    diag_parts.append(raw[-8192:].decode("utf8", errors="replace"))
                except OSError:
                    pass
        hints = troubleshooting_for_error("\n".join(diag_parts), settings=project.settings)
        if hints:
            record["moduleHints"] = hints
        detail = extract_error_detail("\n".join(diag_parts))
        if detail:
            record["errorDetail"] = detail
            if error and error.startswith("mission.exe exited with code"):
                first_line = detail.splitlines()[0][:240]
                error = f"{error}: {first_line}"
    duration = int((time.monotonic() - started) * 1000)
    record.update(
        status=status,
        progress=error or status,
        exitCode=code,
        durationMs=duration,
        afsimVersion=program[1] if program else None,
        summary=analysis,
        error=error,
        stdoutPath=relative + "/stdout.log",
        stderrPath=relative + "/stderr.log",
    )
    write_json(
        folder / "manifest.json",
        dict(**manifest, **record, analysis=analysis, timedOut=status == "timed_out", finishedAt=now()),
    )
    copy_tree(folder, dest)
    record.update(project.export(dest))
    data["runs"].insert(0, record)
    if record_iteration:
        project.save(data)
        commit_iteration(
            project,
            record,
            strategy=request.strategy,
            plan=plan,
            plan_path=plan_path,
            scene_ref=saved.get("sceneRef") or data.get("sceneRef"),
            attempts=1,
        )
    else:
        data["stage"] = "run"
        project.save(data)
    if status == "cancelled":
        raise asyncio.CancelledError()
    return record
