"""Directory scanning and file categorisation."""

from __future__ import annotations

import os
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from app.config import FALLBACK_CATEGORY, build_extension_index
from app.utils.file_utils import is_within
from app.utils.validators import validate_directory


@dataclass(frozen=True)
class FileInfo:
    path: Path
    size: int
    modified: float
    extension: str
    category: str


@dataclass
class ScanResult:
    root: Path
    files: list[FileInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    recursive: bool = False
    cancelled: bool = False

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def category_counts(self) -> Counter:
        return Counter(f.category for f in self.files)

    def category_breakdown(self) -> dict[str, dict[str, int]]:
        breakdown: dict[str, dict[str, int]] = {}
        for info in self.files:
            entry = breakdown.setdefault(info.category, {"files": 0, "bytes": 0})
            entry["files"] += 1
            entry["bytes"] += info.size
        return breakdown


def categorize(path: Path, extension_index: dict[str, str]) -> str:
    ext = Path(path).suffix.lower().lstrip(".")
    return extension_index.get(ext, FALLBACK_CATEGORY)


def scan_directory(
    root: str | Path,
    *,
    category_map: dict[str, list[str]] | None = None,
    recursive: bool = False,
    exclude_paths: Iterable[str | Path] | None = None,
    skip_symlinks: bool = True,
    cancellation: threading.Event | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> ScanResult:
    """Scan a directory (non-recursively by default).

    Per-file errors (permissions, vanishing files) are collected in
    ``result.errors`` instead of aborting the scan. Paths under any of
    *exclude_paths* are skipped, preventing self-organising scans.
    """
    root_path = validate_directory(root)
    extension_index = build_extension_index(category_map)
    excludes = [Path(p).expanduser().resolve() for p in (exclude_paths or []) if str(p).strip()]
    result = ScanResult(root=root_path, recursive=recursive)

    def excluded(path: Path) -> bool:
        return any(is_within(path, excluded_dir) for excluded_dir in excludes)

    # Stack of directories to visit; one level unless recursive.
    pending: list[Path] = [root_path]
    seen_dirs: set[Path] = set()
    while pending:
        if cancellation is not None and cancellation.is_set():
            result.cancelled = True
            break
        current = pending.pop()
        if current in seen_dirs or excluded(current):
            continue
        seen_dirs.add(current)
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name.lower())
        except OSError as exc:
            result.errors.append(f"Cannot read directory {current}: {exc.strerror or exc}")
            continue
        for entry in entries:
            if cancellation is not None and cancellation.is_set():
                result.cancelled = True
                break
            try:
                entry_path = Path(entry.path)
                is_link = entry.is_symlink()
                if entry.is_dir(follow_symlinks=False):
                    if recursive and not (skip_symlinks and is_link):
                        if not excluded(entry_path):
                            pending.append(entry_path)
                    continue
                if skip_symlinks and is_link:
                    continue
                if not entry.is_file(follow_symlinks=False) and not (
                        is_link and entry.is_file(follow_symlinks=True)):
                    continue
                if excluded(entry_path):
                    continue
                stat = entry.stat(follow_symlinks=not skip_symlinks)
            except OSError as exc:
                result.errors.append(f"Cannot stat {entry.path}: {exc.strerror or exc}")
                continue
            result.files.append(FileInfo(
                path=entry_path,
                size=stat.st_size,
                modified=stat.st_mtime,
                extension=entry_path.suffix.lower().lstrip("."),
                category=categorize(entry_path, extension_index),
            ))
            if progress_callback is not None:
                progress_callback(len(result.files))
    result.files.sort(key=lambda f: str(f.path).lower())
    return result


def scan_duration_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
