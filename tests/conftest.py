"""Shared pytest fixtures — everything runs in tmp_path sandboxes."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database.repository import Repository  # noqa: E402


@pytest.fixture()
def repo(tmp_path) -> Repository:
    return Repository(tmp_path / "test.db")


@pytest.fixture()
def make_files(tmp_path):
    """Factory creating files with optional contents under tmp_path."""

    def _make(base: str | Path, files: dict[str, bytes]) -> Path:
        root = Path(base) if isinstance(base, Path) else tmp_path / base
        root.mkdir(parents=True, exist_ok=True)
        for relative, content in files.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        return root

    return _make
