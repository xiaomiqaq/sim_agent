"""Scoped scratch space and immutable WSF source versions for afsim-agent."""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from .module_registry import validate_project_requirements
from .sampling import write_inputs
from .storage import dump, scoped, validate_id, version, write_json

PREFIX = "wsf-"
ENTRY = "scenario.txt"
MAX_FILES = 64
MAX_SIZE = 1024 * 1024
PART = re.compile(r"[\w-][\w.-]{0,79}")
RESERVED = {"runs", "metadata", "manifest", "stdout", "stderr", "events", "config.json"}


def relative(name):
    parts = name.split("/")
    if not 1 <= len(parts) <= 6 or len(name) > 160:
        raise ValueError("文件路径过长")
    for part in parts:
        if (
            not PART.fullmatch(part)
            or part.endswith(".")
            or part.casefold() in RESERVED
            or (os.name == "nt" and os.path.isreserved(part))
        ):
            raise ValueError("仅允许当前草稿内的相对路径，使用 / 分隔")
    if Path(name).suffix.lower() not in {".txt", ".wsf", ".inc", ".md"}:
        raise ValueError("只支持 .txt、.wsf、.inc 和 .md 文本文件")
    return parts


def inventory(files):
    if not files or len(files) > MAX_FILES:
        raise ValueError("草稿需要 1 至 64 个文件")
    if len({name.casefold() for name in files}) != len(files):
        raise ValueError("文件名不能仅大小写不同")
    total = 0
    for name, text in files.items():
        relative(name)
        size = len(text.encode("utf8"))
        total += size
        if "\x00" in text or size > 128 * 1024 or total > MAX_SIZE:
            raise ValueError("仅支持文本，单文件上限 128 KiB，整个工程上限 1 MiB")


def check_tree(files):
    inventory(files)
    visiting, visited = set(), set()

    def visit(name):
        relative(name)
        if name in visiting:
            raise ValueError(f"包含循环引用 {name}")
        if name in visited:
            return
        if name not in files or not files[name].strip():
            raise ValueError(f"缺少文件或文件为空 {name}")
        visiting.add(name)
        for i, raw in enumerate(files[name].splitlines(), 1):
            line = raw.split("#", 1)[0].split("//", 1)[0].strip()
            if not re.match(r"include\w*\b", line, re.I):
                continue
            if line.endswith(";"):
                raise ValueError(
                    f"{name} 第 {i} 行 include 语句格式错误：AFSIM 的 include/include_once 行尾不能加分号 ;（原行：{line}）"
                )
            match = re.fullmatch(r'include(?:_once)?\s+(?:"([^"]+)"|([^\s";]+))', line, re.I)
            if not match:
                raise ValueError(f"{name} 第 {i} 行需要工程内的静态 include 路径（原行：{line}）")
            child = match[1] or match[2]
            if child.lower().endswith(".md"):
                raise ValueError(f"{name} 第 {i} 行：说明文件 {child} 不能作为 WSF 输入")
            try:
                visit(child)
            except ValueError as exc:
                if "第 " in str(exc) and "行" in str(exc):
                    raise
                raise ValueError(f"{name} 第 {i} 行引用「{child}」无效：{exc}") from exc
        visiting.remove(name)
        visited.add(name)

    visit(ENTRY)
    unused = [name for name in files if name not in visited and not name.lower().endswith(".md")]
    if unused:
        raise ValueError("入口未引用 " + ", ".join(unused))


# Writing source must never allow host path traversal, external include directories,
# or host OS/file access inside WSF scripts. Legitimate WSF platform/mover/sensor/weapon/
# WSF_SCRIPT_PROCESSOR definitions remain eligible for local mission.exe execution.
_FORBIDDEN = (
    (re.compile(r"(?i)(?:^|\s)file_path\b"), "不允许使用 file_path 指向外部搜索目录"),
    (re.compile(r"(?i)\b(?:FileIO|System)\b"), "不允许在 WSF 脚本中调用宿主机文件系统或系统命令"),
    (
        re.compile(r"(?<![A-Za-z0-9_])(?:[A-Za-z]:[\\/]|\\\\|\.\.[\\/])"),
        "不允许在 WSF 源码中引用工程外的绝对路径或上级目录",
    ),
)
_END_TIME = re.compile(
    r"(?i)^end_time\s+([0-9]+(?:\.[0-9]+)?)\s*(sec|secs|second|seconds|s|min|mins|minute|minutes|m|hr|hrs|hour|hours|h)\b"
)
_TIME_SCALE = {
    "s": 1,
    "sec": 1,
    "secs": 1,
    "second": 1,
    "seconds": 1,
    "m": 60,
    "min": 60,
    "mins": 60,
    "minute": 60,
    "minutes": 60,
    "h": 3600,
    "hr": 3600,
    "hrs": 3600,
    "hour": 3600,
    "hours": 3600,
}


