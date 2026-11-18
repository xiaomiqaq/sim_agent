from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import initialize_database
from .routers import knowledge, plans, projects, runs, scenarios
from .security import require_internal_token


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="AFSIM Planner API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:3010", "http://localhost:3010"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Internal-Token"],
)


@app.get("/healthz", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ready", "service": "afsim-planner-python"}


@app.get("/api/v1/status", tags=["status"])
def status(_: str = Depends(require_internal_token)) -> dict[str, object]:
    return {
        "status": "ready",
        "dataRoot": str(settings.data_root),
        "scenarioGenerator": (settings.app_root / "vendor" / "afsim-scenario-skill" / "scripts" / "generate_scenario_project.py").is_file(),
        "missionExecutableConfigured": settings.mission_exe is not None,
        "scenarioCheckConfigured": settings.scenario_check_exe is not None,
    }


app.include_router(projects.router)
app.include_router(knowledge.router)
app.include_router(scenarios.router)
app.include_router(plans.router)
app.include_router(runs.router)
