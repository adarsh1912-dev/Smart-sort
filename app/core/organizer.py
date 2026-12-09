"""Safe organisation: preview planning and collision-proof execution."""

from __future__ import annotations

import threading
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.core.scanner import FileInfo, ScanResult
from app.database.repository import Repository
from app.utils.file_utils import is_within, safe_move, unique_destination


@dataclass(frozen=True)
class PlannedMove:
    source: Path
    destination: Path
    category: str
    size: int


@dataclass
class OrganizationPlan:
    destination_root: Path
    moves: list[PlannedMove] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    @property
    def category_counts(self) -> Counter:
        return Counter(m.category for m in self.moves)

    @property
    def total_bytes(self) -> int:
        return sum(m.size for m in self.moves)


@dataclass
class OrganizeResult:
    batch_id: str
    moved: list[PlannedMove] = field(default_factory=list)
    failed: list[tuple[PlannedMove, str]] = field(default_factory=list)
    cancelled: bool = False


def build_plan(
    scan: ScanResult,
    destination_root: str | Path,
) -> OrganizationPlan:
    """Build a move plan grouping files into category folders.

    Destination collisions are resolved against both the filesystem and
    destinations already reserved earlier in this plan. Files already inside
    the destination tree are skipped (no self-organisation).
    """
    dest_root = Path(destination_root).expanduser().resolve()
    plan = OrganizationPlan(destination_root=dest_root)
    reserved: list[Path] = []
    # Organising in place (destination == scan root, used by the directory
    # monitor) must still move root-level files into category subfolders,
    # while files already inside a category folder are left alone. When the
    # destination is a different tree, anything inside it is skipped so a
    # scan can never organise the destination into itself.
    in_place = dest_root == Path(scan.root).resolve()
    for info in scan.files:
        if is_within(info.path, dest_root):
            if not in_place:
                plan.skipped.append(f"Already inside destination: {info.path}")
                continue
            relative = Path(info.path).resolve().relative_to(dest_root)
            if len(relative.parts) > 1 and relative.parts[0] == info.category:
                plan.skipped.append(f"Already organised: {info.path}")
                continue
        desired = dest_root / info.category / info.path.name
        destination = unique_destination(desired, reserved)
        if destination.resolve() == Path(info.path).resolve():
            plan.skipped.append(f"Already at destination: {info.path}")
            continue
        reserved.append(destination)
        plan.moves.append(PlannedMove(
            source=info.path, destination=destination,
            category=info.category, size=info.size))
    return plan


def organize_files(
    scan: ScanResult,
    destination_root: str | Path,
    *,
    repository: Repository | None = None,
    cancellation: threading.Event | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> OrganizeResult:
    """Plan and execute an organisation, recording every outcome."""
    plan = build_plan(scan, destination_root)
    return execute_plan(
        plan, repository=repository, cancellation=cancellation,
        progress_callback=progress_callback)


def execute_plan(
    plan: OrganizationPlan,
    *,
    repository: Repository | None = None,
    cancellation: threading.Event | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> OrganizeResult:
    """Execute a plan. Never overwrites; failures are recorded, not fatal."""
    batch_id = uuid.uuid4().hex[:16]
    result = OrganizeResult(batch_id=batch_id)
    total = len(plan.moves)
    for index, move in enumerate(plan.moves, start=1):
        if cancellation is not None and cancellation.is_set():
            result.cancelled = True
            break
        try:
            safe_move(move.source, move.destination)
            result.moved.append(move)
            if repository is not None:
                repository.record_operation(
                    operation_type="move", status="completed", batch_id=batch_id,
                    source_path=str(move.source),
                    destination_path=str(move.destination),
                    category=move.category, size_bytes=move.size)
        except (OSError, FileExistsError, FileNotFoundError) as exc:
            message = str(exc)
            actual = PlannedMove(move.source, move.destination,
                                   move.category, move.size)
            result.failed.append((actual, message))
            if repository is not None:
                repository.record_operation(
                    operation_type="move", status="failed", batch_id=batch_id,
                    source_path=str(move.source),
                    destination_path=str(move.destination),
                    category=move.category, size_bytes=move.size,
                    error_message=message)
        if progress_callback is not None:
            progress_callback(index, total)
    return result


def plan_for_files(files: list[FileInfo], destination_root: str | Path) -> OrganizationPlan:
    """Convenience wrapper used by the directory monitor."""
    scan = ScanResult(root=Path(destination_root), files=list(files))
    return build_plan(scan, destination_root)
