from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import settings
from ..database import connect

VENDOR = settings.app_root / "vendor" / "afsim-scenario-skill"
WSF_GENERATOR = VENDOR / "scripts" / "generate_wsf_scenario.py"
RESULT_PARSER = VENDOR / "scripts" / "parse_run_output.py"
active_runs: dict[str, "RunHandle"] = {}
project_locks: dict[str, asyncio.Lock] = {}


@dataclass
class RunHandle:
    task: asyncio.Task[None]
    owner_id: str
    project_id: str
    progress: str = "Queued"
    process: asyncio.subprocess.Process | None = None


def _project_row(project_id: str, owner_id: str) -> Any:
    with connect() as connection:
        row = connection.execute("SELECT * FROM projects WHERE project_id=? AND owner_id=?", (project_id, owner_id)).fetchone()
    if row is None:
        raise ValueError("project not found")
    return row


def _resolve_scenario(relative: str) -> Path:
    root = settings.data_root.resolve()
    path = (root / relative).resolve()
    if root not in path.parents:
        raise ValueError("scenario path is outside the application data directory")
    return path


def start_run(project_id: str, owner_id: str, end_time_seconds: int = 7200, strategy: str = "") -> dict[str, Any]:
    row = _project_row(project_id, owner_id)
    if not row["scenario_path"]:
        raise ValueError("this project has no generated scenario")
    if not settings.mission_exe or not settings.mission_exe.is_file():
        raise ValueError("AFSIM_MISSION_EXE is not configured or does not point to a file")
    if not WSF_GENERATOR.is_file() or not RESULT_PARSER.is_file():
        raise ValueError("required AFSIM support scripts are missing")
    lock = project_locks.setdefault(project_id, asyncio.Lock())
    if lock.locked():
        raise ValueError("a simulation is already running for this project")

    run_id = uuid.uuid4().hex
    scenario = _resolve_scenario(row["scenario_path"])
    if not (scenario / "models.xml").is_file() or not (scenario / "afsim-scene.json").is_file():
        raise ValueError("scenario project is incomplete (models.xml or afsim-scene.json missing)")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = scenario / "runs" / f"{stamp}-{run_id[:8]}"
    run_dir.mkdir(parents=True, exist_ok=False)
    manifest = {
        "runId": run_id,
        "projectId": project_id,
        "status": "queued",
        "scenarioPath": row["scenario_path"],
        "runPath": run_dir.relative_to(settings.data_root.resolve()).as_posix(),
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "endTimeSeconds": end_time_seconds,
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with connect() as connection:
        connection.execute(
            "INSERT INTO runs(run_id, project_id, scenario_path, command_json, input_sha256, status, progress_text, stdout_path, stderr_path) VALUES (?, ?, ?, ?, ?, 'queued', 'Queued', ?, ?)",
            (run_id, project_id, row["scenario_path"], "[]", _sha256(scenario / "models.xml"), (run_dir / "stdout.log").relative_to(settings.data_root.resolve()).as_posix(), (run_dir / "stderr.log").relative_to(settings.data_root.resolve()).as_posix()),
        )
    handle = RunHandle(task=asyncio.create_task(_execute(run_id, project_id, owner_id, scenario, run_dir, end_time_seconds, strategy, lock)), owner_id=owner_id, project_id=project_id)
    active_runs[run_id] = handle
    return {"runId": run_id, "projectId": project_id, "status": "queued", "progress": "Queued", "runPath": manifest["runPath"]}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def _copy_stream(stream: asyncio.StreamReader | None, path: Path) -> None:
    if stream is None:
        return
    with path.open("wb") as output:
        while chunk := await stream.read(64 * 1024):
            output.write(chunk)
            output.flush()


async def _launch(handle: RunHandle, args: list[str], cwd: Path, stdout_path: Path, stderr_path: Path, timeout: float) -> tuple[int | None, bool]:
    process = await asyncio.create_subprocess_exec(
        *args,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    handle.process = process
    out_task = asyncio.create_task(_copy_stream(process.stdout, stdout_path))
    err_task = asyncio.create_task(_copy_stream(process.stderr, stderr_path))
    try:
        try:
            await asyncio.wait_for(process.wait(), timeout=timeout)
            timed_out = False
        except TimeoutError:
            timed_out = True
            process.kill()
            await process.wait()
        await asyncio.gather(out_task, err_task)
        return process.returncode, timed_out
    except asyncio.CancelledError:
        if process.returncode is None:
            process.kill()
            await process.wait()
        await asyncio.gather(out_task, err_task, return_exceptions=True)
        raise
    finally:
        handle.process = None


async def _execute(run_id: str, project_id: str, owner_id: str, scenario: Path, run_dir: Path, end_time: int, strategy: str, lock: asyncio.Lock) -> None:
    handle = active_runs[run_id]
    async with lock:
        started = datetime.now(timezone.utc)
        manifest_path = run_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest.update({"status": "running", "startedAt": started.isoformat()})
        timed_out = False
        cancelled = False
        error = None
        analysis = None
        exit_code: int | None = None
        command: list[str] = []
        try:
            handle.progress = "Generating WSF input"
            _set_progress(run_id, "running", handle.progress)
            wsf_path = run_dir / "scenario.txt"
            generator = [sys.executable, str(WSF_GENERATOR), "--project", str(scenario), "--output", str(wsf_path), "--end-time", str(end_time)]
            gen_code, gen_timeout = await _launch(handle, generator, settings.app_root, run_dir / "generator.stdout.log", run_dir / "generator.stderr.log", 60)
            if gen_code != 0 or gen_timeout:
                raise RuntimeError("WSF scenario generation failed or timed out; see generator.stderr.log")

            handle.progress = "Running mission.exe"
            _set_progress(run_id, "running", handle.progress)
            command = [str(settings.mission_exe), "-es", str(wsf_path)]
            exit_code, timed_out = await _launch(handle, command, run_dir, run_dir / "stdout.log", run_dir / "stderr.log", 300)
            if timed_out:
                error = "simulation timed out after 300 seconds"
            elif exit_code != 0:
                error = f"mission.exe exited with code {exit_code}"

            if exit_code == 0:
                event_file = run_dir / "events.evt"
                if event_file.is_file():
                    handle.progress = "Parsing simulation events"
                    _set_progress(run_id, "running", handle.progress)
                    parser_args = [sys.executable, str(RESULT_PARSER), "--input", str(event_file), "--scene", str(scenario / "afsim-scene.json"), "--max-events", "200"]
                    parse_code, parse_timeout = await _launch(handle, parser_args, run_dir, run_dir / "parser.stdout.log", run_dir / "parser.stderr.log", 30)
                    if parse_code == 0 and not parse_timeout:
                        try:
                            analysis = json.loads((run_dir / "parser.stdout.log").read_text(encoding="utf-8"))
                            (run_dir / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                        except json.JSONDecodeError:
                            error = "simulation finished but output parser returned invalid JSON"
            status = "timed_out" if timed_out else "succeeded" if exit_code == 0 and not error else "failed"
        except asyncio.CancelledError:
            cancelled = True
            status = "cancelled"
            error = "run cancelled by user"
        except Exception as exc:  # recorded as a run error for the UI and audit trail
            status = "failed"
            error = str(exc)
        finally:
            finished = datetime.now(timezone.utc)
            duration_ms = int((finished - started).total_seconds() * 1000)
            version = None
            try:
                output_text = (run_dir / "stdout.log").read_text(encoding="utf-8", errors="replace")
                match = re.search(r"WSF Version:\s*([\d.]+)", output_text)
                version = match.group(1) if match else None
            except OSError:
                pass
            manifest.update({
                "status": status,
                "command": command,
                "exitCode": exit_code,
                "durationMs": duration_ms,
                "timedOut": timed_out,
                "cancelled": cancelled,
                "afsimVersion": version,
                "inputSha256": _sha256(scenario / "models.xml"),
                "error": error,
                "finishedAt": finished.isoformat(),
                "analysis": analysis,
            })
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            with connect() as connection:
                round_number = connection.execute("SELECT COALESCE(MAX(round_number),0)+1 FROM iterations WHERE project_id=?", (project_id,)).fetchone()[0]
                cursor = connection.execute(
                    "INSERT INTO iterations(project_id, round_number, strategy, run_id, exit_code, duration_ms, summary_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (project_id, round_number, strategy or f"Run {round_number}", run_id, exit_code, duration_ms, json.dumps(analysis.get("summary") if analysis else {}, ensure_ascii=False)),
                )
                connection.execute(
                    "UPDATE runs SET status=?, progress_text=?, exit_code=?, duration_ms=?, stdout_path=?, stderr_path=?, summary_json=?, afsim_version=?, finished_at=? WHERE run_id=? AND project_id=?",
                    (status, error or status, exit_code, duration_ms, (run_dir / "stdout.log").relative_to(settings.data_root.resolve()).as_posix(), (run_dir / "stderr.log").relative_to(settings.data_root.resolve()).as_posix(), json.dumps(analysis, ensure_ascii=False) if analysis else None, version, finished.isoformat(), run_id, project_id),
                )
                connection.execute("UPDATE projects SET stage='analyze', updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE project_id=? AND owner_id=?", (project_id, owner_id))
                manifest["iterationId"] = cursor.lastrowid
                manifest["round"] = round_number
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            active_runs.pop(run_id, None)


def _set_progress(run_id: str, status: str, progress: str) -> None:
    with connect() as connection:
        connection.execute("UPDATE runs SET status=?, progress_text=? WHERE run_id=?", (status, progress, run_id))


def get_run(run_id: str, project_id: str, owner_id: str) -> dict[str, Any]:
    _project_row(project_id, owner_id)
    with connect() as connection:
        row = connection.execute("SELECT * FROM runs WHERE run_id=? AND project_id=?", (run_id, project_id)).fetchone()
    if row is None:
        raise ValueError("run not found")
    return {
        "runId": row["run_id"], "projectId": row["project_id"], "status": row["status"],
        "progress": row["progress_text"], "exitCode": row["exit_code"], "durationMs": row["duration_ms"],
        "afsimVersion": row["afsim_version"], "summary": json.loads(row["summary_json"]) if row["summary_json"] else None,
        "stdoutPath": row["stdout_path"], "stderrPath": row["stderr_path"],
    }


def cancel_run(run_id: str, project_id: str, owner_id: str) -> dict[str, Any]:
    _project_row(project_id, owner_id)
    handle = active_runs.get(run_id)
    if handle is None or handle.project_id != project_id or handle.owner_id != owner_id:
        return get_run(run_id, project_id, owner_id)
    if handle.process is not None and handle.process.returncode is None:
        handle.process.kill()
    handle.task.cancel()
    return {"runId": run_id, "status": "cancelling"}
