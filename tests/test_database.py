"""Database: persistence, settings, filtering, pagination, aggregates."""

import time

from app.utils.validators import validate_category_map, validate_directory
import pytest


def test_settings_roundtrip(repo):
    repo.set_setting("theme", "Light")
    repo.set_setting("recursive_scanning", True)
    repo.set_setting("custom_category_map", {"Documents": ["md"]})
    assert repo.get_setting("theme") == "Light"
    assert repo.get_setting("recursive_scanning") is True
    assert repo.get_setting("custom_category_map") == {"Documents": ["md"]}
    assert repo.get_setting("missing", "fallback") == "fallback"
    repo.set_setting("theme", "Dark")  # upsert
    assert repo.get_setting("theme") == "Dark"


def test_operations_persist_after_reopen(tmp_path):
    from app.database.repository import Repository

    db = tmp_path / "persist.db"
    first = Repository(db)
    first.record_operation(operation_type="move", status="completed",
                           source_path="a.txt", destination_path="b/a.txt",
                           size_bytes=10)
    second = Repository(db)  # simulated restart
    operations = second.get_operations()
    assert len(operations) == 1
    assert operations[0].source_path == "a.txt"


def test_operation_filtering_and_pagination(repo):
    for i in range(5):
        repo.record_operation(operation_type="move", status="completed",
                              source_path=f"file{i}.txt")
    repo.record_operation(operation_type="undo", status="completed",
                          source_path="file0.txt")
    repo.record_operation(operation_type="move", status="failed",
                          source_path="bad.txt", error_message="boom")

    assert repo.count_operations(operation_type="move") == 6
    assert repo.count_operations(status="failed") == 1
    assert repo.count_operations(search="file3") == 1
    page1 = repo.get_operations(operation_type="move", limit=3, offset=0)
    page2 = repo.get_operations(operation_type="move", limit=3, offset=3)
    assert len(page1) == 3 and len(page2) == 3
    ids = {op.id for op in page1} | {op.id for op in page2}
    assert len(ids) == 6


def test_date_filtering(repo):
    repo.record_operation(operation_type="scan", status="completed",
                          source_path="x")
    today = time.strftime("%Y-%m-%d")
    assert repo.count_operations(date_from=today, date_to=today) == 1
    assert repo.count_operations(date_from="2999-01-01") == 0


def test_monitored_directories(repo):
    repo.add_monitored_directory("/tmp/a", auto_organize=True, recursive=True)
    repo.add_monitored_directory("/tmp/a", auto_organize=False)  # upsert by path
    repo.add_monitored_directory("/tmp/b")
    listed = {d.path: d for d in repo.list_monitored_directories()}
    assert set(listed) == {"/tmp/a", "/tmp/b"}
    assert listed["/tmp/a"].auto_organize is False
    repo.remove_monitored_directory("/tmp/a")
    assert [d.path for d in repo.list_monitored_directories()] == ["/tmp/b"]


def test_scan_history_and_dashboard_stats(repo):
    repo.record_scan(root_path="/tmp/one", files_found=10, total_bytes=1000,
                     duplicates_found=2,
                     category_breakdown={"Documents": {"files": 4, "bytes": 400},
                                         "Images": {"files": 6, "bytes": 600}})
    repo.record_scan(root_path="/tmp/two", files_found=5, total_bytes=500,
                     duplicates_found=1,
                     category_breakdown={"Documents": {"files": 5, "bytes": 500}})
    repo.record_operation(operation_type="move", status="completed",
                          source_path="a")
    repo.record_operation(operation_type="move", status="failed",
                          source_path="b")
    repo.add_monitored_directory("/tmp/watch")

    stats = repo.dashboard_stats()
    assert stats["total_files_scanned"] == 15
    assert stats["total_storage_analyzed"] == 1500
    assert stats["total_duplicates_detected"] == 3
    assert stats["total_files_organized"] == 1
    assert stats["monitored_directories"] == 1
    assert stats["category_files"] == {"Documents": 9, "Images": 6}
    assert repo.latest_category_breakdown()["Documents"]["files"] == 5


def test_clear_history_keeps_settings(repo):
    repo.set_setting("theme", "Dark")
    repo.record_operation(operation_type="move", status="completed")
    repo.record_scan(root_path="/tmp", files_found=1, total_bytes=1)
    repo.clear_history()
    assert repo.get_operations() == []
    assert repo.dashboard_stats()["total_files_scanned"] == 0
    assert repo.get_setting("theme") == "Dark"


def test_validate_directory(tmp_path):
    assert validate_directory(tmp_path) == tmp_path.resolve()
    with pytest.raises(ValueError):
        validate_directory("")
    with pytest.raises(ValueError):
        validate_directory(tmp_path / "missing")
    a_file = tmp_path / "f.txt"
    a_file.write_bytes(b"x")
    with pytest.raises(ValueError):
        validate_directory(a_file)


def test_validate_category_map():
    assert validate_category_map({"Docs": [".MD", "txt"]}) == {"Docs": ["md", "txt"]}
    assert validate_category_map(None) == {}
    with pytest.raises(ValueError):
        validate_category_map(["not", "a", "dict"])
    with pytest.raises(ValueError):
        validate_category_map({"Docs": "md"})  # must be a list
    with pytest.raises(ValueError):
        validate_category_map({"Docs": ["bad ext!"]})
    with pytest.raises(ValueError):
        validate_category_map({"": ["md"]})
