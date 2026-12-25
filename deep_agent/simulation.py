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

from .scenario import Input, classify, coordinate, validate_route
from .sampling import LESSON, sampling_result, verify_lesson
from .storage import copy_tree, dump, now, scoped, validate_id, version, write_json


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


def parse_events(lines):
    counts = Counter()
    events, duration = [], 0
    for line in lines:
        match = re.match(r"^\s*(\d+(?:\.\d+)?)\s+([A-Za-z_]\w*)(?:\s+.*)?$", line)
        if not match:
            continue
        t, name = float(match[1]), match[2]
        duration = max(duration, t)
        counts[name] += 1
        if len(events) == 200 or not (
            name
            in ("SENSOR_TRACK_INITIATED", "PLATFORM_ADDED", "PLATFORM_DELETED", "SIMULATION_STARTING")
            or name.startswith("WEAPON_")
        ):
            continue
        event = dict(time=t, type=name, raw=line.strip())
        if name == "SENSOR_TRACK_INITIATED":
            event.update(zip(("tracker", "target"), line.split()[2:4]))
        events.append(event)
    return dict(
        events=events,
        summary=dict(
            totalEvents=counts.total(),
            byType=dict(counts),
            detections=counts["SENSOR_TRACK_INITIATED"],
            weaponEvents=sum(n for k, n in counts.items() if "WEAPON" in k),
            simulationDuration=duration,
            platformsLost=0,
            truncated=counts.total() > 200,
        ),
    )


def configured(value):
    value = re.sub(r"^/mnt/([a-zA-Z])/", r"\1:/", value)
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("AFSIM 程序和中转目录必须使用绝对路径")
    return path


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


async def simulate(project, request, progress):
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
    check = get("AFSIM_SCENARIO_CHECK_EXE")
    if check:
        check = str(configured(check))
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
    code, error, prefix = None, None, ""
    try:
        if check:
            prefix = "scenario-check."
            progress("正在校验想定")
            manifest["checkCommand"] = [check, entry]
            if await execute(manifest["checkCommand"], folder, prefix, 60):
                raise ValueError("想定校验失败，请查看校验日志")
        prefix = ""
        progress("正在运行 AFSIM")
        code = await execute(command, folder, prefix, 300)
        status = "succeeded" if code == 0 else "failed"
        if code:
            error = f"mission.exe exited with code {code}"
    except asyncio.CancelledError:
        status, error = "cancelled", "已取消运行"
    except TimeoutError:
        status, error = "timed_out", "运行超时"
    except (ValueError, OSError) as exc:
        status, error = "failed", str(exc)
    output = folder / (prefix + "stdout.log")
    events = folder / "events.evt"
    source = events if events.is_file() else output
    with source.open(encoding="utf8", errors="replace") as lines:
        analysis = parse_events(lines)
    with output.open(encoding="utf8", errors="replace") as log:
        program = re.search(r"WSF Version:\s*([\d.]+)", log.read(65536))
        if schedule and status == "succeeded":
            log.seek(0)
            analysis["sampling"] = sampling_result(schedule, log)
    duration = int((time.monotonic() - started) * 1000)
    record.update(
        status=status,
        progress=error or status,
        exitCode=code,
        durationMs=duration,
        afsimVersion=program[1] if program else None,
        summary=analysis,
        error=error,
        stdoutPath=relative + "/" + output.name,
        stderrPath=relative + "/" + prefix + "stderr.log",
    )
    write_json(
        folder / "manifest.json",
        dict(**manifest, **record, analysis=analysis, timedOut=status == "timed_out", finishedAt=now()),
    )
    copy_tree(folder, dest)
    record.update(project.export(dest))
    iteration = dict(
        round=len(data["iterations"]) + 1,
        strategy=request.strategy or f"Run {len(data['iterations']) + 1}",
        plan=plan,
        runId=record["runId"],
        status=status,
        exitCode=code,
        durationMs=duration,
        summary=analysis["summary"],
        failureReason=error,
        objectives=[analysis["sampling"]] if "sampling" in analysis else None,
        createdAt=manifest["startedAt"],
    )
    data["runs"].insert(0, record)
    data["iterations"].insert(0, iteration)
    data["stage"] = "analyze"
    project.save(data)
    if status == "cancelled":
        raise asyncio.CancelledError()
    return record
