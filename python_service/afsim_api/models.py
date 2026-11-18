from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=200)
    stage: Literal["generate", "plan", "run", "analyze", "revise"] | None = None
    scene: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None


class ScenarioInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sessionId: str | None = Field(default=None, max_length=100)
    title: str = Field(default="AFSIM Scenario", max_length=200)
    deployment: list[dict[str, Any]] = Field(default_factory=list, max_length=300)
    areas: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    task: str = Field(default="", max_length=20_000)


class MissionPlan(BaseModel):
    model_config = ConfigDict(extra="allow")
    title: str = Field(default="Mission plan", max_length=200)
    intent: str = Field(default="", max_length=20_000)
    constraints: str = Field(default="", max_length=20_000)
    tasks: list[dict[str, Any]] = Field(default_factory=list, max_length=500)


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    end_time_seconds: int = Field(default=7200, ge=1, le=86_400)
    strategy: str = Field(default="", max_length=5000)


class KnowledgeEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    platform_type: str = Field(default="", max_length=100)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    alt_m: float = Field(default=0, ge=-1000, le=100_000)
    side: str = Field(default="blue", max_length=40)
    sensors: str = Field(default="", max_length=2000)
    weapons: str = Field(default="", max_length=2000)
    region: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=5000)
