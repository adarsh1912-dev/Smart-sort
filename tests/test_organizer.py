"""Organizer: planning, safe moves, collisions, self-exclusion, records."""

from pathlib import Path

from app.core.organizer import build_plan, execute_plan, organize_files
from app.core.scanner import scan_directory
from app.utils.file_utils import human_size, unique_destination


def _seed(tmp_path) -> Path:
    src = tmp_path / "inbox"
    src.mkdir()
    (src / "photo.jpg").write_bytes(b"img-bytes")
    (src / "doc.pdf").write_bytes(b"%PDF-fake")
    (src / "song.mp3").write_bytes(b"audio")
    (src / "weird.qqq").write_bytes(b"?")
    return src


def test_plan_groups_by_category(tmp_path):
    src = _seed(tmp_path)
    dest = tmp_path / "organized"
    plan = build_plan(scan_directory(src), dest)
    assert plan.category_counts == {
        "Images": 1, "Documents": 1, "Audio": 1, "Others": 1}
    destinations = {m.destination for m in plan.moves}
    assert dest / "Images" / "photo.jpg" in destinations
    assert dest / "Others" / "weird.qqq" in destinations


def test_execute_moves_files_and_preserves_content(tmp_path, repo):
    src = _seed(tmp_path)
    dest = tmp_path / "organized"
    result = organize_files(scan_directory(src), dest, repository=repo)
    assert len(result.moved) == 4
    assert not result.failed
    assert (dest / "Documents" / "doc.pdf").read_bytes() == b"%PDF-fake"
    assert not (src / "doc.pdf").exists()
    recorded = repo.get_operations(operation_type="move")
    assert len(recorded) == 4
    assert all(op.status == "completed" for op in recorded)
    assert len({op.batch_id for op in recorded}) == 1


def test_collision_never_overwrites(tmp_path):
    src = _seed(tmp_path)
    dest = tmp_path / "organized"
    (dest / "Documents").mkdir(parents=True)
    (dest / "Documents" / "doc.pdf").write_bytes(b"ORIGINAL - DO NOT TOUCH")
    result = organize_files(scan_directory(src), dest)
    assert (dest / "Documents" / "doc.pdf").read_bytes() == b"ORIGINAL - DO NOT TOUCH"
    assert (dest / "Documents" / "doc (1).pdf").read_bytes() == b"%PDF-fake"
    assert len(result.moved) == 4


def test_collision_within_plan(tmp_path):
    src = tmp_path / "inbox"
    (src / "a").mkdir(parents=True)
    (src / "b").mkdir()
    (src / "a" / "same.txt").write_bytes(b"from-a")
    (src / "b" / "same.txt").write_bytes(b"from-b")
    dest = tmp_path / "out"
    result = organize_files(scan_directory(src, recursive=True), dest)
    names = {p.name for p in (dest / "Documents").iterdir()}
    assert names == {"same.txt", "same (1).txt"}
    contents = {(dest / "Documents" / n).read_bytes() for n in names}
    assert contents == {b"from-a", b"from-b"}
    assert len(result.moved) == 2


def test_destination_inside_source_is_not_self_organised(tmp_path):
    src = _seed(tmp_path)
    dest = src / "organized"
    dest.mkdir()
    (dest / "already.pdf").write_bytes(b"already sorted")
    plan = build_plan(scan_directory(src, recursive=True), dest)
    sources = {str(m.source) for m in plan.moves}
    assert str(dest / "already.pdf") not in sources
    result = execute_plan(plan)
    assert (dest / "already.pdf").read_bytes() == b"already sorted"
    assert len(result.moved) == 4


def test_missing_source_recorded_as_failure(tmp_path, repo):
    src = _seed(tmp_path)
    dest = tmp_path / "organized"
    plan = build_plan(scan_directory(src), dest)
    (src / "doc.pdf").unlink()  # vanishes between scan and execute
    result = execute_plan(plan, repository=repo)
    assert len(result.failed) == 1
    assert len(result.moved) == 3
    failed_ops = [op for op in repo.get_operations(operation_type="move")
                  if op.status == "failed"]
    assert len(failed_ops) == 1


def test_unique_destination_numbering(tmp_path):
    target = tmp_path / "report.pdf"
    target.write_bytes(b"1")
    (tmp_path / "report (1).pdf").write_bytes(b"2")
    assert unique_destination(target).name == "report (2).pdf"
    free = tmp_path / "new.pdf"
    assert unique_destination(free) == free


def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(512) == "512 B"
    assert human_size(1024) == "1.00 KB"
    assert human_size(1024 * 1024) == "1.00 MB"
