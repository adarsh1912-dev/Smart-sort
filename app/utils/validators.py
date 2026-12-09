"""Input validation for user-supplied paths and extension mappings."""

from __future__ import annotations

import re
from pathlib import Path

_EXTENSION_RE = re.compile(r"^[a-z0-9]+$")


def validate_directory(path: str | Path, *, must_exist: bool = True) -> Path:
    """Validate that *path* is a directory; return the resolved Path.

    Raises:
        ValueError: for empty input, a missing directory (when required),
            or a path that exists but is not a directory.
    """
    if path is None or str(path).strip() == "":
        raise ValueError("Directory path is empty.")
    resolved = Path(path).expanduser()
    if must_exist and not resolved.exists():
        raise ValueError(f"Directory does not exist: {resolved}")
    if resolved.exists() and not resolved.is_dir():
        raise ValueError(f"Path is not a directory: {resolved}")
    return resolved.resolve() if resolved.exists() else resolved.absolute()


def normalize_extensions(extensions: list) -> list[str]:
    """Normalise a list of extensions (lowercase, no leading dot)."""
    cleaned: list[str] = []
    for ext in extensions:
        value = str(ext).strip().lower().lstrip(".")
        if not value:
            continue
        if not _EXTENSION_RE.match(value):
            raise ValueError(f"Invalid file extension: {ext!r}")
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


def validate_category_map(data) -> dict[str, list[str]]:
    """Validate a custom category mapping: ``{category: [extensions]}``.

    Raises:
        ValueError: if the structure or any extension is invalid.
    """
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Category mappings must be a JSON object of category -> extensions.")
    validated: dict[str, list[str]] = {}
    for category, extensions in data.items():
        name = str(category).strip()
        if not name:
            raise ValueError("Category names must not be empty.")
        if not isinstance(extensions, (list, tuple)):
            raise ValueError(f"Extensions for '{name}' must be a list.")
        validated[name] = normalize_extensions(list(extensions))
    return validated


def validate_date_string(value: str) -> str:
    """Validate a ``YYYY-MM-DD`` date string (empty string passes through)."""
    text = (value or "").strip()
    if not text:
        return ""
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        raise ValueError(f"Invalid date '{value}' — expected YYYY-MM-DD.")
    import datetime

    try:
        datetime.date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Invalid date '{value}' — expected YYYY-MM-DD.") from exc
    return text
