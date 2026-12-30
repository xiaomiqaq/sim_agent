"""Local, owner-scoped artifacts and immutable versions."""

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values

from .scene_metadata import capture, project_scene

HERE = Path(__file__).resolve().parent
RESOURCES = HERE / "resources"
ID = re.compile(r"[a-zA-Z0-9_-]{1,100}")


def validate_id(value):
    if not ID.fullmatch(value) or (os.name == "nt" and os.path.isreserved(value)):
        raise ValueError("无效的工程或版本 ID")
    return value


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def version():
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", "utf8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def configured(value):
    """Accept existing WSL drive paths when the backend runs on Windows."""
    if os.name == "nt":
        value = re.sub(r"^/mnt/([a-zA-Z])/", r"\1:/", value)
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("AFSIM 程序和中转目录必须使用绝对路径")
    return path


def scoped(root, *parts):
    path = root
    for part in parts:
        if part in ("", ".", "..") or any(c in part for c in "/\\:\0"):
            raise ValueError("非法文件路径")
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise ValueError("工程路径包含链接")
    return path


def copy_tree(source, dest):
    def check(folder, names):
        for name in names:
            item = scoped(Path(folder), name)
            if not (item.is_file() or item.is_dir()):
                raise ValueError("目录中存在特殊文件")
        return []

    shutil.copytree(source, dest, ignore=check)


@dataclass(frozen=True)
class Settings:
    root: Path
    env: dict

    @classmethod
    def load(cls):
        old = HERE.parent / "server"
        deep_env = {k: v for k, v in dotenv_values(HERE / ".env").items() if v is not None and v != ""}
        config = {**deep_env, **os.environ}
        default = old if old.is_dir() else HERE / "data"
        root = Path(config.get("AFSIM_DATA_DIR") or default).expanduser().resolve()
        return cls(root, {**dotenv_values(root / ".env"), **config})

    def get(self, name, default=""):
        return (self.env.get(name) or "").strip() or default

    @property
    def db(self):
        return scoped(self.root, ".deep-agent")

    def tombstone(self, thread):
        return scoped(self.root, ".b4", "project-deletions", validate_id(thread) + ".json")

    def guard(self):
        names = {
            "plan": "PLAN_OUTPUT_DIR",
            "scenario": "SCENARIO_OUTPUT_DIR",
            "windowsRun": "WINDOWS_RUN_DIR",
            "mission": "MISSION_EXE",
        }
        return {
            "error": "afsim_delete_guard_v1",
            "root": hashlib.sha256(str(self.root).encode()).hexdigest(),
            "settings": {key: self.get("AFSIM_" + var) for key, var in names.items()},
        }


class Project:
    def __init__(self, settings, owner, thread):
        self.settings = settings
        self.principal = owner
        self.thread = validate_id(thread)
        self.owner = hashlib.sha256(owner.encode()).hexdigest()[:16]
        self.key = f"{self.owner}:{thread}"
        self.workspace = scoped(settings.root, "workspace")
        self.prefix = ("projects", self.owner, thread)
        self.path = scoped(self.workspace, *self.prefix)

    def file(self, *parts):
        return scoped(self.workspace, *self.prefix, *parts)

    def relative(self, path):
        return path.relative_to(self.workspace).as_posix()

    def scene_view(self, revision):
        path = self.file("metadata", validate_id(revision) + ".json")
        try:
            document = json.loads(path.read_text("utf8"))
        except FileNotFoundError as exc:
            raise ValueError(f"缺少场景元数据 {revision}") from exc
        return project_scene(document, self.thread, revision)

    def read(self):
        file = self.file("project.json")
        try:
            data = json.loads(file.read_text("utf8"))
        except FileNotFoundError:
            return None
        if data.get("projectId") != self.thread:
            raise ValueError("工程数据与当前会话不匹配")
        if "scenarioId" not in data:
            old = (data.get("scenarioPath") or "").split("/")[-1]
            data["scenarioId"] = old if ID.fullmatch(old) else None
        if ref := data.get("sceneRef"):
            data["scene"] = self.scene_view(ref)
        if (pinned := data.get("planSceneRef")) and pinned != data.get("sceneRef"):
            data["planScene"] = self.scene_view(pinned)
        if (before := data.get("initialSceneRef")) and before != data.get("sceneRef"):
            try:
                data["initialScene"] = self.scene_view(before)
            except ValueError:
                pass
        return data

    def snapshot(self):
        return self.read() or dict(
            projectId=self.thread,
            title="AFSIM 工程",
            stage="generate",
            missionGoal="",
            successCriteria=[],
            currentRound=0,
            currentStrategy="",
            scene=None,
            plan=None,
            scenarioId=None,
            scenarioPath=None,
            planPath=None,
            runs=[],
            iterations=[],
        )

    def save(self, data, *, pin_scene=False):
        if data["projectId"] != self.thread:
            raise ValueError("工程身份不匹配")
        previous = self.read() or {}
        record = {**data, "updatedAt": now()}
        record.pop("planScene", None)
        record.pop("initialScene", None)
        revision = data.get("sceneRef") or data.get("scenarioId")
        if revision and data.get("scene") is not None:
            path = self.file("metadata", validate_id(revision) + ".json")
            if not path.exists():
                document = capture(self.thread, revision, data["scene"])
                write_json(path, document)
            view = self.scene_view(revision)
            if view != {"platforms": [], "areas": [], **data["scene"]}:
                raise ValueError("已有场景版本不可改写，请另存新版本")
            record.update(sceneRef=revision, scene=view)
            if not previous.get("initialSceneRef") and not record.get("initialSceneRef"):
                record["initialSceneRef"] = revision
        else:
            record.pop("sceneRef", None)
        if pin_scene and data.get("planPath"):
            record["planSceneRef"] = record.get("sceneRef")
        elif data.get("planPath") and data["planPath"] != previous.get("planPath"):
            # A restored historical snapshot does not establish a plan/scene association.
            record["planSceneRef"] = (
                record.get("sceneRef") if data.get("stage") == "plan" and previous else None
            )
        else:
            record["planSceneRef"] = previous.get("planSceneRef")
        write_json(self.file("project.json"), record)

    def export(self, source):
        parts = source.relative_to(self.workspace).parts
        variable = "AFSIM_PLAN_OUTPUT_DIR" if parts[3] == "plans" else "AFSIM_SCENARIO_OUTPUT_DIR"
        configured = self.settings.get(variable)
        if not configured:
            return {}
        try:
            if not Path(configured).is_absolute():
                raise ValueError("请配置绝对目录")
            root = Path(configured).resolve(strict=True)
            if root.is_relative_to(self.workspace) or not root.is_dir():
                raise ValueError("请选择工作区之外的目录")
            target = scoped(root, *parts)
            if target.exists():
                raise FileExistsError("版本已存在")
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                bundle = Path(tmp) / "bundle"
                copy_tree(source, bundle)
                bundle.rename(target)
            return {"exportPath": str(target)}
        except (OSError, ValueError) as exc:
            return {"exportWarning": f"{variable} 导出失败（{exc}），工作区版本已保存"}
