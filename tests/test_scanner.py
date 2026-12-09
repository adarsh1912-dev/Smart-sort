"""Scanner: categorisation, recursion, symlinks, exclusions, errors."""

import os

import pytest

from app.config import effective_category_map
from app.core.scanner import categorize, scan_directory


def test_categorize_known_extensions():
    from app.config import build_extension_index

    index = build_extension_index()
    assert categorize_path("photo.JPG", index) == "Images"
    assert categorize_path("report.pdf", index) == "Documents"
    assert categorize_path("sheet.XLSX", index) == "Spreadsheets"
    assert categorize_path("slides.pptx", index) == "Presentations"
    assert categorize_path("movie.mkv", index) == "Videos"
    assert categorize_path("song.flac", index) == "Audio"
    assert categorize_path("backup.7z", index) == "Archives"
    assert categorize_path("app.tsx", index) == "Code"
    assert categorize_path("setup.msi", index) == "Executables"


def categorize_path(name: str, index) -> str:
    from pathlib import Path

    return categorize(Path(name), index)


def test_unknown_extension_is_others(tmp_path):
    (tmp_path / "mystery.qqq").write_bytes(b"x")
    (tmp_path / "noext").write_bytes(b"y")
    result = scan_directory(tmp_path)
    categories = {f.path.name: f.category for f in result.files}
    assert categories["mystery.qqq"] == "Others"
    assert categories["noext"] == "Others"


def test_non_recursive_default(tmp_path):
    (tmp_path / "top.txt").write_bytes(b"a")
    nested = tmp_path / "sub"
    nested.mkdir()
    (nested / "deep.txt").write_bytes(b"b")
    result = scan_directory(tmp_path)
    assert [f.path.name for f in result.files] == ["top.txt"]
    assert result.category_counts["Documents"] == 1


def test_recursive_scan(tmp_path):
    (tmp_path / "top.txt").write_bytes(b"a")
    nested = tmp_path / "sub"
    nested.mkdir()
    (nested / "deep.txt").write_bytes(b"b")
    result = scan_directory(tmp_path, recursive=True)
    assert {f.path.name for f in result.files} == {"top.txt", "deep.txt"}


def test_missing_directory_raises(tmp_path):
    with pytest.raises(ValueError):
        scan_directory(tmp_path / "does-not-exist")


def test_file_as_root_raises(tmp_path):
    target = tmp_path / "afile.txt"
    target.write_bytes(b"x")
    with pytest.raises(ValueError):
        scan_directory(target)


def test_symlinks_skipped_by_default(tmp_path):
    (tmp_path / "real.txt").write_bytes(b"real")
    os.symlink(tmp_path / "real.txt", tmp_path / "link.txt")
    result = scan_directory(tmp_path)
    assert [f.path.name for f in result.files] == ["real.txt"]
    result_linked = scan_directory(tmp_path, skip_symlinks=False)
    assert {f.path.name for f in result_linked.files} == {"real.txt", "link.txt"}


def test_excluded_paths_skipped(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"a")
    excluded = tmp_path / "organized"
    excluded.mkdir()
    (excluded / "b.txt").write_bytes(b"b")
    result = scan_directory(tmp_path, recursive=True, exclude_paths=[excluded])
    assert [f.path.name for f in result.files] == ["a.txt"]


def test_unreadable_directory_is_collected_error(tmp_path, monkeypatch):
    (tmp_path / "ok.txt").write_bytes(b"ok")
    secret = tmp_path / "secret"
    secret.mkdir()
    (secret / "hidden.txt").write_bytes(b"h")
    real_scandir = os.scandir

    def flaky_scandir(path):
        if str(path).endswith("secret"):
            raise PermissionError("denied (simulated)")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", flaky_scandir)
    result = scan_directory(tmp_path, recursive=True)
    assert any("secret" in e for e in result.errors)
    assert [f.path.name for f in result.files] == ["ok.txt"]


def test_custom_category_map(tmp_path):
    (tmp_path / "notes.md").write_bytes(b"# hi")
    custom = effective_category_map({"Documents": ["md"]})
    result = scan_directory(tmp_path, category_map=custom)
    assert result.files[0].category == "Documents"


def test_scan_totals(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"1234")
    (tmp_path / "b.mp3").write_bytes(b"123456")
    result = scan_directory(tmp_path)
    assert result.total_bytes == 10
    assert result.category_counts == {"Documents": 1, "Audio": 1}
    breakdown = result.category_breakdown()
    assert breakdown["Audio"] == {"files": 1, "bytes": 6}
