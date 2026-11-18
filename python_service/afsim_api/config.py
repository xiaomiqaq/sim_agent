from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    app_root: Path
    data_root: Path
    api_token: str | None
    b4_model: str
    mission_exe: Path | None
    scenario_check_exe: Path | None


def load_settings() -> Settings:
    app_root = Path(__file__).resolve().parents[2]
    configured_data = os.environ.get("AFSIM_DATA_DIR")
    data_root = Path(configured_data).expanduser() if configured_data else app_root / "var"
    return Settings(
        app_root=app_root,
        data_root=data_root.resolve(),
        api_token=os.environ.get("AFSIM_API_TOKEN") or None,
        b4_model=os.environ.get("B4_MODEL", "gpt-5-mini"),
        mission_exe=Path(os.environ["AFSIM_MISSION_EXE"]).expanduser().resolve()
        if os.environ.get("AFSIM_MISSION_EXE")
        else None,
        scenario_check_exe=Path(os.environ["AFSIM_SCENARIO_CHECK_EXE"]).expanduser().resolve()
        if os.environ.get("AFSIM_SCENARIO_CHECK_EXE")
        else None,
    )


settings = load_settings()
