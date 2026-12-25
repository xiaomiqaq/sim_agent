"""Read-only, literal search of installed AFSIM documentation and example text."""

import os
import stat
from functools import lru_cache
from pathlib import Path
from typing import Literal

MAX_BYTES = 1024 * 1024
MAX_HITS = 5
Source = Literal["docs", "demos"]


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
    else:
        raise ValueError("资料类别无效")


def _files(root: Path):
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink() or entry.is_junction():
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name.lower() not in {"output", "logs", "runs", "build", "_static", "_images"}:
                    yield from _files(Path(entry.path))
            elif entry.name.lower().endswith((".txt", ".rst", ".md")):
                yield Path(entry.path)


@lru_cache(maxsize=3)
def _catalog(root: Path):
    # File names only. Recheck the path on opening and never cache the contents.
    return tuple(_files(root))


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
        stem = path.name.lower().removesuffix(".txt").removesuffix(".rst").removesuffix(".md")
        return (0 if stem == term else 1 if term in stem else 2, path.as_posix())

    hits = []
    files = ((root, path) for root in roots for path in _catalog(root))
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
        hits.append({"path": path.relative_to(base).as_posix(), "line": index + 1, "excerpt": excerpt})
        if len(hits) == MAX_HITS:
            break
    return {"available": bool(roots), "source": source, "hits": hits}


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description="离线检索本地 AFSIM 文档或示例")
    cli.add_argument("query", help="需要匹配的术语")
    cli.add_argument("--source", choices=("docs", "demos"), default="docs")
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
