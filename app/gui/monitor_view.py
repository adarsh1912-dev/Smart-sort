"""Directory Monitor view: watched folders, live activity, auto-organise."""

from __future__ import annotations

import queue
import tkinter.filedialog as filedialog

import customtkinter as ctk

from app.core.file_monitor import DirectoryMonitor, MonitorEvent
from app.gui.theme import make_treeview
from app.utils.validators import validate_directory


class MonitorView(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self._events: queue.Queue[MonitorEvent] = queue.Queue()
        self.monitor = DirectoryMonitor(
            on_event=self._events.put, repository=app.repo,
            category_map=app.category_map,
            stability_timeout=10.0, stability_interval=0.25)

        ctk.CTkLabel(self, text="Directory Monitor", font=("Sans", 20, "bold")).pack(
            anchor="w", padx=20, pady=(16, 8))

        form = ctk.CTkFrame(self, fg_color="transparent")
        form.pack(fill="x", padx=20)
        form.columnconfigure(1, weight=1)
        ctk.CTkLabel(form, text="Directory to watch").grid(
            row=0, column=0, padx=(0, 8), pady=4, sticky="w")
        self.dir_entry = ctk.CTkEntry(form)
        self.dir_entry.grid(row=0, column=1, pady=4, sticky="ew")
        ctk.CTkButton(form, text="Browse", width=80,
                      command=self._browse).grid(row=0, column=2, padx=6, pady=4)

        options = ctk.CTkFrame(self, fg_color="transparent")
        options.pack(fill="x", padx=20, pady=6)
        self.auto_var = ctk.BooleanVar(value=False)
        self.recursive_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(options, text="Auto-organize new files",
                        variable=self.auto_var).pack(side="left", padx=(0, 14))
        ctk.CTkCheckBox(options, text="Watch subdirectories",
                        variable=self.recursive_var).pack(side="left", padx=(0, 14))
        ctk.CTkButton(options, text="Add Directory",
                      command=self.add_directory).pack(side="left", padx=4)
        self.remove_button = ctk.CTkButton(
            options, text="Remove Selected", fg_color="#444444",
            command=self.remove_selected)
        self.remove_button.pack(side="left", padx=4)
        self.toggle_button = ctk.CTkButton(
            options, text="Start Monitoring", command=self.toggle_monitoring)
        self.toggle_button.pack(side="left", padx=4)

        self.status_label = ctk.CTkLabel(
            self, text="Monitoring stopped. Add a directory, then start monitoring.",
            anchor="w")
        self.status_label.pack(fill="x", padx=20, pady=2)

        tree_frame = ctk.CTkFrame(self)
        tree_frame.pack(fill="x", padx=20, pady=6)
        tree_frame.columnconfigure(0, weight=1)
        self.tree, scrollbar = make_treeview(
            tree_frame, columns=("path", "auto", "recursive"),
            headings={"path": "Watched Directory", "auto": "Auto-organize",
                      "recursive": "Recursive"},
            widths={"path": 520, "auto": 140, "recursive": 120})
        self.tree.grid(row=0, column=0, sticky="ew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(height=5)

        ctk.CTkLabel(self, text="Live Activity", font=("Sans", 12, "bold")).pack(
            anchor="w", padx=20, pady=(6, 2))
        self.activity_text = ctk.CTkTextbox(self, height=150, font=("Sans", 10))
        self.activity_text.pack(fill="both", expand=True, padx=20, pady=(0, 14))
        self.activity_text.configure(state="disabled")

        self._load_persisted()
        self.after(150, self._drain_events)

    # -- persistence / wiring ---------------------------------------------------
    def _load_persisted(self) -> None:
        for entry in self.app.repo.list_monitored_directories():
            try:
                self.monitor.add_directory(
                    entry.path, auto_organize=entry.auto_organize,
                    recursive=entry.recursive)
            except ValueError:
                continue  # folder was removed outside SmartSort
        self.refresh_list()

    def refresh_list(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        for entry in self.app.repo.list_monitored_directories():
            self.tree.insert("", "end", values=(
                entry.path,
                "Yes" if entry.auto_organize else "No",
                "Yes" if entry.recursive else "No"))

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="Select directory to monitor")
        if chosen:
            self.dir_entry.delete(0, "end")
            self.dir_entry.insert(0, chosen)

    def add_directory(self) -> None:
        try:
            path = validate_directory(self.dir_entry.get())
        except ValueError as exc:
            self.app.show_error("Invalid directory", str(exc))
            return
        auto = bool(self.auto_var.get())
        recursive = bool(self.recursive_var.get())
        self.app.repo.add_monitored_directory(
            str(path), auto_organize=auto, recursive=recursive)
        self.monitor.add_directory(path, auto_organize=auto, recursive=recursive)
        self.dir_entry.delete(0, "end")
        self.refresh_list()
        self.app.notify(f"Now monitoring {path}")

    def remove_selected(self) -> None:
        selection = self.tree.selection()
        if not selection:
            self.app.notify("Select a directory in the list first.")
            return
        path = self.tree.set(selection[0], "path")
        self.app.repo.remove_monitored_directory(path)
        self.monitor.remove_directory(path)
        self.refresh_list()
        self.app.notify(f"Stopped watching {path}")

    def toggle_monitoring(self) -> None:
        if self.monitor.is_running:
            self.monitor.stop()
            self.toggle_button.configure(text="Start Monitoring")
            self.status_label.configure(text="Monitoring stopped.")
            return
        if not self.monitor.watched_directories():
            self.app.notify("Add at least one directory before starting monitoring.")
            return
        self.monitor.set_category_map(self.app.category_map)
        try:
            self.monitor.start()
        except Exception as exc:  # e.g. watchdog backend unavailable
            self.app.show_error("Could not start monitoring", str(exc))
            return
        self.toggle_button.configure(text="Stop Monitoring")
        self.status_label.configure(
            text=f"Monitoring {len(self.monitor.watched_directories())} director"
                 f"{'y' if len(self.monitor.watched_directories()) == 1 else 'ies'}…")

    def _drain_events(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                line = (f"[{event.event_type}] {event.path}"
                        + (f" -> {event.destination_path}" if event.destination_path else "")
                        + (f"  ({event.message})" if event.message else ""))
                self.activity_text.configure(state="normal")
                self.activity_text.insert("end", line + "\n")
                self.activity_text.see("end")
                self.activity_text.configure(state="disabled")
        except queue.Empty:
            pass
        try:
            self.after(150, self._drain_events)
        except Exception:
            pass  # widget destroyed during shutdown

    def shutdown(self) -> None:
        self.monitor.stop()

    def on_show(self) -> None:
        self.refresh_list()
