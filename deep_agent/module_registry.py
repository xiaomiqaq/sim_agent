"""Lightweight, mtime-cached AFSIM custom module registry and Level 3 adapter dispatch."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

HERE = Path(__file__).resolve().parent
DEFAULT_MODULES_DIR = HERE / "afsim_modules"
MAX_MANIFEST_BYTES = 64 * 1024
MAX_GUIDE_BYTES = 256 * 1024
MAX_EXAMPLE_BYTES = 128 * 1024
_ID_RE = r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$"

_SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "overview": ("overview", "概述", "功能说明", "简介"),
    "config": ("configuration", "config", "配置", "配置方法", "参数"),
    "output": ("output", "outputs", "输出", "输出格式", "结果说明"),
    "troubleshooting": ("troubleshooting", "排错", "常见错误", "故障排查"),
}

Role = Literal["manager", "planner", "author", "analyst"]
Section = Literal["all", "overview", "config", "output", "troubleshooting", "example"]


class _Spec(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RuntimeSpec(_Spec):
    plugin: str = ""
    afsimVersion: str = ""


class DisambiguationSpec(_Spec):
    officialSimilar: list[str] = Field(default_factory=list)
    rule: str = ""


class AuthoringSpec(_Spec):
    keyword: str = ""
    tool: str = ""
    adapter: str = ""


class AnalysisSpec(_Spec):
    resultPath: str = ""
    outputFiles: list[str] = Field(default_factory=list)


class ModuleManifest(_Spec):
    id: str = Field(pattern=_ID_RE)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    version: str = "1.0.0"
    provider: str = "custom"
    level: Literal[1, 2, 3] = 1
    keywords: list[str] = Field(default_factory=list)
    analysisTypes: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    runtime: RuntimeSpec = Field(default_factory=RuntimeSpec)
    disambiguation: DisambiguationSpec = Field(default_factory=DisambiguationSpec)
    authoring: AuthoringSpec = Field(default_factory=AuthoringSpec)
    analysis: AnalysisSpec = Field(default_factory=AnalysisSpec)
    errorPatterns: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


class ModuleAdapter:
    """Base interface for audited Level 3 Python module adapters."""

    module_id: str = ""

    def input_schema(self) -> dict[str, Any] | None:
        return None

    def detect(self, files: dict[str, str]) -> bool:
        return False

    def validate_project(self, files: dict[str, str], scene: dict[str, Any]) -> str | None:
        return None

    def parse_result(
        self, folder: Path, relative: str, files: dict[str, str] | None = None
    ) -> dict[str, Any]:
        raise NotImplementedError


ADAPTERS: dict[str, ModuleAdapter] = {}
_BUILTINS_LOADED = False


def register_adapter(adapter: ModuleAdapter) -> None:
    if not adapter.module_id:
        raise ValueError("ModuleAdapter must define a non-empty module_id")
    ADAPTERS[adapter.module_id] = adapter


def ensure_builtin_adapters() -> None:
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    _BUILTINS_LOADED = True
    try:
        from . import coverage  # noqa: F401
    except ImportError:
        pass


def get_adapter(module_id: str) -> ModuleAdapter | None:
    ensure_builtin_adapters()
    return ADAPTERS.get(module_id)


@dataclass(frozen=True)
class LoadedModule:
    manifest: ModuleManifest
    directory: Path
    root: Path
    sha256: str


def _plain(path: Path) -> bool:
    return not path.is_symlink() and not path.is_junction()


def _safe_rel_parts(rel_path: str) -> list[str]:
    cleaned = rel_path.strip().replace("\\", "/").strip("/")
    if not cleaned:
        raise ValueError("模块相对路径不能为空")
    parts = cleaned.split("/")
    for part in parts:
        if part in ("", ".", "..") or any(c in part for c in ":\x00\r\n") or part.startswith("."):
            raise ValueError(f"非法的模块相对路径：{rel_path}")
    return parts


def _read_plain_text(root: Path, candidate: Path, max_bytes: int) -> str:
    current = root
    for part in candidate.relative_to(root).parts:
        current = current / part
        if not _plain(current):
            raise ValueError("模块路径不允许包含符号链接")
    info = candidate.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_size > max_bytes
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("模块文件无法安全读取")
    raw = candidate.read_bytes()
    if b"\x00" in raw:
        raise ValueError("模块文件不是有效的文本文件")
    return raw.decode("utf-8-sig")


def module_roots(settings: Any = None, base: Path | None = None) -> list[Path]:
    """Return ordered list of plain existing module root directories."""
    roots: list[Path] = []
    default_dir = (Path(base) / "afsim_modules") if base is not None else DEFAULT_MODULES_DIR
    if default_dir.is_dir() and _plain(default_dir):
        roots.append(default_dir)
    raw_extra = ""
    if settings is not None and hasattr(settings, "get"):
        raw_extra = settings.get("AFSIM_MODULES_DIRS", "")
    else:
        raw_extra = os.environ.get("AFSIM_MODULES_DIRS", "")
    for item in raw_extra.split(os.pathsep):
        cleaned = item.strip()
        if not cleaned:
            continue
        candidate = Path(cleaned).expanduser()
        if candidate.is_dir() and _plain(candidate) and candidate not in roots:
            roots.append(candidate)
    return roots


def _fingerprint(roots: list[Path]) -> tuple[tuple[str, int], ...]:
    items: list[tuple[str, int]] = []
    for root in roots:
        try:
            items.append((str(root), root.stat().st_mtime_ns))
        except OSError:
            continue
        try:
            with os.scandir(root) as it:
                for entry in sorted(it, key=lambda e: e.name.lower()):
                    if entry.name.startswith(".") or entry.is_symlink() or entry.is_junction():
                        continue
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    mod_dir = Path(entry.path)
                    try:
                        items.append((str(mod_dir), mod_dir.stat().st_mtime_ns))
                    except OSError:
                        continue
                    for fname in ("manifest.json", "guide.md"):
                        fpath = mod_dir / fname
                        if fpath.is_file() and _plain(fpath):
                            try:
                                items.append((str(fpath), fpath.stat().st_mtime_ns))
                            except OSError:
                                pass
        except OSError:
            continue
    return tuple(items)


_CACHE: dict[tuple[str, ...], tuple[tuple[tuple[str, int], ...], list[LoadedModule]]] = {}


def load_modules(settings: Any = None, base: Path | None = None) -> list[LoadedModule]:
    """Discover and cache valid custom AFSIM modules with zero-restart mtime refresh."""
    roots = module_roots(settings=settings, base=base)
    if not roots:
        return []
    key = tuple(str(r) for r in roots)
    fp = _fingerprint(roots)
    cached = _CACHE.get(key)
    if cached is not None and cached[0] == fp:
        return cached[1]

    loaded: list[LoadedModule] = []
    seen_ids: set[str] = set()
    for root in roots:
        try:
            with os.scandir(root) as it:
                entries = sorted(it, key=lambda e: e.name.lower())
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink() or entry.is_junction():
                continue
            if not entry.is_dir(follow_symlinks=False):
                continue
            mod_dir = Path(entry.path)
            manifest_path = mod_dir / "manifest.json"
            if not manifest_path.is_file() or not _plain(manifest_path):
                continue
            try:
                raw_text = _read_plain_text(root, manifest_path, MAX_MANIFEST_BYTES)
                manifest = ModuleManifest.model_validate_json(raw_text)
            except (OSError, ValueError):
                continue
            if manifest.id in seen_ids:
                continue
            seen_ids.add(manifest.id)
            digest = hashlib.sha256(raw_text.encode("utf8")).hexdigest()
            loaded.append(LoadedModule(manifest=manifest, directory=mod_dir, root=root, sha256=digest))

    _CACHE[key] = (fp, loaded)
    return loaded


def find_module(identifier: str, settings: Any = None, base: Path | None = None) -> LoadedModule | None:
    target = identifier.strip()
    if not target:
        return None
    low = target.casefold()
    for mod in load_modules(settings=settings, base=base):
        if mod.manifest.id.casefold() == low or mod.directory.name.casefold() == low:
            return mod
    return None


def _plugin_search_dirs(settings: Any = None) -> list[Path]:
    dirs: list[Path] = []
    mission_exe = ""
    if settings is not None and hasattr(settings, "get"):
        mission_exe = settings.get("AFSIM_MISSION_EXE", "")
    else:
        mission_exe = os.environ.get("AFSIM_MISSION_EXE", "")
    if mission_exe:
        exe_path = Path(mission_exe)
        if os.name == "nt":
            exe_path = Path(re.sub(r"^/mnt/([a-zA-Z])/", r"\1:/", mission_exe))
        if exe_path.is_absolute():
            dirs.append(exe_path.parent / "wsf_plugins")

    plugin_envs: list[str] = []
    if settings is not None and isinstance(getattr(settings, "env", None), dict):
        env_val = str(settings.env.get("WSF_PLUGIN_PATH") or "")
        if env_val:
            plugin_envs.append(env_val)
    os_val = os.environ.get("WSF_PLUGIN_PATH", "")
    if os_val:
        plugin_envs.append(os_val)
    for raw in plugin_envs:
        for part in raw.split(os.pathsep):
            cleaned = part.strip()
            if cleaned:
                candidate = Path(cleaned)
                if candidate not in dirs:
                    dirs.append(candidate)
    return dirs


def check_available(manifest: ModuleManifest, settings: Any = None) -> dict[str, Any]:
    plugin = manifest.runtime.plugin.strip()
    if not plugin:
        return {
            "available": True,
            "plugin": "",
            "location": None,
            "reason": "纯配置模块，无需额外插件",
        }
    for folder in _plugin_search_dirs(settings=settings):
        candidate = folder / plugin
        if candidate.is_file():
            return {
                "available": True,
                "plugin": plugin,
                "location": str(candidate),
                "reason": "插件已安装",
            }
    return {
        "available": False,
        "plugin": plugin,
        "location": None,
        "reason": f"未在 bin/wsf_plugins 或 WSF_PLUGIN_PATH 中找到 {plugin}",
    }


def _split_guide_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current_key = "overview"
    sections[current_key] = []
    for line in text.splitlines():
        match = re.match(r"^##\s+(.+?)\s*$", line)
        if match:
            heading = match.group(1).strip().casefold()
            mapped = heading
            for canonical, aliases in _SECTION_ALIASES.items():
                if any(heading == alias or heading.startswith(alias) for alias in aliases):
                    mapped = canonical
                    break
            current_key = mapped
            sections.setdefault(current_key, []).append(line)
        else:
            sections.setdefault(current_key, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items() if "\n".join(v).strip()}


def read_guide_section(module: LoadedModule, section: Section = "all") -> str:
    guide_path = module.directory / "guide.md"
    if not guide_path.is_file() or not _plain(guide_path):
        return ""
    text = _read_plain_text(module.root, guide_path, MAX_GUIDE_BYTES)
    if section == "all":
        lines = text.splitlines()
        return "\n".join(lines[:240])
    if section == "example":
        return ""
    sections = _split_guide_sections(text)
    return sections.get(section, "")


def _read_examples(module: LoadedModule) -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in module.manifest.examples:
        try:
            parts = _safe_rel_parts(rel)
            candidate = module.directory.joinpath(*parts)
            candidate.relative_to(module.directory)
            if candidate.is_file() and _plain(candidate):
                out[rel] = _read_plain_text(module.root, candidate, MAX_EXAMPLE_BYTES)
        except (ValueError, OSError):
            continue
    return out


def _matches_query(manifest: ModuleManifest, needle: str) -> bool:
    if not needle:
        return True
    haystack = " ".join(
        [
            manifest.id,
            manifest.name,
            manifest.description,
            *manifest.keywords,
            *manifest.analysisTypes,
            *manifest.capabilities,
            *manifest.disambiguation.officialSimilar,
            manifest.authoring.keyword,
        ]
    ).casefold()
    return needle in haystack


def _summary_dict(module: LoadedModule, settings: Any = None) -> dict[str, Any]:
    m = module.manifest
    return {
        "id": m.id,
        "name": m.name,
        "version": m.version,
        "level": m.level,
        "description": m.description.strip(),
        "analysisTypes": m.analysisTypes,
        "keywords": m.keywords,
        "capabilities": m.capabilities,
        "limitations": m.limitations,
        "authoring": m.authoring.model_dump(),
        "analysis": m.analysis.model_dump(),
        "disambiguation": m.disambiguation.model_dump(),
        "availability": check_available(m, settings=settings),
    }


def read_module_entry(
    module_id: str = "",
    section: Section = "all",
    query: str = "",
    settings: Any = None,
    base: Path | None = None,
) -> dict[str, Any]:
    """List/search modules when module_id is empty, or load one module's guide/schema/examples."""
    ensure_builtin_adapters()
    if not module_id.strip():
        needle = query.strip().casefold()
        modules = [
            _summary_dict(mod, settings=settings)
            for mod in load_modules(settings=settings, base=base)
            if _matches_query(mod.manifest, needle)
        ]
        return {"ok": True, "count": len(modules), "modules": modules}

    mod = find_module(module_id, settings=settings, base=base)
    if mod is None:
        return {"ok": False, "error": f"未找到自定义模块：{module_id}"}

    adapter = get_adapter(mod.manifest.id)
    payload: dict[str, Any] = {
        "ok": True,
        "module": _summary_dict(mod, settings=settings),
        "section": section,
        "content": read_guide_section(mod, section=section),
    }
    if section in ("all", "config") and adapter is not None:
        schema = adapter.input_schema()
        if schema is not None:
            payload["inputSchema"] = schema
    if section in ("all", "example"):
        payload["examples"] = _read_examples(mod)
    return payload


