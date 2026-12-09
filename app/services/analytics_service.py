"""Storage analytics computed from real scan results."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from app.core.scanner import FileInfo, ScanResult, scan_directory


@dataclass
class AnalyticsReport:
    root: Path
    total_files: int = 0
    total_bytes: int = 0
    category_files: Counter = field(default_factory=Counter)
    category_bytes: Counter = field(default_factory=Counter)
    extension_files: Counter = field(default_factory=Counter)
    extension_bytes: Counter = field(default_factory=Counter)
    largest_files: list[FileInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @classmethod
    def from_files(cls, root: Path, files: Iterable[FileInfo],
                   errors: list[str] | None = None) -> "AnalyticsReport":
        report = cls(root=Path(root), errors=list(errors or []))
        file_list = list(files)
        report.total_files = len(file_list)
        report.largest_files = sorted(
            file_list, key=lambda f: f.size, reverse=True)[:10]
        for info in file_list:
            report.total_bytes += info.size
            report.category_files[info.category] += 1
            report.category_bytes[info.category] += info.size
            ext_key = info.extension or "(no extension)"
            report.extension_files[ext_key] += 1
            report.extension_bytes[ext_key] += info.size
        return report

    @classmethod
    def from_scan(cls, scan: ScanResult) -> "AnalyticsReport":
        return cls.from_files(scan.root, scan.files, scan.errors)


def analyze_directory(root: str | Path, *, recursive: bool = False,
                      category_map: dict[str, list[str]] | None = None,
                      cancellation=None, progress_callback=None) -> AnalyticsReport:
    scan = scan_directory(
        root, category_map=category_map, recursive=recursive,
        cancellation=cancellation, progress_callback=progress_callback)
    return AnalyticsReport.from_scan(scan)
