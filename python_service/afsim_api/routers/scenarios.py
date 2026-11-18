from __future__ import annotations

import json
import hashlib
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..config import settings
from ..database import connect
from ..models import ScenarioInput
from ..security import require_internal_token
from .projects import validate_project_id

router = APIRouter(prefix="/api/v1/projects", tags=["scenarios"])
VENDOR = settings.app_root / "vendor" / "afsim-scenario-skill"
GENERATOR = VENDOR / "scripts" / "generate_scenario_project.py"
TEMPLATE = VENDOR / "templates" / "测试223"


@router.post("/{project_id}/scenarios/generate")
def generate_scenario(project_id: str, scenario: ScenarioInput, owner_id: str = Depends(require_internal_token)) -> dict[str, Any]:
    validate_project_id(project_id)
    if not GENERATOR.is_file() or not (TEMPLATE / "models.xml").is_file():
        raise HTTPException(status_code=503, detail="scenario generator or template is missing")

    owner_key = hashlib.sha256(owner_id.encode("utf-8")).hexdigest()[:16]
    project_root = (settings.data_root / "projects" / owner_key / project_id).resolve()
    scenarios_root = (project_root / "scenarios").resolve()
    if project_root not in scenarios_root.parents:
        raise HTTPException(status_code=400, detail="invalid output location")
    scenarios_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = scenarios_root / f"{stamp}-{uuid.uuid4().hex[:8]}"
    input_path = settings.data_root / "tmp" / f"scenario-{uuid.uuid4().hex}.json"
    input_path.parent.mkdir(parents=True, exist_ok=True)
    input_path.write_text(scenario.model_dump_json(), encoding="utf-8")
    try:
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--input", str(input_path), "--output", str(output), "--template", str(TEMPLATE)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="scenario generation timed out") from exc
    finally:
        input_path.unlink(missing_ok=True)
    if result.returncode != 0:
        raise HTTPException(status_code=422, detail={"message": "scenario generation failed", "stderr": result.stderr[-8000:]})
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail="scenario generator returned invalid JSON") from exc
    if payload.get("ok") is not True or not payload.get("scene"):
        raise HTTPException(status_code=422, detail="scenario generator did not return a verified scene")
    relative_output = output.relative_to(settings.data_root.resolve()).as_posix()
    with connect() as connection:
        existing = connection.execute("SELECT owner_id FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if existing is not None and existing["owner_id"] != owner_id:
            raise HTTPException(status_code=404, detail="project not found")
        connection.execute("INSERT OR IGNORE INTO projects(project_id, owner_id, title) VALUES (?, ?, ?)", (project_id, owner_id, scenario.title))
        connection.execute(
            "UPDATE projects SET title=?, stage='generate', scene_json=?, scenario_path=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE project_id=? AND owner_id=?",
            (scenario.title, json.dumps(payload["scene"], ensure_ascii=False), relative_output, project_id, owner_id),
        )
    payload["scenarioPath"] = relative_output
    return payload