def eligibility(files):
    seconds = []
    for name, text in files.items():
        if name.lower().endswith(".md"):
            continue
        in_coverage = False
        for i, raw in enumerate(text.splitlines(), 1):
            # Strip # and // comments for directive inspection
            line = raw.split("#", 1)[0].split("//", 1)[0].strip(" \t")
            if not line:
                continue
            for pattern, message in _FORBIDDEN:
                if pattern.search(line):
                    return None, f"{name} 第 {i} 行：{message}，仅保存源码"
            low = line.casefold()
            if re.match(r"^coverage\s+", low):
                in_coverage = True
                continue
            if low == "end_coverage":
                in_coverage = False
                continue
            if in_coverage:
                continue
            end = _END_TIME.match(line)
            if end:
                value = float(end[1]) * _TIME_SCALE[end[2].lower()]
                if value <= 0 or value > 86400:
                    return None, f"{name} 第 {i} 行 end_time 超出 1 至 86400 秒限制，仅保存源码"
                seconds.append(int(round(value)))
    if len(seconds) != 1:
        return None, "本机校验与运行要求且仅允许一条 end_time 声明（1 至 86400 秒），仅保存源码"
    return seconds[0], None


_PLATFORM_DECL = re.compile(r"(?i)^platform\s+([A-Za-z0-9_.-]+)\s+[A-Za-z0-9_.-]+(?:\s|$)")
_ROUTE_DECL = re.compile(r"(?i)^route\s*$")
_ZONE_DECL = re.compile(r"(?i)^zone\s+([A-Za-z0-9_.-]+)(?:\s|$)")
_GRID_START = re.compile(r"(?i)^(?:sub)?grid\s+[A-Za-z0-9_.-]+\s+[A-Za-z0-9_.-]+")
_ASCII_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


def check_metadata_alignment(files, scene):
    """Ensure published WSF sources represent all metadata platforms, moving routes, and zones."""
    declared_platforms = []
    route_count = 0
    declared_zones = []
    coverage_zones = set()
    grid_zones = set()
    for name, text in files.items():
        if name.lower().endswith(".md"):
            continue
        grid_depth = 0
        in_coverage = False
        in_sensor_coverage = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].split("//", 1)[0].strip()
            if not line:
                continue
            low = line.casefold()
            if low == "sensor_coverage":
                in_sensor_coverage = True
                continue
            if low == "end_sensor_coverage":
                in_sensor_coverage = False
                continue
            if in_sensor_coverage:
                if zone := _ZONE_DECL.match(line):
                    coverage_zones.add(zone[1])
                continue
            if re.match(r"^coverage\s+", low):
                in_coverage = True
                continue
            if low == "end_coverage":
                in_coverage = False
                continue
            if in_coverage:
                continue
            if _GRID_START.match(line):
                grid_depth += 1
                continue
            if low in ("end_grid", "end_subgrid"):
                grid_depth = max(0, grid_depth - 1)
                continue
            if grid_depth > 0:
                if zone := _ZONE_DECL.match(line):
                    grid_zones.add(zone[1])
                continue
            if plat := _PLATFORM_DECL.match(line):
                declared_platforms.append(plat[1])
            elif _ROUTE_DECL.match(line):
                route_count += 1
            elif zone := _ZONE_DECL.match(line):
                declared_zones.append(zone[1])

    expected_platforms = scene.get("platforms") or []
    expected_areas = scene.get("areas") or []
    moving_expected = sum(
        1 for p in expected_platforms if not p.get("stationary") and len(p.get("track") or []) >= 2
    )
    stats = {
        "platformsExpected": len(expected_platforms),
        "platformsFound": len(declared_platforms),
        "movingExpected": moving_expected,
        "routesFound": route_count,
        "areasExpected": len(expected_areas),
        "zonesFound": len(declared_zones),
    }
    issues = []
    for name in sorted(coverage_zones.difference(declared_zones)):
        issues.append(f"sensor_coverage 引用了未定义的 zone {name}")
    for name in sorted(grid_zones.difference(declared_zones)):
        issues.append(f"grid 引用了未定义的 zone {name}")

    if expected_platforms:
        found_lower = {p.casefold() for p in declared_platforms}
        missing_named = [
            p["name"]
            for p in expected_platforms
            if isinstance(p.get("name"), str)
            and _ASCII_IDENT.match(p["name"])
            and p["name"].casefold() not in found_lower
        ]
        if missing_named:
            issues.append(f"缺少元数据平台声明：{', '.join(missing_named)}")
        elif len(declared_platforms) < len(expected_platforms):
            issues.append(
                f"WSF 平台实例数（{len(declared_platforms)}）少于元数据平台数（{len(expected_platforms)}）"
            )

    if route_count < moving_expected:
        issues.append(
            f"移动平台航线（route 块）数量（{route_count}）少于元数据移动平台数（{moving_expected}），请为移动平台补齐 route ... end_route"
        )

    if len(declared_zones) < len(expected_areas):
        area_names = "、".join(str(a.get("name") or "未命名区域") for a in expected_areas)
        issues.append(
            f"元数据包含 {len(expected_areas)} 个区域（{area_names}），但 WSF 中仅定义了 {len(declared_zones)} 个 zone；"
            "请创建 zones/zones.txt（并在 scenario.txt 中 include_once）用标准 AFSIM zone <ascii_name> ... end_zone 补齐全部区域"
        )

    return stats, ("；".join(issues) if issues else None)


