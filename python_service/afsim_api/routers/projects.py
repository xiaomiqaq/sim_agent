from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..database import connect
from ..models import ProjectPatch
from ..security import require_internal_token
router = APIRouter(prefix="/api/v1/projects", tags=["projects"])
PROJECT_ID = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


def validate_project_id(project_id: str) -> None:
    if not PROJECT_ID.fullmatch(project_id):
        raise HTTPException(status_code=400, detail="invalid project id")


def encode_project(row: Any) -> dict[str, Any]:
    return {
        "projectId": row["project_id"],
        "ownerId": row["owner_id"],
        "title": row["title"],
        "stage": row["stage"],
        "scene": json.loads(row["scene_json"]) if row["scene_json"] else None,
        "plan": json.loads(row["plan_json"]) if row["plan_json"] else None,
        "scenarioPath": row["scenario_path"],
        "planPath": row["plan_path"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


@router.get("")
def list_projects(owner_id: str = Depends(require_internal_token)) -> list[dict[str, Any]]:
    with connect() as connection:
        rows = connection.execute("SELECT * FROM projects WHERE owner_id=? ORDER BY updated_at DESC", (owner_id,)).fetchall()
    return [encode_project(row) for row in rows]


@router.get("/{project_id}")
def get_project(project_id: str, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    with connect() as connection:
        row = connection.execute("SELECT * FROM projects WHERE project_id=? AND owner_id=?", (project_id, owner_id)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="project not found")
    return encode_project(row)


@router.get("/{project_id}/iterations")
def list_iterations(project_id: str, owner_id: str = Depends(require_internal_token)) -> list[dict[str, Any]]:
    validate_project_id(project_id)
    with connect() as connection:
        owned = connection.execute("SELECT 1 FROM projects WHERE project_id=? AND owner_id=?", (project_id, owner_id)).fetchone()
        if owned is None:
            raise HTTPException(status_code=404, detail="project not found")
        rows = connection.execute("SELECT * FROM iterations WHERE project_id=? ORDER BY round_number DESC, id DESC", (project_id,)).fetchall()
    return [{
        "id": row["id"], "round": row["round_number"], "strategy": row["strategy"], "runId": row["run_id"],
        "exitCode": row["exit_code"], "durationMs": row["duration_ms"],
        "summary": json.loads(row["summary_json"]) if row["summary_json"] else None,
        "objectives": json.loads(row["objectives_json"]) if row["objectives_json"] else None,
        "createdAt": row["created_at"],
    } for row in rows]


@router.put("/{project_id}")
def save_project(project_id: str, patch: ProjectPatch, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    current = patch.model_dump(exclude_unset=True)
    with connect() as connection:
        existing = connection.execute("SELECT owner_id FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if existing is not None and existing["owner_id"] != owner_id:
            raise HTTPException(status_code=404, detail="project not found")
        connection.execute("INSERT OR IGNORE INTO projects(project_id, owner_id) VALUES (?, ?)", (project_id, owner_id))
        row = connection.execute("SELECT * FROM projects WHERE project_id=? AND owner_id=?", (project_id, owner_id)).fetchone()
        assert row is not None
        values = {
            "title": current.get("title", row["title"]),
            "stage": current.get("stage", row["stage"]),
            "scene_json": json.dumps(current["scene"], ensure_ascii=False) if "scene" in current else row["scene_json"],
            "plan_json": json.dumps(current["plan"], ensure_ascii=False) if "plan" in current else row["plan_json"],
        }
        connection.execute(
            "UPDATE projects SET title=?, stage=?, scene_json=?, plan_json=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE project_id=? AND owner_id=?",
            (*values.values(), project_id, owner_id),
        )
        saved = connection.execute("SELECT * FROM projects WHERE project_id=? AND owner_id=?", (project_id, owner_id)).fetchone()
    assert saved is not None
    return encode_project(saved)
