"""Undo: restore moves, missing files, conflict policies."""

from app.core.organizer import organize_files
from app.core.scanner import scan_directory
from app.core.undo_manager import POLICY_RENAME, POLICY_SKIP, plan_undo, execute_undo


def _organize(tmp_path, repo):
    src = tmp_path / "inbox"
    src.mkdir()
    (src / "doc.pdf").write_bytes(b"%PDF-fake")
    (src / "photo.jpg").write_bytes(b"img")
    dest = tmp_path / "organized"
    result = organize_files(scan_directory(src), dest, repository=repo)
    return src, dest, result.batch_id


def test_undo_restores_all_files(tmp_path, repo):
    src, dest, batch_id = _organize(tmp_path, repo)
    operations = repo.get_operations_by_batch(batch_id)
    plan = plan_undo(operations)
    assert len(plan.moves) == 2
    result = execute_undo(plan, repository=repo)
    assert len(result.restored) == 2
    assert (src / "doc.pdf").read_bytes() == b"%PDF-fake"
    assert (src / "photo.jpg").read_bytes() == b"img"
    assert not (dest / "Documents" / "doc.pdf").exists()
    assert all(op.status == "undone" for op in repo.get_operations_by_batch(batch_id))


def test_undo_missing_file_skipped(tmp_path, repo):
    src, dest, batch_id = _organize(tmp_path, repo)
    (dest / "Documents" / "doc.pdf").unlink()
    plan = plan_undo(repo.get_operations_by_batch(batch_id))
    assert len(plan.moves) == 1
    assert any("doc.pdf" in s for s in plan.skipped)
    result = execute_undo(plan, repository=repo)
    assert len(result.restored) == 1
    assert (src / "photo.jpg").exists()


def test_undo_conflict_skip_policy(tmp_path, repo):
    src, dest, batch_id = _organize(tmp_path, repo)
    (src / "doc.pdf").write_bytes(b"NEW FILE AT ORIGINAL SPOT")
    plan = plan_undo(repo.get_operations_by_batch(batch_id), conflict_policy=POLICY_SKIP)
    result = execute_undo(plan, repository=repo)
    assert len(result.restored) == 1  # only photo.jpg
    assert (src / "doc.pdf").read_bytes() == b"NEW FILE AT ORIGINAL SPOT"
    assert (dest / "Documents" / "doc.pdf").read_bytes() == b"%PDF-fake"


def test_undo_conflict_rename_policy(tmp_path, repo):
    src, dest, batch_id = _organize(tmp_path, repo)
    (src / "doc.pdf").write_bytes(b"NEW FILE AT ORIGINAL SPOT")
    plan = plan_undo(repo.get_operations_by_batch(batch_id), conflict_policy=POLICY_RENAME)
    result = execute_undo(plan, repository=repo)
    assert len(result.restored) == 2
    assert (src / "doc.pdf").read_bytes() == b"NEW FILE AT ORIGINAL SPOT"
    assert (src / "doc (1).pdf").read_bytes() == b"%PDF-fake"


def test_undo_only_completed_ops(tmp_path, repo):
    src, dest, batch_id = _organize(tmp_path, repo)
    operations = repo.get_operations_by_batch(batch_id)
    operations[0].status = "failed"
    plan = plan_undo(operations)
    assert len(plan.moves) == 1