def _result_leaf_key(result_path: str) -> str:
    parts = [p for p in result_path.split(".") if p]
    return parts[-1] if parts else ""


def detect_active_module_ids(
    run_record: dict[str, Any] | None = None,
    scene: dict[str, Any] | None = None,
    settings: Any = None,
    base: Path | None = None,
) -> list[str]:
    """Return IDs of custom modules present in a run's summary/modules or scene analysisRequirements."""
    modules = load_modules(settings=settings, base=base)
    if not modules:
        return []
    active: list[str] = []
    run_record = run_record or {}
    scene = scene or {}
    summary = run_record.get("summary") or {}
    nested_summary = summary.get("summary") if isinstance(summary, dict) else {}
    if not isinstance(nested_summary, dict):
        nested_summary = {}
    run_modules = run_record.get("modules") or []
    explicit_ids = {str(item.get("id") or "") for item in run_modules if isinstance(item, dict)}
    reqs = scene.get("analysisRequirements") or []

    for mod in modules:
        mid = mod.manifest.id
        leaf = _result_leaf_key(mod.manifest.analysis.resultPath)
        hit = mid in explicit_ids
        if not hit and leaf and (leaf in summary or leaf in nested_summary):
            hit = True
        if not hit:
            for req in reqs:
                if not isinstance(req, dict):
                    continue
                resolved = resolve_requirement_module(req, settings=settings, base=base)
                if resolved and resolved.manifest.id == mid:
                    hit = True
                    break
        if hit and mid not in active:
            active.append(mid)
    return active


