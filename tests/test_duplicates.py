"""Duplicate detection: SHA-256 grouping, trash deletion, CSV export."""

import csv

from app.core.duplicate_detector import detect_duplicates, detect_duplicates_in_directory
from app.core.scanner import scan_directory
from app.services.file_service import delete_files_to_trash, export_duplicates_csv


def _seed(tmp_path):
    src = tmp_path / "dups"
    src.mkdir()
    (src / "a.txt").write_bytes(b"identical content here")
    (src / "b.txt").write_bytes(b"identical content here")
    (src / "unique.txt").write_bytes(b"something else entirely!!")
    return src


def test_detects_identical_content_different_names(tmp_path):
    src = _seed(tmp_path)
    scan = scan_directory(src)
    result = detect_duplicates(scan.files)
    assert len(result.groups) == 1
    group = result.groups[0]
    assert {f.path.name for f in group.files} == {"a.txt", "b.txt"}
    assert group.wasted_bytes == len(b"identical content here")
    assert result.duplicate_copies == 1


def test_same_name_different_content_not_duplicate(tmp_path):
    src = tmp_path / "x"
    (src / "one").mkdir(parents=True)
    (src / "two").mkdir()
    (src / "one" / "same.txt").write_bytes(b"content ONE")
    (src / "two" / "same.txt").write_bytes(b"content TWO!!")
    scan = scan_directory(src, recursive=True)
    result = detect_duplicates(scan.files)
    assert result.groups == []


def test_same_size_different_content_hashed_but_not_grouped(tmp_path):
    src = tmp_path / "s"
    src.mkdir()
    (src / "p.bin").write_bytes(b"A" * 100)
    (src / "q.bin").write_bytes(b"B" * 100)
    result = detect_duplicates(scan_directory(src).files)
    assert result.groups == []
    assert result.hashed_files == 2  # both hashed, digests differ


def test_unique_sizes_never_hashed(tmp_path):
    src = tmp_path / "u"
    src.mkdir()
    (src / "a.bin").write_bytes(b"1")
    (src / "b.bin").write_bytes(b"22")
    (src / "c.bin").write_bytes(b"333")
    result = detect_duplicates(scan_directory(src).files)
    assert result.hashed_files == 0
    assert result.groups == []


def test_empty_files_grouped(tmp_path):
    src = tmp_path / "e"
    src.mkdir()
    (src / "e1.txt").write_bytes(b"")
    (src / "e2.txt").write_bytes(b"")
    (src / "full.txt").write_bytes(b"data")
    result = detect_duplicates(scan_directory(src).files)
    assert len(result.groups) == 1
    assert result.groups[0].size == 0
    assert result.groups[0].wasted_bytes == 0


def test_unreadable_file_skipped_with_error(tmp_path, monkeypatch):
    src = _seed(tmp_path)
    import app.core.duplicate_detector as detector

    real_hash = detector.sha256_hash

    def flaky_hash(path, **kwargs):
        if path.name == "b.txt":
            raise PermissionError("denied (simulated)")
        return real_hash(path, **kwargs)

    monkeypatch.setattr(detector, "sha256_hash", flaky_hash)
    result = detect_duplicates(scan_directory(src).files)
    assert result.groups == []  # only one readable copy remains
    assert any("b.txt" in e for e in result.errors)


def test_changed_during_scan_skipped(tmp_path, monkeypatch):
    src = _seed(tmp_path)
    import app.core.duplicate_detector as detector

    real_hash = detector.sha256_hash

    def mutating_hash(path, **kwargs):
        digest = real_hash(path, **kwargs)
        if path.name == "b.txt":
            path.write_bytes(b"mutated while hashing......")
        return digest

    monkeypatch.setattr(detector, "sha256_hash", mutating_hash)
    result = detect_duplicates(scan_directory(src).files)
    assert result.groups == []
    assert any("changed" in e.lower() for e in result.errors)


def test_directory_entrypoint(tmp_path):
    src = _seed(tmp_path)
    scan, result = detect_duplicates_in_directory(src, recursive=False)
    assert scan.root == src.resolve()
    assert len(result.groups) == 1


def test_trash_delete_records_and_preserves_one_copy(tmp_path, repo):
    src = _seed(tmp_path)
    trash = tmp_path / "trash"
    scan, result = detect_duplicates_in_directory(src, recursive=False)
    group = result.groups[0]
    keep, remove = group.files[0], group.files[1]
    moved, failures = delete_files_to_trash(
        [remove.path], trash, repository=repo, batch_id="testbatch")
    assert failures == []
    assert moved[0][1].read_bytes() == b"identical content here"
    assert keep.path.exists()
    assert not remove.path.exists()
    ops = repo.get_operations(operation_type="duplicate_delete")
    assert len(ops) == 1 and ops[0].status == "completed"


def test_csv_export(tmp_path):
    src = _seed(tmp_path)
    _, result = detect_duplicates_in_directory(src, recursive=False)
    out = tmp_path / "report.csv"
    export_duplicates_csv(result.groups, out)
    with out.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 2
    assert {r["file_name"] for r in rows} == {"a.txt", "b.txt"}
    assert rows[0]["copies_in_group"] == "2"
