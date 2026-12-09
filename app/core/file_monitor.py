"""Directory monitoring via watchdog, with safe auto-organisation.

Events arrive on watchdog threads; candidates are funnelled through a
queue to a single worker thread. A file is only organised once its size
has stopped changing (fully written), temporary files are ignored, and
SmartSort's own moves are suppressed so they cannot trigger loops.
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.core.organizer import organize_files
from app.core.scanner import FileInfo, categorize
from app.database.repository import Repository
from app.utils.file_utils import is_temp_file, is_within
from app.utils.logger import get_logger
from app.utils.validators import validate_directory

logger = get_logger("smartsort.monitor")


@dataclass
class MonitorEvent:
    event_type: str  # created | moved | deleted | renamed | organized | ignored
    path: str
    destination_path: str = ""
    message: str = ""


@dataclass
class _Candidate:
    path: Path
    kind: str


class DirectoryMonitor:
    """Watches directories and optionally auto-organises new files."""

    def __init__(
        self,
        on_event: Callable[[MonitorEvent], None] | None = None,
        *,
        repository: Repository | None = None,
        category_map: dict[str, list[str]] | None = None,
        stability_timeout: float = 10.0,
        stability_interval: float = 0.25,
    ):
        self._on_event = on_event
        self._repository = repository
        self._category_map = category_map
        self._stability_timeout = stability_timeout
        self._stability_interval = stability_interval
        self._observer = None
        self._handler = None
        self._worker: threading.Thread | None = None
        self._queue: queue.Queue = queue.Queue()
        self._stop_event = threading.Event()
        self._watched: dict[str, dict] = {}  # resolved path -> options
        self._suppressed: set[Path] = set()
        self._processed: set[Path] = set()
        self._lock = threading.Lock()

    def set_category_map(self, category_map: dict[str, list[str]] | None) -> None:
        self._category_map = category_map

    # -- lifecycle ---------------------------------------------------------
    @property
    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()

    def add_directory(self, path: str | Path, *, auto_organize: bool = False,
                      recursive: bool = False) -> Path:
        resolved = validate_directory(path)
        key = str(resolved)
        with self._lock:
            self._watched[key] = {
                "auto_organize": auto_organize, "recursive": recursive}
        if self.is_running:
            self._schedule(resolved, recursive)
        return resolved

    def remove_directory(self, path: str | Path) -> None:
        key = str(Path(path).expanduser().resolve())
        with self._lock:
            self._watched.pop(key, None)
        if self._observer is not None:
            watch = self._observer._watches if hasattr(self._observer, "_watches") else []
            # watchdog keeps its own bookkeeping; unschedule by stored handles
            handles = getattr(self, "_handles", {})
            handle = handles.pop(key, None)
            if handle is not None:
                try:
                    self._observer.unschedule(handle)
                except Exception:  # watchdog may already have dropped it
                    logger.debug("unschedule failed for %s", key)
            _ = watch

    def watched_directories(self) -> list[str]:
        with self._lock:
            return sorted(self._watched)

    def start(self) -> None:
        if self.is_running:
            return
        from watchdog.observers import Observer

        self._stop_event.clear()
        self._handler = _make_watchdog_handler_class()(self)
        self._observer = Observer()
        self._handles = {}
        with self._lock:
            watched = list(self._watched.items())
        for path_str, options in watched:
            self._schedule(Path(path_str), options["recursive"])
        self._observer.start()
        self._worker = threading.Thread(
            target=self._worker_loop, name="smartsort-monitor", daemon=True)
        self._worker.start()
        logger.info("Monitoring started for %d directories", len(watched))

    def _schedule(self, path: Path, recursive: bool) -> None:
        if self._observer is None or self._handler is None:
            return
        handle = self._observer.schedule(self._handler, str(path), recursive=recursive)
        self._handles[str(path)] = handle

    def stop(self) -> None:
        self._stop_event.set()
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None
        if self._worker is not None:
            self._worker.join(timeout=5)
            self._worker = None

    def mark_suppressed(self, path: Path) -> None:
        """Ignore events for a path SmartSort itself just moved."""
        with self._lock:
            self._suppressed.add(Path(path).resolve())

    # -- event intake (called from watchdog threads) ------------------------
    def handle_filesystem_event(self, kind: str, src_path, dest_path=None) -> None:
        src = Path(src_path)
        if kind in ("created", "moved"):
            self._queue.put(_Candidate(path=src, kind=kind))
        if kind == "moved" and dest_path:
            self._queue.put(_Candidate(path=Path(dest_path), kind="moved"))
        if kind == "deleted":
            self._emit(MonitorEvent("deleted", str(src), message="File deleted."))
        if kind == "renamed":
            self._emit(MonitorEvent("renamed", str(src),
                                    str(dest_path or ""), "File renamed."))

    def _emit(self, event: MonitorEvent) -> None:
        if self._on_event is not None:
            try:
                self._on_event(event)
            except Exception:  # a broken UI callback must not kill monitoring
                logger.exception("Monitor event callback failed")

    # -- worker --------------------------------------------------------------
    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                candidate = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                self._process_candidate(candidate)
            except Exception:
                logger.exception("Failed processing monitor candidate %s", candidate.path)
            finally:
                self._queue.task_done()

    def _watched_root_for(self, path: Path) -> tuple[Path, dict] | None:
        resolved = path.resolve()
        with self._lock:
            items = list(self._watched.items())
        for root_str, options in items:
            root = Path(root_str)
            if is_within(resolved, root) and resolved != root:
                return root, options
        return None

    def _process_candidate(self, candidate: _Candidate) -> None:
        path = candidate.path
        with self._lock:
            if path.resolve() in self._suppressed:
                self._suppressed.discard(path.resolve())
                return
            if path.resolve() in self._processed:
                return
        if is_temp_file(path):
            self._emit(MonitorEvent("ignored", str(path),
                                    message="Temporary file ignored."))
            return
        match = self._watched_root_for(path)
        if match is None:
            return
        watched_root, options = match
        # Never re-process files already inside a category folder we created.
        relative = path.resolve().relative_to(watched_root.resolve())
        if len(relative.parts) > 1 and relative.parts[0] in (
                "Images", "Documents", "Spreadsheets", "Presentations",
                "Videos", "Audio", "Archives", "Code", "Executables", "Others"):
            return
        try:
            if not path.is_file() or path.is_symlink():
                return
        except OSError:
            return
        self._emit(MonitorEvent(candidate.kind, str(path),
                                message="New file detected."))
        if not options.get("auto_organize"):
            return
        if not self._wait_until_stable(path):
            self._emit(MonitorEvent("ignored", str(path),
                                    message="File still being written; left alone."))
            return
        with self._lock:
            self._processed.add(path.resolve())
        self._auto_organize(path, watched_root)

    def _wait_until_stable(self, path: Path) -> bool:
        """Poll size/mtime until unchanged for one interval (or timeout)."""
        deadline = time.monotonic() + self._stability_timeout
        last_signature: tuple[int, float] | None = None
        while time.monotonic() < deadline and not self._stop_event.is_set():
            try:
                stat = path.stat()
            except OSError:
                return False
            signature = (stat.st_size, stat.st_mtime)
            if signature == last_signature:
                return True
            last_signature = signature
            self._stop_event.wait(self._stability_interval)
        return last_signature is not None and not self._stop_event.is_set()

    def _auto_organize(self, path: Path, watched_root: Path) -> None:
        from app.config import build_extension_index

        index = build_extension_index(self._category_map)
        try:
            stat = path.stat()
        except OSError:
            return
        info = FileInfo(path=path, size=stat.st_size, modified=stat.st_mtime,
                        extension=path.suffix.lower().lstrip("."),
                        category=categorize(path, index))

        from app.core.scanner import ScanResult

        result = organize_files(
            ScanResult(root=watched_root, files=[info]), watched_root,
            repository=self._repository)
        for move in result.moved:
            self.mark_suppressed(move.destination)
            self._emit(MonitorEvent(
                "organized", str(move.source), str(move.destination),
                f"Auto-organised into {move.category}."))
        for move, error in result.failed:
            self._emit(MonitorEvent(
                "ignored", str(move.source), message=f"Auto-organise failed: {error}"))


def _watchdog_handler_base():
    """FileSystemEventHandler base class (imported lazily with watchdog)."""
    from watchdog.events import FileSystemEventHandler

    return FileSystemEventHandler


def _make_watchdog_handler_class():
    base = _watchdog_handler_base()

    class _WatchdogHandler(base):  # type: ignore[misc,valid-type]
        """Bridges watchdog events into :class:`DirectoryMonitor`."""

        def __init__(self, monitor: DirectoryMonitor):
            super().__init__()
            self._monitor = monitor

        def on_created(self, event):
            if not event.is_directory:
                self._monitor.handle_filesystem_event("created", event.src_path)

        def on_moved(self, event):
            if not event.is_directory:
                dest = getattr(event, "dest_path", None)
                self._monitor.handle_filesystem_event("moved", event.src_path, dest)

        def on_deleted(self, event):
            if not event.is_directory:
                self._monitor.handle_filesystem_event("deleted", event.src_path)

        def on_modified(self, event):
            return None

    return _WatchdogHandler