def render_catalog(
    role: Role,
    settings: Any = None,
    *,
    active_modules: list[str] | None = None,
    base: Path | None = None,
) -> str:
    """Render a minimal role-scoped module catalog for prompt injection."""
    modules = load_modules(settings=settings, base=base)
    if not modules:
        return ""

    if role == "analyst":
        wanted = set(active_modules or [])
        if not wanted:
            return ""
        chunks: list[str] = ["\n## Active Custom Analysis Module Output Definitions"]
        for mod in modules:
            if mod.manifest.id not in wanted:
                continue
            m = mod.manifest
            chunks.append(f"\n### {m.id} ({m.name})")
            if m.analysis.resultPath:
                chunks.append(f"- Result path: `{m.analysis.resultPath}`")
            if m.limitations:
                chunks.append(f"- Limitations: {'; '.join(m.limitations)}")
            out_doc = read_guide_section(mod, "output")
            if out_doc:
                chunks.append(out_doc[:1600])
        return "\n".join(chunks) + "\n" if len(chunks) > 1 else ""

    lines = ["\n## Installed Custom AFSIM Modules (Registry)"]
    for mod in modules:
        m = mod.manifest
        avail = check_available(m, settings=settings)
        badge = "可用" if avail["available"] else f"缺少插件 {avail['plugin']}"
        if role in ("manager", "planner"):
            caps = ", ".join(m.capabilities[:6])
            types = ", ".join(m.analysisTypes[:4])
            line = f"- `{m.id}` ({m.name}) [{badge}]"
            if types:
                line += f" | types: {types}"
            if caps:
                line += f" | metrics: {caps}"
            if m.limitations:
                line += f" | limits: {'; '.join(m.limitations[:3])}"
            if m.disambiguation.rule:
                line += f" | note: {m.disambiguation.rule}"
            lines.append(line)
        else:  # author
            parts = [f"- `{m.id}` ({m.name}) [{badge}]"]
            if m.authoring.tool:
                parts.append(f"tool: `{m.authoring.tool}`")
            if m.authoring.keyword:
                parts.append(f"keyword: `{m.authoring.keyword}`")
            if m.disambiguation.officialSimilar:
                parts.append(f"do not confuse with official {', '.join(m.disambiguation.officialSimilar)}")
            lines.append(" | ".join(parts))

    if role in ("manager", "planner"):
        lines.append(
            "Record requested specialized analyses in Meta-data `analysisRequirements` (with `required: true`). "
            "Use `readModule` only when full details are needed."
        )
    else:
        lines.append(
            "When `analysisRequirements` or the user requests a listed module, call `read_module(moduleId, section='config')` "
            "before configuring it. Do not substitute official similar keywords."
        )
    return "\n".join(lines) + "\n"