def digest(files):
    return hashlib.sha256(dump(dict(sorted(files.items()))).encode("utf8")).hexdigest()


def load_sources(project, ident):
    if not validate_id(ident).startswith(PREFIX):
        raise ValueError("请选择 afsim-agent 创建的源码版本")
    root = project.file("scenarios", ident)
    manifest = json.loads(scoped(root, "source.json").read_text("utf8"))
    names = manifest["files"]
    if not isinstance(names, list) or not 1 <= len(names) <= MAX_FILES:
        raise ValueError("文件清单异常")
    files = {}
    for name in sorted(names):
        path = scoped(root, *relative(name))
        if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 128 * 1024:
            raise ValueError("源码文件已缺失或被替换")
        files[name] = path.read_bytes().decode("utf8")
    scene_path = project.file("scenarios", ident, "afsim-scene.json")
    try:
        expected = json.loads(scene_path.read_text("utf8"))["inputSha256"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("缺少场景源码摘要") from exc
    if digest(files) != expected or manifest.get("inputSha256") != expected:
        raise ValueError("源码与保存时的摘要不符，请另存新版本")
    check_tree(files)
    return files


class Draft:
    def __init__(self, project, directory):
        self.project = project
        self.root = Path(directory)
        self.files = {}
        self.receipt = None

    def write(self, name, text):
        if self.receipt:
            raise ValueError("已保存的版本不可修改")
        path = scoped(self.root, *relative(name))
        candidate = {**self.files, name: text}
        inventory(candidate)
        path.parent.mkdir(exist_ok=True, parents=True)
        if path.exists() and (name not in self.files or path.stat().st_nlink != 1):
            raise ValueError("草稿文件冲突")
        path.write_bytes(text.encode("utf8"))
        self.files = candidate
        return {"ok": True, "path": name, "bytes": len(text.encode("utf8"))}

    def read(self, name):
        relative(name)
        if name not in self.files:
            raise ValueError("草稿中没有该文件")
        return self.files[name]

    def edit(self, name, old, new):
        content = self.read(name)
        if not old or content.count(old) != 1:
            raise ValueError("需要唯一匹配的原文")
        return self.write(name, content.replace(old, new, 1))

    def remove(self, name):
        if self.receipt:
            raise ValueError("已保存的版本不可修改")
        self.read(name)
        scoped(self.root, *relative(name)).unlink()
        del self.files[name]
        return {"ok": True, "removed": name}

    def clone(self, ident):
        if self.files:
            raise ValueError("请在空草稿中载入版本")
        for name, text in load_sources(self.project, ident).items():
            self.write(name, text)
        return {"ok": True, "files": sorted(self.files)}

    async def publish(self, summary=""):
        if self.receipt:
            return self.receipt
        files = dict(sorted(self.files.items()))
        check_tree(files)
        seconds, reason = eligibility(files)
        check = {"status": "source_only", "reason": reason}
        project = self.project
        snapshot = project.snapshot()
        if (
            not snapshot.get("sceneRef")
            or not snapshot.get("scene")
            or snapshot.get("planSceneRef") != snapshot.get("sceneRef")
            or not snapshot.get("planPath")
        ):
            raise ValueError("请先基于当前场景元数据完成规划")
        canonical = snapshot["scene"]
        alignment = None
        if seconds:
            alignment, mismatch = check_metadata_alignment(files, canonical)
            if mismatch:
                return {"ok": False, "error": f"WSF 与权威 Meta-data 未对齐：{mismatch}", "alignment": alignment}
            req_error = validate_project_requirements(files, canonical, settings=self.project.settings)
            if req_error:
                return {"ok": False, "error": f"自定义分析模块要求未满足：{req_error}", "alignment": alignment}
            check = {"status": "ready", "mode": "mission_direct"}
        ident = PREFIX + version()
        dest = project.file("scenarios", ident)
        dest.parent.mkdir(exist_ok=True, parents=True)
        index = dict(
            files=list(files),
            inputSha256=digest(files),
            endTimeSeconds=seconds,
            sceneRef=snapshot["sceneRef"],
            planPath=snapshot["planPath"],
            check=check,
            alignment=alignment,
        )
        view = {
            **canonical,
            "source": "afsim-agent",
            "sceneRef": snapshot["sceneRef"],
            "planPath": snapshot["planPath"],
            "authorSummary": summary[:1000],
            "inputSha256": index["inputSha256"],
        }
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "source"
            stage.mkdir()
            write_inputs(stage, files)
            write_json(stage / "source.json", index)
            write_json(stage / "afsim-scene.json", view)
            stage.rename(dest)
        paths = dict(scenarioId=ident, scenarioPath=project.relative(dest))
        project.save({**snapshot, **paths, "title": canonical["title"], "stage": "generate"})
        self.receipt = dict(ok=True, persisted=True, **paths, **index, **project.export(dest))
        return self.receipt
