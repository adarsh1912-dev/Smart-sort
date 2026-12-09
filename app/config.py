"""Application configuration: paths, default categories and settings."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Default file categories (extension -> category). Keys are category names,
# values are lowercase extensions without a leading dot.
# ---------------------------------------------------------------------------
DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "Images": ["jpg", "jpeg", "png", "gif", "webp", "svg", "bmp", "tiff"],
    "Documents": ["pdf", "doc", "docx", "txt", "rtf", "odt"],
    "Spreadsheets": ["xls", "xlsx", "csv", "ods"],
    "Presentations": ["ppt", "pptx", "odp"],
    "Videos": ["mp4", "mkv", "avi", "mov", "webm"],
    "Audio": ["mp3", "wav", "flac", "aac", "ogg"],
    "Archives": ["zip", "rar", "7z", "tar", "gz"],
    "Code": [
        "py", "js", "ts", "jsx", "tsx", "html", "css",
        "java", "cpp", "c", "go", "rs",
    ],
    "Executables": ["exe", "msi", "deb", "rpm", "appimage"],
    "Others": [],
}

FALLBACK_CATEGORY = "Others"


def build_extension_index(
    category_map: dict[str, list[str]] | None = None,
) -> dict[str, str]:
    """Return a mapping of extension (lowercase, no dot) -> category name."""
    mapping = category_map if category_map is not None else DEFAULT_CATEGORIES
    index: dict[str, str] = {}
    for category, extensions in mapping.items():
        for ext in extensions:
            index[str(ext).lower().lstrip(".")] = category
    return index


def effective_category_map(
    custom: dict[str, list[str]] | None,
) -> dict[str, list[str]]:
    """Merge user customisations over the defaults.

    A customised extension is removed from whichever default category held
    it, so each extension belongs to exactly one category.
    """
    merged: dict[str, list[str]] = {
        category: list(exts) for category, exts in DEFAULT_CATEGORIES.items()
    }
    if not custom:
        return merged

    customised: set[str] = set()
    for extensions in custom.values():
        for ext in extensions:
            customised.add(str(ext).lower().lstrip("."))

    for category in merged:
        merged[category] = [e for e in merged[category] if e not in customised]

    for category, extensions in custom.items():
        cleaned = [str(e).lower().lstrip(".") for e in extensions if str(e).strip()]
        if category in merged:
            merged[category] = sorted(set(merged[category]) | set(cleaned))
        else:
            merged[category] = cleaned
    return merged


def default_settings() -> dict:
    """Factory settings, persisted in SQLite and merged with stored values."""
    return {
        "default_scan_directory": "",
        "default_destination_directory": "",
        "recursive_scanning": False,
        "auto_organize": False,
        "monitor_recursive": False,
        "theme": "Dark",
        "confirm_before_organize": True,
        "confirm_before_delete": True,
        "custom_category_map": {},
    }


@dataclass(frozen=True)
class AppPaths:
    """Resolved locations for runtime data (database, logs, trash)."""

    project_root: Path
    data_dir: Path
    db_path: Path
    log_path: Path
    trash_dir: Path

    @classmethod
    def from_environment(cls) -> "AppPaths":
        project_root = Path(__file__).resolve().parent.parent
        env_dir = os.environ.get("SMARTSORT_DATA_DIR")
        data_dir = Path(env_dir).expanduser().resolve() if env_dir else project_root / "data"
        logs_dir = Path(os.environ.get("SMARTSORT_LOG_DIR", str(project_root / "logs"))).expanduser()
        trash_dir = Path(os.environ.get("SMARTSORT_TRASH_DIR", str(data_dir / "trash"))).expanduser()
        return cls(
            project_root=project_root,
            data_dir=data_dir,
            db_path=data_dir / "smartsort.db",
            log_path=logs_dir / "app.log",
            trash_dir=trash_dir,
        )

    def ensure_directories(self) -> None:
        for directory in (self.data_dir, self.log_path.parent, self.trash_dir):
            directory.mkdir(parents=True, exist_ok=True)
