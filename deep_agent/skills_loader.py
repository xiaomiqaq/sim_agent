"""Read-only progressive-disclosure loader for skills/afsim-generate/."""

import os
import stat
from pathlib import Path

from .storage import HERE

DEFAULT_SKILL_DIR = HERE.parent / "skills" / "afsim-generate"
MISSING_SKILL_MSG = (
    "未找到 AFSIM Skill 目录（skills/afsim-generate），"
    "如刚克隆主仓库请先执行 git submodule update --init --recursive"
)
MAX_BYTES = 512 * 1024
TEXT_EXTS = (".md", ".txt", ".inc", ".wsf")


def _plain(path: Path) -> bool:
    return not path.is_symlink() and not path.is_junction()


def skill_root(base: Path | None = None) -> Path:
    if base is not None:
        candidate = Path(base)
    else:
        override = os.environ.get("AFSIM_SKILL_DIR", "").strip()
        candidate = Path(override).expanduser() if override else DEFAULT_SKILL_DIR
    if not candidate.is_dir() or not _plain(candidate) or not (candidate / "SKILL.md").is_file():
        raise ValueError(MISSING_SKILL_MSG)
    return candidate


def _safe_parts(rel_path: str) -> list[str]:
    cleaned = rel_path.strip().replace("\\", "/").strip("/")
    if not cleaned:
        return []
    parts = cleaned.split("/")
    for part in parts:
        if part in ("", ".", "..") or any(c in part for c in ":\x00\r\n") or part.startswith("."):
            raise ValueError("Skill 相对路径无效")
    return parts


def _read_text(root: Path, candidate: Path) -> str:
    current = root
    for part in candidate.relative_to(root).parts:
        current = current / part
        if not _plain(current):
            raise ValueError("Skill 路径不允许包含符号链接")
    info = candidate.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_size > MAX_BYTES
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("Skill 文件无法安全读取")
    raw = candidate.read_bytes()
    if b"\x00" in raw:
        raise ValueError("Skill 文件不是有效的文本文件")
    return raw.decode("utf-8-sig")


def list_skill_files(subdir: str = "", base: Path | None = None) -> dict:
    """List text files and subdirectories inside the AFSIM Skill directory."""
    root = skill_root(base)
    parts = _safe_parts(subdir)
    target = root.joinpath(*parts) if parts else root
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("Skill 路径越界") from exc
    if not _plain(target) or not target.is_dir():
        raise ValueError("未找到指定的 Skill 子目录")

    entries = []

    def walk(folder: Path, depth: int):
        if depth > 4:
            return
        with os.scandir(folder) as it:
            for item in sorted(it, key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower())):
                if item.name.startswith(".") or item.is_symlink() or item.is_junction():
                    continue
                is_dir = item.is_dir(follow_symlinks=False)
                item_path = Path(item.path)
                rel = item_path.relative_to(root).as_posix()
                if is_dir:
                    if item.name.lower() in {"scripts", "output"}:
                        continue
                    entries.append({"path": rel, "kind": "dir"})
                    walk(item_path, depth + 1)
                elif item.name.lower().endswith(TEXT_EXTS):
                    entries.append({"path": rel, "kind": "file"})

    walk(target, 0)
    return {"available": True, "root": root.name, "subdir": "/".join(parts), "entries": entries[:120]}


def read_skill_file(
    rel_path: str = "SKILL.md",
    query: str = "",
    start_line: int = 1,
    max_lines: int = 140,
    base: Path | None = None,
) -> dict:
    """Read a bounded slice or query-matched excerpts from one AFSIM Skill document/template."""
    root = skill_root(base)
    parts = _safe_parts(rel_path or "SKILL.md")
    if not parts:
        parts = ["SKILL.md"]
    candidate = root.joinpath(*parts)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("Skill 路径越界") from exc
    if not candidate.name.lower().endswith(TEXT_EXTS):
        raise ValueError("仅支持读取 Skill 文本文件")
    if not candidate.is_file():
        raise ValueError(f"未找到 Skill 文件：{rel_path}")

    content = _read_text(root, candidate)
    lines = content.splitlines()
    total = len(lines)
    rel = candidate.relative_to(root).as_posix()

    needle = query.strip().casefold()
    if needle:
        matched_indices = [i for i, line in enumerate(lines) if needle in line.casefold()]
        if not matched_indices:
            return {
                "ok": True,
                "path": rel,
                "query": query,
                "totalLines": total,
                "matches": 0,
                "content": "",
            }
        # Merge overlapping context windows (+/- 5 lines around each hit)
        windows = []
        for idx in matched_indices[:8]:
            lo, hi = max(0, idx - 5), min(total, idx + 12)
            if windows and lo <= windows[-1][1]:
                windows[-1] = (windows[-1][0], max(windows[-1][1], hi))
            else:
                windows.append((lo, hi))
        chunks = []
        for lo, hi in windows:
            chunks.append("\n".join(f"{n}: {lines[n - 1][:240]}" for n in range(lo + 1, hi + 1)))
        return {
            "ok": True,
            "path": rel,
            "query": query,
            "totalLines": total,
            "matches": len(matched_indices),
            "content": "\n---\n".join(chunks),
        }

    start_line = max(1, int(start_line))
    max_lines = max(1, min(int(max_lines), 220))
    end_line = min(total, start_line + max_lines - 1)
    snippet = "\n".join(f"{n}: {lines[n - 1][:240]}" for n in range(start_line, end_line + 1))
    return {
        "ok": True,
        "path": rel,
        "totalLines": total,
        "startLine": start_line,
        "endLine": end_line,
        "content": snippet,
    }