def conflict_warnings_for_query(
    query: str,
    base: Path | None = None,
    settings: Any = None,
) -> list[dict[str, str]]:
    """Warn when a docs/demos search overlaps a custom module's officialSimilar terms."""
    needle = query.strip().casefold()
    if len(needle) < 4:
        return []
    warnings: list[dict[str, str]] = []
    for mod in load_modules(settings=settings, base=base):
        m = mod.manifest
        matched = [
            term
            for term in m.disambiguation.officialSimilar
            if len(term.strip()) >= 4
            and (needle in term.strip().casefold() or term.strip().casefold() in needle)
        ]
        if matched:
            warnings.append(
                {
                    "moduleId": m.id,
                    "name": m.name,
                    "officialSimilar": ", ".join(matched),
                    "rule": m.disambiguation.rule
                    or f"请优先使用自研模块 `{m.id}`，避免混用官方 {', '.join(matched)}。",
                }
            )
    return warnings


def troubleshooting_for_error(
    error_text: str,
    base: Path | None = None,
    settings: Any = None,
) -> list[dict[str, str]]:
    """Match error output against module errorPatterns and return troubleshooting snippets."""
    haystack = (error_text or "").casefold()
    if not haystack:
        return []
    hints: list[dict[str, str]] = []
    for mod in load_modules(settings=settings, base=base):
        m = mod.manifest
        if not m.errorPatterns:
            continue
        if any(pat.strip().casefold() in haystack for pat in m.errorPatterns if pat.strip()):
            snippet = read_guide_section(mod, "troubleshooting")[:1200]
            if snippet:
                hints.append({"moduleId": m.id, "name": m.name, "troubleshooting": snippet})
    return hints


