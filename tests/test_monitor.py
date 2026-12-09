"""Monitor: stability wait, temp suppression, auto-organise, live observer."""

import threading
import time

from app.core.file_monitor import DirectoryMonitor
from app.utils.file_utils import is_temp_file


def test_is_temp_file():
    from pathlib import Path

    assert is_temp_file(Path("download.crdownload"))
    assert is_temp_file(Path("file.txt~"))
    assert is_temp_file(Path(".~lock.docx#"))
    assert not is_temp_file(Path("report.pdf"))
    assert not is_temp_file(Path("photo.jpg"))


def _wait_for(predicate, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return predicate()


def test_auto_organize_new_file(tmp_path, repo):
    watch = tmp_path / "watch"
    watch.mkdir()
    events = []
    monitor = DirectoryMonitor(
        on_event=events.append, repository=repo,
        stability_timeout=5.0, stability_interval=0.1)
    monitor.add_directory(watch, auto_organize=True)
    monitor.start()
    try:
        target = watch / "newdoc.pdf"
        target.write_bytes(b"fresh document")
        assert _wait_for(lambda: (watch / "Documents" / "newdoc.pdf").exists())
        assert (watch / "Documents" / "newdoc.pdf").read_bytes() == b"fresh document"
        assert any(e.event_type == "organized" for e in events)
    finally:
        monitor.stop()


def test_no_auto_organize_when_disabled(tmp_path):
    watch = tmp_path / "watch"
    watch.mkdir()
    events = []
    monitor = DirectoryMonitor(
        on_event=events.append, stability_timeout=5.0, stability_interval=0.1)
    monitor.add_directory(watch, auto_organize=False)
    monitor.start()
    try:
        (watch / "notes.txt").write_bytes(b"hello")
        assert _wait_for(lambda: any(e.event_type == "created" for e in events))
        time.sleep(0.5)
        assert (watch / "notes.txt").exists()  # left in place
        assert not (watch / "Documents").exists()
    finally:
        monitor.stop()


def test_temp_files_ignored(tmp_path):
    watch = tmp_path / "watch"
    watch.mkdir()
    events = []
    monitor = DirectoryMonitor(
        on_event=events.append, stability_timeout=5.0, stability_interval=0.1)
    monitor.add_directory(watch, auto_organize=True)
    monitor.start()
    try:
        (watch / "partial.crdownload").write_bytes(b"junk")
        time.sleep(1.0)
        assert (watch / "partial.crdownload").exists()
        assert not (watch / "Others").exists()
        assert not (watch / "Documents").exists()
    finally:
        monitor.stop()


def test_still_writing_file_not_moved_early(tmp_path):
    watch = tmp_path / "watch"
    watch.mkdir()
    monitor = DirectoryMonitor(stability_timeout=1.0, stability_interval=0.1)
    monitor.add_directory(watch, auto_organize=True)
    stop = threading.Event()

    def writer():
        target = watch / "growing.bin"
        with open(target, "wb") as handle:
            for chunk in range(30):
                if stop.is_set():
                    return
                handle.write(b"x" * 100)
                handle.flush()
                time.sleep(0.08)

    thread = threading.Thread(target=writer, daemon=True)
    monitor.start()
    try:
        thread.start()
        # While writing, the file must stay put.
        assert _wait_for(lambda: (watch / "growing.bin").exists(), timeout=3)
        time.sleep(0.6)
        assert (watch / "growing.bin").exists()
        thread.join(timeout=5)
        stop.set()
    finally:
        stop.set()
        monitor.stop()


def test_monitor_rejects_missing_directory(tmp_path):
    monitor = DirectoryMonitor()
    try:
        monitor.add_directory(tmp_path / "missing")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
