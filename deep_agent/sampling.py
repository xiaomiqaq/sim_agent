"""Neutral sampling-clock exercise. No caller-provided script, command or output path."""

import asyncio
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from .planner_mcp import SamplingRequest, Schedule, query
from .storage import dump, now, version, write_json

LESSON = "sampling-clock-v1"


class LessonRequest(SamplingRequest):
    save: bool = False


def verify_lesson(project, ident):
    """Check the materialized inputs against the persisted display metadata."""
    metadata = project.scene_view(ident)
    if metadata.get("lesson") != LESSON:
        raise ValueError("采样实验元数据不匹配")
    schedule = metadata["sampling"]
    files = files_for(schedule)
    for name, content in files.items():
        stored = project.file("scenarios", ident, *name.split("/"))
        if stored.read_bytes() != content.encode("utf8"):
            raise ValueError("采样工程文件与保存的版本不一致")
    plan_dir = project.file("plans", ident)
    plan = json.loads(project.file("plans", ident, "plan.json").read_text("utf8"))
    return schedule, files, project.relative(plan_dir), plan


def sampling_result(schedule, lines):
    interval = schedule["intervalSeconds"]
    expected = list(range(interval, schedule["durationSeconds"], interval))
    observed = []
    for line in lines:
        match = re.fullmatch(r"\s*STUDY_SAMPLE\s+(\d+(?:\.\d+)?)\s*", line)
        if match:
            observed.append(float(match[1]))
            if len(observed) > len(expected):
                break
    return {
        "goal": f"定时采样 {len(expected)} 次",
        "status": "met" if observed == expected else "not_met" if observed else "unknown",
        "detail": f"预计时刻 {expected} 秒，日志记录 {observed} 秒"
        if observed
        else "输出日志缺少采样记录，需复核。",
    }


def files_for(schedule):
    request = SamplingRequest(
        durationSeconds=schedule["durationSeconds"], sampleCount=schedule["sampleCount"]
    )
    interval = Schedule(intervalSeconds=schedule["intervalSeconds"]).intervalSeconds
    if (request.durationSeconds - 1) // interval != request.sampleCount:
        raise ValueError("采样计划与时长不一致")
    return {
        "scenario.txt": (
            "# Sampling clock exercise\n"
            "include_once platforms/station.txt\n"
            "include_once scenario/site.txt\n"
            "include_once config/time.txt\n"
        ),
        "platforms/station.txt": f"""platform_type STUDY_STATION WSF_PLATFORM
   processor clock WSF_SCRIPT_PROCESSOR
      update_interval {interval} sec
      on_update
         if (TIME_NOW > 0 && TIME_NOW < {request.durationSeconds})
         {{
            writeln("STUDY_SAMPLE ", TIME_NOW);
         }}
      end_on_update
   end_processor
end_platform_type
""",
        "scenario/site.txt": """platform sample_station STUDY_STATION
   side white
   position 00:00:00n 00:00:00e
end_platform
""",
        "config/time.txt": f"""random_seed 1
event_output
   file events.evt
   enable all
end_event_output
end_time {request.durationSeconds} sec
""",
    }


def write_inputs(folder, files):
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf8"))


async def check_inputs(exe, folder):
    if not exe:
        return {"status": "not_configured"}
    path = Path(exe)
    if not path.is_absolute() or path.name.lower() != "scenario_check.exe" or not path.is_file():
        raise ValueError("AFSIM_SCENARIO_CHECK_EXE 必须指向 scenario_check.exe")
    process = await asyncio.create_subprocess_exec(
        str(path),
        str(folder / "scenario.txt"),
        cwd=folder,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(), 30)
    except TimeoutError as exc:
        raise ValueError("想定校验超过 30 秒，未保存工程") from exc
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    return {
        "status": "passed" if process.returncode == 0 else "failed",
        "exitCode": process.returncode,
        "log": output.decode("utf8", errors="replace").replace(str(folder), ".")[-2000:],
    }


async def create_lesson(project, request):
    settings = project.settings
    params = SamplingRequest(durationSeconds=request.durationSeconds, sampleCount=request.sampleCount)
    schedule = await query(settings, params)
    if not schedule.get("ok"):
        return schedule
    files = files_for(schedule)
    digest = hashlib.sha256(dump(files).encode()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="sampling-") as tmp:
        folder = Path(tmp)
        write_inputs(folder, files)
        check = await check_inputs(settings.get("AFSIM_SCENARIO_CHECK_EXE"), folder)
    scene = {
        "title": "定时采样实验",
        "lesson": LESSON,
        "sampling": schedule,
        "platforms": [
            {
                "name": "sample_station",
                "type": "STUDY_STATION",
                "stationary": True,
                "side": "white",
                "lat": 0,
                "lon": 0,
                "alt_m": 0,
                "track": [],
            }
        ],
        "areas": [],
    }
    result = {
        "ok": check["status"] != "failed",
        "persisted": False,
        "schedule": schedule,
        "scene": scene,
        "files": list(files),
        "check": check,
        "inputSha256": digest,
    }
    if not result["ok"]:
        result["error"] = "AFSIM 场景校验失败，请查看 check.log"
    if not request.save or not result["ok"]:
        return result
    snapshot = project.snapshot()
    ident = version()
    dest = project.file("scenarios", ident)
    plan_dir = project.file("plans", ident)
    dest.mkdir(parents=True)
    plan_dir.mkdir(parents=True)
    write_inputs(dest, files)
    write_json(dest / "afsim-scene.json", scene)
    write_json(dest / "sampling.json", {"schedule": schedule, "check": check, "inputSha256": digest})
    title = scene["title"]
    goal = f"在 {request.durationSeconds} 秒内记录 {request.sampleCount} 次采样"
    constraint = f"每 {schedule['intervalSeconds']} 秒一次，排除起点和终点"
    plan = {
        "title": title,
        "intent": goal,
        "constraints": constraint,
        "tasks": [{"name": "定时采样", "goal": goal}],
    }
    write_json(plan_dir / "plan.json", plan)
    (plan_dir / "plan.md").write_text(f"# {title}\n\n{goal}\n\n{constraint}\n", "utf8")
    write_json(
        plan_dir / "meta.json", {"projectId": project.thread, "createdAt": now(), "scenarioId": ident}
    )
    paths = {
        "scenarioId": ident,
        "scenarioPath": project.relative(dest),
        "planPath": project.relative(plan_dir),
    }
    project.save(
        {**snapshot, **paths, "title": title, "stage": "plan", "scene": scene, "plan": plan},
        pin_scene=True,
    )
    return {
        **result,
        **paths,
        "persisted": True,
        **project.export(dest),
        "planExport": project.export(plan_dir),
    }


if __name__ == "__main__":
    import argparse

    from .storage import Project, Settings

    parser = argparse.ArgumentParser(description="生成独立的定时采样工程，不执行仿真")
    parser.add_argument("--seconds", type=int, default=61)
    parser.add_argument("--count", type=int, default=6)
    parser.add_argument("--save", action="store_true")
    options = parser.parse_args()
    try:
        settings = Settings.load()
        lesson = Project(settings, "local", "sampling-clock-study")
        config = LessonRequest(
            durationSeconds=options.seconds, sampleCount=options.count, save=options.save
        )
        result = asyncio.run(create_lesson(lesson, config))
        if result.get("persisted"):
            result["entry"] = str(lesson.file("scenarios", result["scenarioId"], "scenario.txt"))
        print(dump(result))
        raise SystemExit(0 if result["ok"] else 1)
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + "\n")
