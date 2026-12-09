"""Undo for recorded move/delete operations, with conflict policies."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.database.models import Operation
from app.database.repository import Repository
from app.utils.file_utils import safe_move, unique_destination

# Operation types that can be reversed by moving the file back.
UNDOABLE_TYPES = ("move", "duplicate_delete")
POLICY_SKIP = "skip"
POLICY_RENAME = "rename"


@dataclass(frozen=True)
class UndoMove:
    operation_id: int
    from_path: Path
    to_path: Path
    category: str | None
    size: int


@dataclass
class UndoPlan:
    batch_id: str
    moves: list[UndoMove] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


@dataclass
class UndoResult:
    batch_id: str
    restored: list[UndoMove] = field(default_factory=list)
    failed: list[tuple[UndoMove, str]] = field(default_factory=list)
    cancelled: bool = False


def plan_undo(operations: list[Operation], *, conflict_policy: str = POLICY_SKIP) -> UndoPlan:
    """Plan reversal of *operations* (one batch). Never plans an overwrite."""
    if conflict_policy not in (POLICY_SKIP, POLICY_RENAME):
        raise ValueError(f"Unknown conflict policy: {conflict_policy}")
    batch_id = operations[0].batch_id if operations else ""
    plan = UndoPlan(batch_id=batch_id or "")
    reserved: list[Path] = []
    for op in operations:
        if op.operation_type not in UNDOABLE_TYPES or op.status != "completed":
            continue
        if not op.source_path or not op.destination_path:
            plan.skipped.append(f"Operation {op.id}: missing paths, cannot undo.")
            continue
        current = Path(op.destination_path)
        original = Path(op.source_path)
        if not current.exists():
            plan.skipped.append(f"Operation {op.id}: file no longer at {current}.")
            continue
        target = original
        if original.exists():
            if conflict_policy == POLICY_SKIP:
                plan.skipped.append(
                    f"Operation {op.id}: original location occupied by {original}.")
                continue
            target = unique_destination(original, reserved)
        reserved.append(target)
        plan.moves.append(UndoMove(
            operation_id=op.id, from_path=current, to_path=target,
            category=op.category, size=op.size_bytes))
    return plan


def execute_undo(
    plan: UndoPlan,
    *,
    repository: Repository | None = None,
    cancellation: threading.Event | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> UndoResult:
    """Execute an undo plan; originals are marked ``undone`` only on success."""
    result = UndoResult(batch_id=uuid.uuid4().hex[:16])
    total = len(plan.moves)
    for index, move in enumerate(plan.moves, start=1):
        if cancellation is not None and cancellation.is_set():
            result.cancelled = True
            break
        try:
            safe_move(move.from_path, move.to_path)
            result.restored.append(move)
            if repository is not None:
                repository.record_operation(
                    operation_type="undo", status="completed",
                    batch_id=result.batch_id, source_path=str(move.from_path),
                    destination_path=str(move.to_path),
                    category=move.category, size_bytes=move.size)
                repository.update_operation_status(move.operation_id, "undone")
        except (OSError, FileExistsError, FileNotFoundError) as exc:
            message = str(exc)
            result.failed.append((move, message))
            if repository is not None:
                repository.record_operation(
                    operation_type="undo", status="failed",
                    batch_id=result.batch_id, source_path=str(move.from_path),
                    destination_path=str(move.to_path),
                    category=move.category, size_bytes=move.size,
                    error_message=message)
        if progress_callback is not None:
            progress_callback(index, total)
    return result


def undo_batch(batch_id: str, repository: Repository,
               *, conflict_policy: str = POLICY_SKIP) -> tuple[UndoPlan, UndoResult]:
    """Convenience: load a batch, plan and execute its undo."""
    operations = repository.get_operations_by_batch(batch_id)
    plan = plan_undo(operations, conflict_policy=conflict_policy)
    return plan, execute_undo(plan, repository=repository)
