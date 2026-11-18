from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import settings


SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL DEFAULT 'local',
    title TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT 'generate',
    scene_json TEXT,
    plan_json TEXT,
    scenario_path TEXT,
    plan_path TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS iterations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL DEFAULT 1,
    strategy TEXT NOT NULL DEFAULT '',
    run_id TEXT,
    exit_code INTEGER,
    duration_ms INTEGER,
    summary_json TEXT,
    objectives_json TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_iterations_project ON iterations(project_id, round_number DESC);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
    iteration_id INTEGER REFERENCES iterations(id) ON DELETE SET NULL,
    scenario_path TEXT NOT NULL,
    command_json TEXT NOT NULL,
    input_sha256 TEXT NOT NULL,
    afsim_version TEXT,
    status TEXT NOT NULL,
    progress_text TEXT NOT NULL DEFAULT '',
    exit_code INTEGER,
    duration_ms INTEGER,
    stdout_path TEXT,
    stderr_path TEXT,
    summary_json TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id, created_at DESC);
CREATE TABLE IF NOT EXISTS kb_blue_force (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id TEXT NOT NULL DEFAULT 'local',
    name TEXT NOT NULL,
    platform_type TEXT NOT NULL DEFAULT '',
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    alt_m REAL NOT NULL DEFAULT 0,
    side TEXT NOT NULL DEFAULT 'blue',
    sensors TEXT NOT NULL DEFAULT '',
    weapons TEXT NOT NULL DEFAULT '',
    region TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_kb_region ON kb_blue_force(region);
"""


def database_path() -> Path:
    return settings.data_root / "afsim-planner.sqlite3"


def initialize_database() -> None:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript(SCHEMA)
        kb_columns = {row[1] for row in connection.execute("PRAGMA table_info(kb_blue_force)")}
        if "owner_id" not in kb_columns:
            connection.execute("ALTER TABLE kb_blue_force ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'local'")
        run_columns = {row[1] for row in connection.execute("PRAGMA table_info(runs)")}
        if "progress_text" not in run_columns:
            connection.execute("ALTER TABLE runs ADD COLUMN progress_text TEXT NOT NULL DEFAULT ''")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=10000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
