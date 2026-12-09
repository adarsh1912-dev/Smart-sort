"""Duplicate detection: size pre-filtering followed by SHA-256 hashing.

Files with unique sizes can never be duplicates, so only size groups with
more than one member are hashed — an important optimisation on large trees.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from app.core.scanner import FileInfo, ScanResult, scan_directory
from app.utils.file_utils import sha256_hash


@dataclass
class DuplicateGroup:
    digest: str
    size: int
    files: list[FileInfo] = field(default_factory=list)

    @property
    def copies(self) -> int:
        return len(self.files)

    @property
    def wasted_bytes(self) -> int:
        """Storage reclaimable while keeping one copy."""
        return self.size * max(0, self.copies - 1)


@dataclass
class DuplicateResult:
    groups: list[DuplicateGroup] = field(default_factory=list)
    scanned_files: int = 0
    hashed_files: int = 0
    errors: list[str] = field(default_factory=list)
    cancelled: bool = False

    @property
    def duplicate_copies(self) -> int:
        return sum(g.copies - 1 for g in self.groups)

    @property
    def total_wasted_bytes(self) -> int:
        return sum(g.wasted_bytes for g in self.groups)


def _stat_signature(path: Path) -> tuple[int, float] | None:
    try:
        stat = path.stat()
        return stat.st_size, stat.st_mtime
    except OSError:
        return None


def detect_duplicates(
    files: Iterable[FileInfo],
    *,
    cancellation: threading.Event | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> DuplicateResult:
    """Find duplicate groups among *files* using size + SHA-256."""
    file_list = list(files)
    result = DuplicateResult(scanned_files=len(file_list))

    by_size: dict[int, list[FileInfo]] = defaultdict(list)
    for info in file_list:
        by_size[info.size].append(info)

    candidates = [info for group in by_size.values() if len(group) > 1 for info in group]
    by_hash: dict[tuple[int, str], list[FileInfo]] = defaultdict(list)

    for index, info in enumerate(candidates, start=1):
        if cancellation is not None and cancellation.is_set():
            result.cancelled = True
            break
        before = _stat_signature(info.path)
        if before is None:
            result.errors.append(f"Cannot read (missing/unreadable): {info.path}")
            continue
        try:
            digest = sha256_hash(info.path)
        except OSError as exc:
            result.errors.append(f"Cannot hash {info.path}: {exc.strerror or exc}")
            continue
        after = _stat_signature(info.path)
        if after != before:
            result.errors.append(f"File changed during scan, skipped: {info.path}")
            continue
        result.hashed_files += 1
        by_hash[(info.size, digest)].append(info)
        if progress_callback is not None:
            progress_callback(index, len(candidates))

    result.groups = [
        DuplicateGroup(digest=digest, size=size,
                       files=sorted(members, key=lambda f: str(f.path).lower()))
        for (size, digest), members in by_hash.items() if len(members) > 1
    ]
    result.groups.sort(key=lambda g: (-g.wasted_bytes, str(g.files[0].path)))
    return result


def detect_duplicates_in_directory(
    root: str | Path,
    *,
    category_map: dict[str, list[str]] | None = None,
    recursive: bool = True,
    cancellation: threading.Event | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> tuple[ScanResult, DuplicateResult]:
    """Scan *root* then detect duplicates; returns both results."""
    scan = scan_directory(
        root, category_map=category_map, recursive=recursive,
        cancellation=cancellation)
    duplicates = detect_duplicates(
        scan.files, cancellation=cancellation,
        progress_callback=progress_callback)
    duplicates.errors = scan.errors + duplicates.errors
    duplicates.cancelled = duplicates.cancelled or scan.cancelled
    return scan, duplicates
