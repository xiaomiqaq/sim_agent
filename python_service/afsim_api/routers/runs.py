from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..database import connect
from ..models import RunRequest
from ..security import require_internal_token
from ..services.runs import cancel_run, get_run, start_run
from .projects import validate_project_id

router = APIRouter(prefix="/api/v1/projects", tags=["runs"])


@router.post("/{project_id}/runs", status_code=202)
async def create_run(project_id: str, request: RunRequest, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    try:
        return start_run(project_id, owner_id, request.end_time_seconds, request.strategy)
    except ValueError as exc:
        raise HTTPException(status_code=409 if "already running" in str(exc) else 422, detail=str(exc)) from exc


@router.get("/{project_id}/runs")
def list_runs(project_id: str, owner_id: str = Depends(require_internal_token)) -> list[dict[str, Any]]:
    validate_project_id(project_id)
    try:
        with connect() as connection:
            owned = connection.execute("SELECT project_id FROM projects WHERE project_id=? AND owner_id=?", (project_id, owner_id)).fetchone()
            if owned is None:
                raise ValueError("project not found")
            rows = connection.execute("SELECT * FROM runs WHERE project_id=? ORDER BY rowid DESC", (project_id,)).fetchall()
        return [{"runId": row["run_id"], "status": row["status"], "progress": row["progress_text"], "exitCode": row["exit_code"], "durationMs": row["duration_ms"], "afsimVersion": row["afsim_version"], "summary": json.loads(row["summary_json"]) if row["summary_json"] else None} for row in rows]
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{project_id}/runs/{run_id}")
def read_run(project_id: str, run_id: str, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    try:
        return get_run(run_id, project_id, owner_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{project_id}/runs/{run_id}/cancel")
def stop_run(project_id: str, run_id: str, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    try:
        return cancel_run(run_id, project_id, owner_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{project_id}/runs/{run_id}/analyze")
def assess_run(project_id: str, run_id: str, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    with connect() as connection:
        project = connection.execute("SELECT plan_json FROM projects WHERE project_id=? AND owner_id=?", (project_id, owner_id)).fetchone()
        run = connection.execute("SELECT * FROM runs WHERE run_id=? AND project_id=?", (run_id, project_id)).fetchone()
        if project is None or run is None:
            raise HTTPException(status_code=404, detail="project or run not found")
        if run["status"] != "succeeded":
            raise HTTPException(status_code=409, detail="only a successful run can be analyzed")
        plan = json.loads(project["plan_json"]) if project["plan_json"] else {}
        analysis = json.loads(run["summary_json"]) if run["summary_json"] else {}
        summary = analysis.get("summary", {})
        tasks = plan.get("tasks", [])
        objectives = []
        for index, task in enumerate(tasks):
            name = str(task.get("name") or task.get("goal") or f"目标 {index + 1}")
            phase = str(task.get("phase") or "")
            if phase == "警戒" or "巡逻" in name:
                count = int(summary.get("detections", 0))
                objectives.append({"goal": name, "status": "met" if count > 0 else "not_met", "detail": f"检测到 {count} 个目标" if count else "无检测事件"})
            elif phase == "拦截" or "拦截" in name:
                count = int(summary.get("weaponEvents", 0))
                objectives.append({"goal": name, "status": "met" if count > 0 else "not_met", "detail": f"记录到 {count} 次武器事件" if count else "无武器事件"})
            else:
                objectives.append({"goal": name, "status": "unknown", "detail": "现有事件规则不能自动判定，需人工复核"})
        all_met = bool(objectives) and all(item["status"] == "met" for item in objectives)
        row = connection.execute("SELECT id, round_number FROM iterations WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=409, detail="run has no iteration record")
        connection.execute("UPDATE iterations SET objectives_json=? WHERE run_id=?", (json.dumps(objectives, ensure_ascii=False), run_id))
        connection.execute("UPDATE projects SET stage='analyze', updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE project_id=? AND owner_id=?", (project_id, owner_id))
    return {"ok": True, "projectId": project_id, "runId": run_id, "round": row["round_number"], "objectives": objectives, "allMet": all_met, "summary": summary}
