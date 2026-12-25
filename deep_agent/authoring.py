"""Scoped scratch space and immutable WSF source versions for afsim-agent."""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from .sampling import check_inputs, write_inputs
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
            line = raw.split("#", 1)[0].strip()
            if not re.match(r"include\w*\b", line, re.I):
                continue
            match = re.fullmatch(r'include(?:_once)?\s+(?:"([^"]+)"|(\S+))', line, re.I)
            if not match:
                raise ValueError(f"{name} 第 {i} 行需要工程内的静态 include 路径")
            child = match[1] or match[2]
            if child.lower().endswith(".md"):
                raise ValueError("说明文件不能作为 WSF 输入")
            visit(child)
        visiting.remove(name)
        visited.add(name)

    visit(ENTRY)
    unused = [name for name in files if name not in visited and not name.lower().endswith(".md")]
    if unused:
        raise ValueError("入口未引用 " + ", ".join(unused))


# Writing source never grants permission to execute arbitrary WSF or load host files.
# Only the bounded clock/station syntax below is eligible for the existing local runner.
_SAFE = re.compile(
    r"(?:include(?:_once)? [\w./-]+|random_seed [0-9]{1,8}|"
    r"platform_type \w+ WSF_PLATFORM|platform \w+ \w+|side white|"
    r"position [0-9:.]+[nNsS] [0-9:.]+[eEwW](?: altitude [0-9.]+ m msl)?|"
    r"processor \w+ WSF_SCRIPT_PROCESSOR|update_interval [1-9][0-9]{0,4} sec|"
    r"on_initialize|on_update|end_(?:on_initialize|on_update|processor|platform_type|platform)|"
    r'\bwrite(?:ln)?\("(?:[\w .,:-]{0,160})"(?:, ?TIME_NOW)?\);|'
    r"if \(TIME_NOW > 0 && TIME_NOW < [0-9]+\)|[{}]|"
    r"event_output|file events\.evt|enable all|end_event_output)"
)


def eligibility(files):
    seconds = []
    for name, text in files.items():
        if name.lower().endswith(".md"):
            continue
        for i, raw in enumerate(text.splitlines(), 1):
            line = raw.strip(" \t")
            if not line or line.startswith("#"):
                continue
            end = re.fullmatch(r"end_time ([1-9][0-9]{0,4}) sec", line)
            if end:
                seconds.append(int(end[1]))
            elif not _SAFE.fullmatch(line):
                return None, f"{name} 第 {i} 行超出本机受控校验范围，仅保存源码"
    if len(seconds) != 1 or seconds[0] > 86400:
        return None, "本机校验要求一条 end_time N sec，时长不超过 86400 秒"
    return seconds[0], None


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
    expected = project.scene_view(ident)["inputSha256"]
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

    async def publish(self, scene):
        if self.receipt:
            return self.receipt
        files = dict(sorted(self.files.items()))
        check_tree(files)
        seconds, reason = eligibility(files)
        check = {"status": "source_only", "reason": reason}
        if seconds:
            with tempfile.TemporaryDirectory(prefix="wsf-check-") as tmp:
                folder = Path(tmp)
                write_inputs(folder, files)
                check = await check_inputs(self.project.settings.get("AFSIM_SCENARIO_CHECK_EXE"), folder)
            if check["status"] == "failed":
                return {"ok": False, "error": "语法校验失败，请修复草稿", "check": check}
        project = self.project
        snapshot = project.snapshot()
        ident = PREFIX + version()
        dest = project.file("scenarios", ident)
        dest.parent.mkdir(exist_ok=True, parents=True)
        index = dict(files=list(files), inputSha256=digest(files), endTimeSeconds=seconds, check=check)
        view = {**scene, "source": "afsim-agent", "inputSha256": index["inputSha256"]}
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "source"
            stage.mkdir()
            write_inputs(stage, files)
            write_json(stage / "source.json", index)
            write_json(stage / "afsim-scene.json", view)
            stage.rename(dest)
        paths = dict(scenarioId=ident, scenarioPath=project.relative(dest))
        project.save({**snapshot, **paths, "title": view["title"], "stage": "generate", "scene": view})
        self.receipt = dict(ok=True, persisted=True, **paths, **index, **project.export(dest))
        return self.receipt
