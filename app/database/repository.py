"""Repository: all SQL for SmartSort (parameterised queries only)."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from app.database.db import get_connection, init_db
from app.database.models import MonitoredDirectory, Operation


class Repository:
    """Thread-safe data access; a fresh connection is used per operation."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        init_db(self.db_path)

    # -- settings ---------------------------------------------------------
    def set_setting(self, key: str, value) -> None:
        conn = get_connection(self.db_path)
        try:
            conn.execute(
                "INSERT INTO settings(key, value, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
                (key, json.dumps(value)),
            )
            conn.commit()
        finally:
            conn.close()

    def get_setting(self, key: str, default=None):
        conn = get_connection(self.db_path)
        try:
            row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return json.loads(row["value"]) if row else default
        finally:
            conn.close()

    def get_all_settings(self) -> dict:
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            return {r["key"]: json.loads(r["value"]) for r in rows}
        finally:
            conn.close()

    # -- operations -------------------------------------------------------
    def record_operation(
        self, *, operation_type: str, status: str, batch_id: str | None = None,
        source_path: str | None = None, destination_path: str | None = None,
        category: str | None = None, size_bytes: int = 0,
        error_message: str | None = None,
    ) -> int:
        conn = get_connection(self.db_path)
        try:
            cursor = conn.execute(
                "INSERT INTO operations(batch_id, operation_type, source_path, "
                "destination_path, category, size_bytes, status, error_message) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (batch_id, operation_type, source_path, destination_path,
                 category, size_bytes, status, error_message),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)
        finally:
            conn.close()

    def update_operation_status(self, operation_id: int, status: str,
                                error_message: str | None = None) -> None:
        conn = get_connection(self.db_path)
        try:
            conn.execute(
                "UPDATE operations SET status=?, error_message=? WHERE id=?",
                (status, error_message, operation_id),
            )
            conn.commit()
        finally:
            conn.close()

    def _operation_filters(self, search, operation_type, status,
                           date_from, date_to) -> tuple[str, list]:
        clauses: list[str] = []
        params: list = []
        if search:
            clauses.append("(source_path LIKE ? OR destination_path LIKE ?)")
            params += [f"%{search}%", f"%{search}%"]
        if operation_type and operation_type != "All":
            clauses.append("operation_type=?")
            params.append(operation_type)
        if status:
            clauses.append("status=?")
            params.append(status)
        if date_from:
            clauses.append("date(created_at) >= date(?)")
            params.append(date_from)
        if date_to:
            clauses.append("date(created_at) <= date(?)")
            params.append(date_to)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    def get_operations(self, *, search: str = "", operation_type: str = "All",
                       status: str | None = None, date_from: str = "",
                       date_to: str = "", limit: int = 50, offset: int = 0,
                       ascending: bool = False) -> list[Operation]:
        where, params = self._operation_filters(
            search, operation_type, status, date_from, date_to)
        order = "ASC" if ascending else "DESC"
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                f"SELECT * FROM operations {where} ORDER BY created_at {order}, id {order} "
                "LIMIT ? OFFSET ?",
                [*params, int(limit), int(offset)],
            ).fetchall()
            return [Operation.from_row(r) for r in rows]
        finally:
            conn.close()

    def count_operations(self, *, search: str = "", operation_type: str = "All",
                         status: str | None = None, date_from: str = "",
                         date_to: str = "") -> int:
        where, params = self._operation_filters(
            search, operation_type, status, date_from, date_to)
        conn = get_connection(self.db_path)
        try:
            row = conn.execute(
                f"SELECT COUNT(*) AS n FROM operations {where}", params).fetchone()
            return int(row["n"])
        finally:
            conn.close()

    def get_operations_by_batch(self, batch_id: str) -> list[Operation]:
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM operations WHERE batch_id=? ORDER BY id ASC",
                (batch_id,)).fetchall()
            return [Operation.from_row(r) for r in rows]
        finally:
            conn.close()

    def get_last_move_batch_id(self) -> str | None:
        conn = get_connection(self.db_path)
        try:
            row = conn.execute(
                "SELECT batch_id FROM operations WHERE operation_type='move' "
                "AND status='completed' AND batch_id IS NOT NULL "
                "ORDER BY id DESC LIMIT 1").fetchone()
            return row["batch_id"] if row else None
        finally:
            conn.close()

    def clear_history(self) -> None:
        conn = get_connection(self.db_path)
        try:
            conn.execute("DELETE FROM operations")
            conn.execute("DELETE FROM scan_history")
            conn.commit()
        finally:
            conn.close()

    # -- monitored directories ---------------------------------------------
    def add_monitored_directory(self, path: str, *, auto_organize: bool = False,
                                recursive: bool = False, enabled: bool = True) -> int:
        conn = get_connection(self.db_path)
        try:
            cursor = conn.execute(
                "INSERT INTO monitored_directories(path, auto_organize, recursive, enabled) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(path) DO UPDATE SET "
                "auto_organize=excluded.auto_organize, recursive=excluded.recursive, "
                "enabled=excluded.enabled",
                (path, int(auto_organize), int(recursive), int(enabled)),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)
        finally:
            conn.close()

    def remove_monitored_directory(self, path: str) -> None:
        conn = get_connection(self.db_path)
        try:
            conn.execute("DELETE FROM monitored_directories WHERE path=?", (path,))
            conn.commit()
        finally:
            conn.close()

    def list_monitored_directories(self) -> list[MonitoredDirectory]:
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                "SELECT * FROM monitored_directories ORDER BY path").fetchall()
            return [MonitoredDirectory.from_row(r) for r in rows]
        finally:
            conn.close()

    # -- scan history -------------------------------------------------------
    def record_scan(self, *, root_path: str, files_found: int, total_bytes: int,
                    duplicates_found: int = 0, duration_ms: int = 0,
                    category_breakdown: dict | None = None) -> int:
        conn = get_connection(self.db_path)
        try:
            cursor = conn.execute(
                "INSERT INTO scan_history(root_path, files_found, total_bytes, "
                "duplicates_found, duration_ms, category_breakdown) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (root_path, files_found, total_bytes, duplicates_found,
                 duration_ms, json.dumps(category_breakdown or {})),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)
        finally:
            conn.close()

    def latest_category_breakdown(self) -> dict:
        conn = get_connection(self.db_path)
        try:
            row = conn.execute(
                "SELECT category_breakdown FROM scan_history "
                "ORDER BY id DESC LIMIT 1").fetchone()
            if not row or not row["category_breakdown"]:
                return {}
            try:
                return json.loads(row["category_breakdown"])
            except (TypeError, ValueError):
                return {}
        finally:
            conn.close()

    # -- dashboard aggregates ------------------------------------------------
    def dashboard_stats(self) -> dict:
        conn = get_connection(self.db_path)
        try:
            scanned = conn.execute(
                "SELECT COALESCE(SUM(files_found),0) AS n, "
                "COALESCE(SUM(total_bytes),0) AS b, "
                "COALESCE(SUM(duplicates_found),0) AS d FROM scan_history").fetchone()
            organized = conn.execute(
                "SELECT COUNT(*) AS n FROM operations WHERE operation_type='move' "
                "AND status IN ('completed','undone')").fetchone()
            monitored = conn.execute(
                "SELECT COUNT(*) AS n FROM monitored_directories").fetchone()
            category_counts: Counter = Counter()
            category_bytes: Counter = Counter()
            for row in conn.execute(
                    "SELECT category_breakdown FROM scan_history").fetchall():
                try:
                    breakdown = json.loads(row["category_breakdown"] or "{}")
                except (TypeError, ValueError):
                    continue
                for category, data in breakdown.items():
                    if isinstance(data, dict):
                        category_counts[category] += int(data.get("files", 0))
                        category_bytes[category] += int(data.get("bytes", 0))
            return {
                "total_files_scanned": int(scanned["n"]),
                "total_storage_analyzed": int(scanned["b"]),
                "total_duplicates_detected": int(scanned["d"]),
                "total_files_organized": int(organized["n"]),
                "monitored_directories": int(monitored["n"]),
                "category_files": dict(category_counts),
                "category_bytes": dict(category_bytes),
            }
        finally:
            conn.close()

    def recent_operations(self, limit: int = 8) -> list[Operation]:
        return self.get_operations(limit=limit)

    def activity_by_day(self, days: int = 14) -> dict[str, int]:
        conn = get_connection(self.db_path)
        try:
            rows = conn.execute(
                "SELECT date(created_at) AS day, COUNT(*) AS n FROM operations "
                "WHERE date(created_at) >= date('now', ?) "
                "GROUP BY date(created_at) ORDER BY day",
                (f"-{int(days)} days",)).fetchall()
            return {r["day"]: int(r["n"]) for r in rows}
        finally:
            conn.close()
