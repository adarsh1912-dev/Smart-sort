"""Background task runner: worker threads -> queue -> GUI thread.

Guarantees:
- GUI widgets are only touched from the main Tk thread.
- Only one task per key runs at a time (single-flight).
- Cancellation is cooperative via ``threading.Event``.
- Threads are joined on shutdown.
"""

from __future__ import annotations

import queue
import threading
import traceback
import tkinter as tk
from collections.abc import Callable
from typing import Any

ProgressFn = Callable[..., None]
WorkerFn = Callable[[ProgressFn, threading.Event], Any]
EventFn = Callable[[Any], None]


class TaskRunner:
    def __init__(self, root: tk.Misc):
        self._root = root
        self._queue: queue.Queue = queue.Queue()
        self._active: dict[str, dict[str, Any]] = {}
        self._handlers: dict[str, tuple[EventFn | None, EventFn | None, EventFn | None]] = {}
        self._shutdown = threading.Event()
        self._root.after(80, self._poll)

    # -- public API --------------------------------------------------------
    def submit(self, key: str, worker: WorkerFn, *,
               on_progress: EventFn | None = None,
               on_done: EventFn | None = None,
               on_error: EventFn | None = None) -> bool:
        """Start *worker* under *key*; returns False if already running."""
        if key in self._active or self._shutdown.is_set():
            return False
        cancel = threading.Event()
        self._handlers[key] = (on_progress, on_done, on_error)

        def progress(value=None, message: str = "") -> None:
            self._queue.put((key, "progress", (value, message)))

        def run() -> None:
            try:
                result = worker(progress, cancel)
                self._queue.put((key, "done", result))
            except Exception:  # surfaced to the GUI error handler
                self._queue.put((key, "error", traceback.format_exc()))

        thread = threading.Thread(target=run, name=f"smartsort-{key}", daemon=True)
        self._active[key] = {"thread": thread, "cancel": cancel}
        thread.start()
        return True

    def cancel(self, key: str) -> None:
        entry = self._active.get(key)
        if entry:
            entry["cancel"].set()

    def is_active(self, key: str) -> bool:
        return key in self._active

    def active_keys(self) -> list[str]:
        return list(self._active)

    def shutdown(self, timeout: float = 3.0) -> None:
        self._shutdown.set()
        current = threading.current_thread()
        for entry in list(self._active.values()):
            entry["cancel"].set()
            thread = entry["thread"]
            if thread is not current:
                thread.join(timeout=timeout)
        self._active.clear()
        self._handlers.clear()

    # -- GUI-thread polling ---------------------------------------------------
    def _poll(self) -> None:
        if self._shutdown.is_set():
            return
        try:
            while True:
                key, kind, payload = self._queue.get_nowait()
                on_progress, on_done, on_error = self._handlers.get(
                    key, (None, None, None))
                if kind == "progress":
                    if on_progress:
                        on_progress(payload)
                elif kind == "done":
                    self._active.pop(key, None)
                    self._handlers.pop(key, None)
                    if on_done:
                        on_done(payload)
                elif kind == "error":
                    self._active.pop(key, None)
                    self._handlers.pop(key, None)
                    if on_error:
                        on_error(payload)
                    else:
                        print(payload)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        try:
            self._root.after(80, self._poll)
        except tk.TclError:
            pass