def resolve_requirement_module(
    req: dict[str, Any],
    settings: Any = None,
    base: Path | None = None,
) -> LoadedModule | None:
    provider = str(req.get("provider") or "").strip()
    if provider:
        found = find_module(provider, settings=settings, base=base)
        if found is not None:
            return found
    req_type = str(req.get("type") or "").strip().casefold()
    if not req_type:
        return None
    for mod in load_modules(settings=settings, base=base):
        candidates = {t.casefold() for t in (*mod.manifest.analysisTypes, *mod.manifest.keywords)}
        if req_type in candidates:
            return mod
    return None


def _keyword_present(files: dict[str, str], keyword: str) -> bool:
    if not keyword.strip():
        return False
    pattern = re.compile(rf"(?im)^[ \t]*{re.escape(keyword.strip())}\b")
    return any(pattern.search(text) for name, text in files.items() if not name.lower().endswith(".md"))


def validate_project_requirements(
    files: dict[str, str],
    scene: dict[str, Any],
    settings: Any = None,
    base: Path | None = None,
) -> str | None:
    """Validate detected Level 3 adapters and enforce Meta-data analysisRequirements(required=True)."""
    ensure_builtin_adapters()
    issues: list[str] = []
    modules = load_modules(settings=settings, base=base)

    # 1. Run validation for every detected Level 3 adapter.
    for mod in modules:
        adapter = get_adapter(mod.manifest.id)
        if adapter is None:
            continue
        if adapter.detect(files):
            err = adapter.validate_project(files, scene)
            if err:
                issues.append(err)

    # 2. Enforce required analysisRequirements from authoritative Meta-data.
    for req in scene.get("analysisRequirements") or []:
        if not isinstance(req, dict) or not req.get("required", True):
            continue
        mod = resolve_requirement_module(req, settings=settings, base=base)
        if mod is None:
            label = req.get("provider") or req.get("type") or "未指定"
            issues.append(f"分析需求「{label}」未匹配到已注册的自定义模块")
            continue
        adapter = get_adapter(mod.manifest.id)
        if adapter is not None:
            if not adapter.detect(files):
                hint = f"（请先调用 `{mod.manifest.authoring.tool}`）" if mod.manifest.authoring.tool else ""
                issues.append(f"Meta-data 要求启用模块 `{mod.manifest.id}`{hint}，但工程中缺少对应配置")
            else:
                err = adapter.validate_project(files, scene)
                if err and err not in issues:
                    issues.append(err)
        elif mod.manifest.authoring.keyword and not _keyword_present(files, mod.manifest.authoring.keyword):
            issues.append(
                f"Meta-data 要求启用模块 `{mod.manifest.id}`，但工程中未找到关键字 `{mod.manifest.authoring.keyword}`"
            )

    return "；".join(issues) if issues else None


