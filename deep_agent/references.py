"""Read-only, literal search of installed AFSIM documentation and example text."""

import fnmatch
import os
import stat
from pathlib import Path
from typing import Literal

from .module_registry import conflict_warnings_for_query, module_roots

MAX_BYTES = 1024 * 1024
MAX_HITS = 5
Source = Literal["docs", "demos", "modules"]
_CATALOG_CACHE: dict[str, tuple[tuple[tuple[str, int], ...], tuple[Path, ...]]] = {}
_MODULE_EXTS = (".txt", ".rst", ".md", ".wsf", ".inc", ".json")
_DOC_EXTS = (".txt", ".rst", ".md", ".wsf", ".inc")


def _plain(path: Path):
    return not path.is_symlink() and not path.is_junction()


def _sources(base: Path, source: Source):
    if source == "docs":
        root = base / "afsim_doc"
        if not _plain(root) or not _plain(root / "html"):
            return
        sources = root / "html" / "_sources"
        if sources.is_dir() and _plain(sources):
            yield sources
        elif root.is_dir():
            yield root
    elif source == "demos":
        for name in ("afsim_demos", "afsim_demo"):
            root = base / name
            if _plain(root) and root.is_dir():
                yield root
    elif source == "modules":
        yield from module_roots(base=base)
    else:
        raise ValueError("资料类别无效")


def _files(root: Path, exts: tuple[str, ...] = (".txt", ".rst", ".md")):
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink() or entry.is_junction():
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name.lower() not in {"output", "logs", "runs", "build", "_static", "_images"}:
                    yield from _files(Path(entry.path), exts=exts)
            elif entry.name.lower().endswith(exts):
                yield Path(entry.path)


def _dir_fingerprint(root: Path) -> tuple[tuple[str, int], ...]:
    items: list[tuple[str, int]] = []
    try:
        items.append((str(root), root.stat().st_mtime_ns))
        with os.scandir(root) as entries:
            for entry in sorted(entries, key=lambda e: e.name.lower()):
                if entry.name.startswith(".") or entry.is_symlink() or entry.is_junction():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.name.lower() not in {"output", "logs", "runs", "build", "_static", "_images"}:
                        try:
                            items.append((entry.path, Path(entry.path).stat().st_mtime_ns))
                        except OSError:
                            pass
    except OSError:
        pass
    return tuple(items)


def _catalog(root: Path, exts: tuple[str, ...] = (".txt", ".rst", ".md")):
    # File names only, invalidated automatically when top-level/subdir mtimes change.
    key = f"{root}|{','.join(exts)}"
    fp = _dir_fingerprint(root)
    cached = _CATALOG_CACHE.get(key)
    if cached is not None and cached[0] == fp:
        return cached[1]
    result = tuple(_files(root, exts=exts))
    _CATALOG_CACHE[key] = (fp, result)
    return result


def _read(root, path):
    current = root
    for part in path.relative_to(root).parts[:-1]:
        current = current / part
        if not _plain(current):
            return ""
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_size > MAX_BYTES
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        return ""
    with path.open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES or b"\x00" in content:
        return ""
    return content.decode("utf-8-sig")


def search(base: Path, source: Source, query: str):
    term = query.strip().casefold()
    if not 2 <= len(term) <= 100 or any(c in term for c in "\r\n\x00"):
        raise ValueError("请提供 2 至 100 个字符的单行术语")
    roots = list(_sources(base, source))

    def rank(pair):
        _, path = pair
        stem = (
            path.name.lower()
            .removesuffix(".txt")
            .removesuffix(".rst")
            .removesuffix(".md")
            .removesuffix(".json")
        )
        return (0 if stem == term else 1 if term in stem else 2, path.as_posix())

    exts = _MODULE_EXTS if source == "modules" else (".txt", ".rst", ".md")
    hits = []
    files = ((root, path) for root in roots for path in _catalog(root, exts=exts))
    for root, path in sorted(files, key=rank):
        try:
            content = _read(root, path)
        except (OSError, UnicodeDecodeError):
            continue
        if term not in content.casefold():
            continue
        lines = content.splitlines()
        index = next((i for i, line in enumerate(lines) if term in line.casefold()), None)
        if index is None:
            continue
        excerpt = "\n".join(line[:200] for line in lines[max(0, index - 1) : index + 3])
        try:
            rel_display = path.relative_to(base).as_posix()
        except ValueError:
            rel_display = path.relative_to(root).as_posix()
        hits.append({"path": rel_display, "line": index + 1, "excerpt": excerpt})
        if len(hits) == MAX_HITS:
            break
    response = {"available": bool(roots), "source": source, "hits": hits}
    if source in ("docs", "demos"):
        warnings = conflict_warnings_for_query(query, base=base)
        if warnings:
            response["customModuleWarnings"] = warnings
    return response


def _safe_subpath(rel: str) -> list[str]:
    clean = rel.strip().replace("\\", "/").strip("/")
    if not clean:
        return []
    parts = clean.split("/")
    for part in parts:
        if part in ("", ".", "..") or any(c in part for c in ":\x00\r\n") or part.startswith("."):
            raise ValueError("资料相对路径无效")
    return parts


