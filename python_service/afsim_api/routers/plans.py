from __future__ import annotations

import json
import os
import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..config import settings
from ..database import connect
from ..models import MissionPlan
from ..security import require_internal_token
from .projects import validate_project_id

router = APIRouter(prefix="/api/v1/projects", tags=["plans"])


def plan_markdown(plan: MissionPlan) -> str:
    lines = [f"# {plan.title}", "", "## 意图", "", plan.intent or "（未填写）", "", "## 约束", "", plan.constraints or "（未填写）", "", "## 任务"]
    for index, task in enumerate(plan.tasks, 1):
        name = str(task.get("name") or task.get("task") or f"任务 {index}")
        phase = str(task.get("phase") or "")
        lines.extend(["", f"### {index}. {name}" + (f"（{phase}）" if phase else "")])
        for key, value in task.items():
            if key not in {"name", "task", "phase"} and value not in (None, ""):
                lines.append(f"- {key}: {value}")
    return "\n".join(lines) + "\n"


@router.post("/{project_id}/plans", status_code=201)
def save_plan(project_id: str, plan: MissionPlan, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    owner_key = hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:16]
    project_root = (settings.data_root / "projects" / owner_key / project_id).resolve()
    version_root = (project_root / "plans" / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}").resolve()
    if project_root not in version_root.parents:
        raise HTTPException(status_code=400, detail="invalid plan output location")
    version_root.mkdir(parents=True, exist_ok=False)
    payload = plan.model_dump(mode="json")
    files = {
        "plan.json": json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        "plan.md": plan_markdown(plan),
        "meta.json": json.dumps({"projectId": project_id, "createdAt": datetime.now(timezone.utc).isoformat(), "version": version_root.name}, ensure_ascii=False, indent=2) + "\n",
    }
    temporary: list[Path] = []
    try:
        for filename, content in files.items():
            tmp = version_root / f".{filename}.{uuid.uuid4().hex}.tmp"
            tmp.write_text(content, encoding="utf-8")
            temporary.append(tmp)
            os.replace(tmp, version_root / filename)
    finally:
        for tmp in temporary:
            tmp.unlink(missing_ok=True)
    relative_path = version_root.relative_to(settings.data_root.resolve()).as_posix()
    with connect() as connection:
        existing = connection.execute("SELECT owner_id FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if existing is not None and existing["owner_id"] != owner_id:
            raise HTTPException(status_code=404, detail="project not found")
        connection.execute("INSERT OR IGNORE INTO projects(project_id, owner_id, title) VALUES (?, ?, ?)", (project_id, owner_id, plan.title))
        connection.execute(
            "UPDATE projects SET title=?, stage='plan', plan_json=?, plan_path=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE project_id=? AND owner_id=?",
            (plan.title, json.dumps(payload, ensure_ascii=False), relative_path, project_id, owner_id),
        )
    return {"ok": True, "projectId": project_id, "plan": payload, "planPath": relative_path, "files": list(files)}