def collect_run_results(
    files: dict[str, str],
    scene: dict[str, Any],
    folder: Path,
    relative: str,
    settings: Any = None,
    base: Path | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Parse and validate outputs for all detected or required Level 3 modules."""
    ensure_builtin_adapters()
    required_ids: set[str] = set()
    for req in scene.get("analysisRequirements") or []:
        if isinstance(req, dict) and req.get("required", True):
            mod = resolve_requirement_module(req, settings=settings, base=base)
            if mod is not None:
                required_ids.add(mod.manifest.id)

    module_records: list[dict[str, Any]] = []
    summary_updates: dict[str, Any] = {}
    record_fields: dict[str, Any] = {}

    for mod in load_modules(settings=settings, base=base):
        adapter = get_adapter(mod.manifest.id)
        if adapter is None:
            continue
        if not adapter.detect(files) and mod.manifest.id not in required_ids:
            continue
        parsed = adapter.parse_result(folder, relative, files=files)
        summary_key = str(parsed.get("summaryKey") or "").strip()
        data = parsed.get("data")
        if summary_key:
            summary_updates[summary_key] = data
        extra = parsed.get("recordFields") or {}
        if isinstance(extra, dict):
            record_fields.update(extra)
        module_records.append(
            {
                "id": mod.manifest.id,
                "version": mod.manifest.version,
                "manifestSha256": mod.sha256,
                "resultPath": mod.manifest.analysis.resultPath or (f"summary.{summary_key}" if summary_key else ""),
                "status": "succeeded",
            }
        )

    return module_records, summary_updates, record_fields


def verify_modules(settings: Any = None, base: Path | None = None) -> dict[str, Any]:
    """Validate manifests, guide sections, adapter schemas, and example syntax boundaries."""
    from .authoring import check_tree, eligibility

    ensure_builtin_adapters()
    results: list[dict[str, Any]] = []
    ok = True
    for mod in load_modules(settings=settings, base=base):
        m = mod.manifest
        errors: list[str] = []
        if not (mod.directory / "guide.md").is_file():
            errors.append("缺少 guide.md")
        else:
            for section in ("config", "output"):
                if not read_guide_section(mod, section):
                    errors.append(f"guide.md 缺少 ## {section.capitalize()} 章节")
        if m.level == 3:
            adapter = get_adapter(m.id)
            if adapter is None:
                errors.append(f"Level 3 模块缺少已注册适配器：{m.id}")
            elif m.authoring.tool and adapter.input_schema() is None:
                errors.append(f"Level 3 适配器未提供 input_schema：{m.id}")
        examples = _read_examples(mod)
        for rel in m.examples:
            if rel not in examples:
                errors.append(f"示例文件不存在或不可读：{rel}")
                continue
            files = {"scenario.txt": examples[rel]}
            try:
                check_tree(files)
                seconds, reason = eligibility(files)
                if not seconds:
                    errors.append(f"示例 {rel} 未通过合规检查：{reason}")
            except ValueError as exc:
                errors.append(f"示例 {rel} 未通过静态检查：{exc}")
        if errors:
            ok = False
        results.append(
            {
                "id": m.id,
                "version": m.version,
                "ok": not errors,
                "availability": check_available(m, settings=settings),
                "examplesChecked": len(m.examples),
                "errors": errors,
            }
        )
    return {"ok": ok, "count": len(results), "modules": results}


if __name__ == "__main__":
    # Import via package path so __main__ shares the exact same ADAPTERS dict as .coverage.
    from .module_registry import read_module_entry as _read_entry
    from .module_registry import verify_modules as _verify
    from .storage import Settings

    cli = argparse.ArgumentParser(description="AFSIM 自定义模块注册中心检查工具")
    cli.add_argument("--list", action="store_true", help="列出已发现的自定义模块与插件状态")
    cli.add_argument("--verify", action="store_true", help="校验所有模块 manifest、guide、适配器及示例")
    args = cli.parse_args()
    cfg = Settings.load()
    if args.verify:
        report = _verify(settings=cfg)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        raise SystemExit(0 if report["ok"] else 1)
    listing = _read_entry(settings=cfg)
    print(json.dumps(listing, ensure_ascii=False, indent=2))
