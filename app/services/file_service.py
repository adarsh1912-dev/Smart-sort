"""File-manager reveal, CSV export and trash-based duplicate deletion."""

from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path

from app.core.duplicate_detector import DuplicateGroup
from app.database.repository import Repository
from app.utils.file_utils import safe_move, unique_destination, format_timestamp


def reveal_in_file_manager(path: str | Path) -> bool:
    """Open the OS file manager at *path* (file itself where supported)."""
    target = Path(path)
    try:
        if sys.platform.startswith("linux"):
            opener = "xdg-open"
            arg = str(target.parent if target.is_file() else target)
            subprocess.Popen([opener, arg], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif sys.platform.startswith("win"):
            subprocess.Popen(["explorer", f"/select,{target}"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:  # pragma: no cover - unknown platform
            return False
        return True
    except OSError:
        return False


def export_duplicates_csv(groups: list[DuplicateGroup], destination: str | Path) -> Path:
    """Write a per-file duplicate report to *destination* as CSV."""
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["sha256", "size_bytes", "copies_in_group",
                         "wasted_bytes_group", "file_name", "file_path",
                         "last_modified"])
        for group in groups:
            for info in group.files:
                writer.writerow([
                    group.digest, group.size, group.copies, group.wasted_bytes,
                    info.path.name, str(info.path),
                    format_timestamp(info.modified),
                ])
    return dest


def delete_files_to_trash(
    paths: list[Path],
    trash_root: str | Path,
    *,
    repository: Repository | None = None,
    batch_id: str | None = None,
) -> tuple[list[tuple[Path, Path]], list[tuple[Path, str]]]:
    """Move files into the app trash (never permanent deletion).

    Returns ``(moved_pairs, failures)``. Every move is recorded so the
    operation can be undone from Activity History.
    """
    trash = Path(trash_root)
    trash.mkdir(parents=True, exist_ok=True)
    moved: list[tuple[Path, Path]] = []
    failures: list[tuple[Path, str]] = []
    for source in paths:
        source = Path(source)
        try:
            size = source.stat().st_size
        except OSError:
            size = 0
        destination = unique_destination(trash / source.name)
        try:
            safe_move(source, destination)
            moved.append((source, destination))
            if repository is not None:
                repository.record_operation(
                    operation_type="duplicate_delete", status="completed",
                    batch_id=batch_id, source_path=str(source),
                    destination_path=str(destination), size_bytes=size)
        except (OSError, FileExistsError, FileNotFoundError) as exc:
            failures.append((source, str(exc)))
            if repository is not None:
                repository.record_operation(
                    operation_type="duplicate_delete", status="failed",
                    batch_id=batch_id, source_path=str(source),
                    destination_path=str(destination), size_bytes=size,
                    error_message=str(exc))
    return moved, failures