def list_entries(base: Path, source: Source, subdir: str = "", pattern: str = "", limit: int = 40):
    """List subdirectories and text files inside local AFSIM docs or demos."""
    limit = max(1, min(int(limit), 100))
    roots = list(_sources(base, source))
    if not roots:
        return {"available": False, "source": source, "entries": []}
    parts = _safe_subpath(subdir)
    needle = pattern.strip().casefold()
    is_glob = any(ch in needle for ch in "*?[]")

    def matches(rel: str) -> bool:
        if not needle:
            return True
        low = rel.casefold()
        if is_glob:
            return fnmatch.fnmatch(low, needle) or fnmatch.fnmatch(Path(low).name, needle)
        return needle in low

    allowed_exts = _MODULE_EXTS if source == "modules" else _DOC_EXTS
    entries = []
    for root in roots:
        target = root
        try:
            rel_root = root.relative_to(base).parts
        except ValueError:
            rel_root = ()
        # Allow callers to pass either path relative to source root or relative to base
        effective_parts = parts[len(rel_root) :] if rel_root and parts[: len(rel_root)] == list(rel_root) else parts
        valid = True
        for part in effective_parts:
            target = target / part
            if not _plain(target) or not target.is_dir():
                valid = False
                break
        if not valid:
            continue
        def _rel(item_p: Path) -> str:
            try:
                return item_p.relative_to(base).as_posix()
            except ValueError:
                return item_p.relative_to(root).as_posix()
        if is_glob and not effective_parts:
            for item_path in sorted(_catalog(target, exts=allowed_exts), key=lambda p: p.as_posix().lower()):
                rel = _rel(item_path)
                if not matches(rel):
                    continue
                entries.append({"path": rel, "kind": "file"})
                if len(entries) >= limit:
                    return {"available": True, "source": source, "entries": entries, "truncated": True}
            continue
        before = len(entries)
        with os.scandir(target) as it:
            for item in sorted(it, key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower())):
                if item.name.startswith(".") or item.is_symlink() or item.is_junction():
                    continue
                is_dir = item.is_dir(follow_symlinks=False)
                if is_dir and item.name.lower() in {"output", "logs", "runs", "build", "_static", "_images"}:
                    continue
                if not is_dir and not item.name.lower().endswith(allowed_exts):
                    continue
                rel = _rel(Path(item.path))
                if not matches(rel):
                    continue
                entries.append({"path": rel, "kind": "dir" if is_dir else "file"})
                if len(entries) >= limit:
                    return {"available": True, "source": source, "entries": entries, "truncated": True}
        if needle and not effective_parts and len(entries) == before:
            for item_path in sorted(_catalog(target, exts=allowed_exts), key=lambda p: p.as_posix().lower()):
                rel = _rel(item_path)
                if not matches(rel):
                    continue
                entries.append({"path": rel, "kind": "file"})
                if len(entries) >= limit:
                    return {"available": True, "source": source, "entries": entries, "truncated": True}
    return {"available": True, "source": source, "entries": entries, "truncated": False}


def read_excerpt(base: Path, source: Source, rel_path: str, start_line: int = 1, max_lines: int = 120):
    """Read a bounded line slice from one local AFSIM doc or demo file."""
    parts = _safe_subpath(rel_path)
    if not parts:
        raise ValueError("请提供具体的资料文件相对路径")
    start_line = max(1, int(start_line))
    max_lines = max(1, min(int(max_lines), 200))
    roots = list(_sources(base, source))
    if not roots:
        return {"available": False, "source": source, "error": "本地资料目录不存在"}
    allowed_exts = _MODULE_EXTS if source == "modules" else _DOC_EXTS
    for root in roots:
        try:
            rel_root = list(root.relative_to(base).parts)
        except ValueError:
            rel_root = []
        effective_parts = parts[len(rel_root) :] if rel_root and parts[: len(rel_root)] == rel_root else parts
        candidate = root.joinpath(*effective_parts)
        if not candidate.name.lower().endswith(allowed_exts):
            raise ValueError("仅支持读取文本资料文件")
        try:
            candidate.relative_to(root)
        except ValueError:
            continue
        if not candidate.exists():
            continue
        content = _read(root, candidate)
        if not content:
            raise ValueError("无法读取该资料文件（可能过大或非 UTF-8 文本）")
        lines = content.splitlines()
        total = len(lines)
        end_line = min(total, start_line + max_lines - 1)
        snippet = "\n".join(f"{idx}: {lines[idx - 1][:240]}" for idx in range(start_line, end_line + 1))
        try:
            rel_display = candidate.relative_to(base).as_posix()
        except ValueError:
            rel_display = candidate.relative_to(root).as_posix()
        return {
            "available": True,
            "source": source,
            "path": rel_display,
            "totalLines": total,
            "startLine": start_line,
            "endLine": end_line,
            "content": snippet,
        }
    raise ValueError("未找到指定的资料文件")


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description="离线检索本地 AFSIM 文档或示例")
    cli.add_argument("query", help="需要匹配的术语")
    cli.add_argument("--source", choices=("docs", "demos", "modules"), default="docs")
    cli.add_argument("--context", action="store_true", help="显示匹配行的上下文")
    args = cli.parse_args()
    try:
        result = search(Path(__file__).resolve().parent, args.source, args.query)
    except (ValueError, OSError) as error:
        cli.error(str(error))
    if not result["available"]:
        cli.error("本地资料目录不存在或无法访问")
    if not result["hits"]:
        cli.exit(1, "没有找到匹配项\n")
    for hit in result["hits"]:
        print(f"deep_agent/{hit['path']}:{hit['line']}")
        if args.context:
            print(hit["excerpt"], end="\n\n")
