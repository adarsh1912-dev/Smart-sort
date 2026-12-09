"""Filesystem helpers: safe moves, collision naming, hashing, formatting."""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Iterable
from pathlib import Path

TEMP_SUFFIXES = {
    ".tmp", ".part", ".crdownload", ".download", ".swp", ".swo", ".busy",
}


def human_size(num_bytes: int) -> str:
    """Format a byte count using binary units (e.g. ``1.25 MB``)."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if size < 1024 or unit == "PB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} PB"  # pragma: no cover - unreachable


def is_within(path: Path, parent: Path) -> bool:
    """True when *path* equals *parent* or lives underneath it."""
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except (ValueError, OSError):
        return False


def unique_destination(destination: Path, reserved: Iterable[Path] = ()) -> Path:
    """Return a non-colliding variant of *destination*.

    Collisions (against the filesystem or names already reserved by a plan
    built earlier in the same batch) are resolved as ``name (1).ext``,
    ``name (2).ext`` … Existing files are never overwritten.
    """
    taken = {Path(p).resolve() for p in reserved}
    try:
        resolved = destination.resolve()
    except OSError:
        resolved = destination

    if not destination.exists() and resolved not in taken:
        return destination

    stem, suffix = destination.stem, destination.suffix
    counter = 1
    while True:
        candidate = destination.with_name(f"{stem} ({counter}){suffix}")
        try:
            candidate_resolved = candidate.resolve()
        except OSError:
            candidate_resolved = candidate
        if not candidate.exists() and candidate_resolved not in taken:
            return candidate
        counter += 1


def safe_move(source: Path, destination: Path) -> Path:
    """Move *source* to *destination* without ever overwriting.

    Raises:
        FileExistsError: if *destination* already exists.
        FileNotFoundError: if *source* no longer exists.
    """
    source = Path(source)
    destination = Path(destination)
    if not source.exists():
        raise FileNotFoundError(f"Source no longer exists: {source}")
    if destination.exists():
        raise FileExistsError(f"Destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # shutil.move handles cross-filesystem copies; verify the result landed.
    shutil.move(str(source), str(destination))
    if not destination.exists():  # pragma: no cover - shutil raises first
        raise OSError(f"Move failed, destination missing: {destination}")
    return destination


def sha256_hash(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute the SHA-256 hex digest of a file, streaming in chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_temp_file(path: Path) -> bool:
    """Heuristic for editor/browser temporary files that are still writing."""
    name = Path(path).name
    if name.startswith((".~", "~")) or name.endswith(("~", ".tmp")):
        return True
    return Path(path).suffix.lower() in TEMP_SUFFIXES


def format_timestamp(epoch_seconds: float) -> str:
    """Format epoch seconds as ``YYYY-MM-DD HH:MM:SS`` (local time)."""
    import time

    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(epoch_seconds))
