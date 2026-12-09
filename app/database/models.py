"""Dataclass models mirroring the SQLite tables."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Operation:
    id: int
    batch_id: str | None
    operation_type: str
    source_path: str | None
    destination_path: str | None
    category: str | None
    size_bytes: int
    status: str
    error_message: str | None
    created_at: str

    @classmethod
    def from_row(cls, row) -> "Operation":
        return cls(
            id=row["id"],
            batch_id=row["batch_id"],
            operation_type=row["operation_type"],
            source_path=row["source_path"],
            destination_path=row["destination_path"],
            category=row["category"],
            size_bytes=row["size_bytes"],
            status=row["status"],
            error_message=row["error_message"],
            created_at=row["created_at"],
        )


@dataclass
class MonitoredDirectory:
    id: int
    path: str
    auto_organize: bool
    recursive: bool
    enabled: bool
    created_at: str

    @classmethod
    def from_row(cls, row) -> "MonitoredDirectory":
        return cls(
            id=row["id"],
            path=row["path"],
            auto_organize=bool(row["auto_organize"]),
            recursive=bool(row["recursive"]),
            enabled=bool(row["enabled"]),
            created_at=row["created_at"],
        )
