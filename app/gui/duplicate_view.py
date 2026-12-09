"""Duplicate Finder view: SHA-256 groups, selection, safe trash deletion."""

from __future__ import annotations

import time
import tkinter.filedialog as filedialog
import uuid

import customtkinter as ctk

from app.core.duplicate_detector import DuplicateGroup, detect_duplicates
from app.core.scanner import scan_directory
from app.gui.theme import make_treeview
from app.services.file_service import delete_files_to_trash, export_duplicates_csv, reveal_in_file_manager
from app.utils.file_utils import format_timestamp, human_size
from app.utils.validators import validate_directory

UNCHECKED = "☐"
CHECKED = "☑"


class DuplicateView(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.groups: list[DuplicateGroup] = []
        self._scan_started = 0.0
        self._dir_text = ""

        ctk.CTkLabel(self, text="Duplicate Finder", font=("Sans", 20, "bold")).pack(
            anchor="w", padx=20, pady=(16, 8))

        form = ctk.CTkFrame(self, fg_color="transparent")
        form.pack(fill="x", padx=20)
        form.columnconfigure(1, weight=1)
        ctk.CTkLabel(form, text="Directory").grid(
            row=0, column=0, padx=(0, 8), pady=4, sticky="w")
        self.dir_entry = ctk.CTkEntry(form)
        self.dir_entry.grid(row=0, column=1, pady=4, sticky="ew")
        ctk.CTkButton(form, text="Browse", width=80,
                      command=self._browse).grid(row=0, column=2, padx=6, pady=4)

        options = ctk.CTkFrame(self, fg_color="transparent")
        options.pack(fill="x", padx=20, pady=6)
        self.recursive_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(options, text="Search subdirectories recursively",
                        variable=self.recursive_var).pack(side="left")
        self.scan_button = ctk.CTkButton(options, text="Find Duplicates",
                                         command=self.start_scan)
        self.scan_button.pack(side="left", padx=10)
        ctk.CTkButton(options, text="Cancel", fg_color="#444444", width=80,
                      command=lambda: self.app.runner.cancel("duplicate_scan")
                      ).pack(side="left")

        self.progress = ctk.CTkProgressBar(self, mode="indeterminate")
        self.progress.pack(fill="x", padx=20, pady=4)
        self.progress.set(0)
        self.summary_label = ctk.CTkLabel(
            self, text="Select a directory to find identical files (SHA-256).",
            anchor="w")
        self.summary_label.pack(fill="x", padx=20, pady=2)

        tree_frame = ctk.CTkFrame(self)
        tree_frame.pack(fill="both", expand=True, padx=20, pady=6)
        self.tree, scrollbar = make_treeview(
            tree_frame,
            columns=("select", "filename", "location", "size", "modified",
                     "copies", "savings"),
            headings={"select": "Del", "filename": "Filename",
                      "location": "Location", "size": "Size",
                      "modified": "Last Modified", "copies": "Copies",
                      "savings": "Group Savings"},
            widths={"select": 45, "filename": 180, "location": 320, "size": 90,
                    "modified": 150, "copies": 70, "savings": 110},
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        self.tree.bind("<ButtonRelease-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_click)

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=20, pady=(4, 14))
        for text, command, color in [
            ("Select All But One", self.select_all_but_one, None),
            ("Clear Selection", self.clear_selection, "#444444"),
            ("Reveal Selected", self.reveal_selected, "#444444"),
            ("Export CSV Report", self.export_csv, "#444444"),
            ("Delete Selected (to Trash)", self.delete_selected, "#c0392b"),
        ]:
            button = ctk.CTkButton(actions, text=text, command=command)
            if color:
                button.configure(fg_color=color)
            button.pack(side="left", padx=(0, 8))

        default_dir = app.settings.get("default_scan_directory", "")
        if default_dir:
            self.dir_entry.insert(0, default_dir)

    # -- helpers ---------------------------------------------------------------
    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="Select directory to scan for duplicates")
        if chosen:
            self.dir_entry.delete(0, "end")
            self.dir_entry.insert(0, chosen)

    def set_directory(self, path: str) -> None:
        self.dir_entry.delete(0, "end")
        self.dir_entry.insert(0, path)

    def _selected_items(self) -> list[str]:
        return [item for item in self.tree.get_children()
                if self.tree.get_children(item)]

    def _file_items(self, group_item: str) -> list[str]:
        return list(self.tree.get_children(group_item))

    def _is_checked(self, item: str) -> bool:
        return self.tree.set(item, "select") == CHECKED

    def _set_checked(self, item: str, checked: bool) -> None:
        self.tree.set(item, "select", CHECKED if checked else UNCHECKED)

    def _on_tree_click(self, event) -> None:
        item = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)
        if not item or not self.tree.get_children(item) == ():
            return
        if column in ("#1", "#2"):
            self._set_checked(item, not self._is_checked(item))

    # -- scanning ------------------------------------------------------------------
    def start_scan(self) -> None:
        try:
            root = validate_directory(self.dir_entry.get())
        except ValueError as exc:
            self.app.show_error("Invalid directory", str(exc))
            return
        self._dir_text = str(root)
        recursive = bool(self.recursive_var.get())
        category_map = self.app.category_map
        self._scan_started = time.monotonic()
        self.progress.start()
        self.summary_label.configure(text="Scanning and hashing…")

        def worker(progress, cancel):
            scan = scan_directory(root, category_map=category_map,
                                  recursive=recursive, cancellation=cancel)
            dup = detect_duplicates(
                scan.files, cancellation=cancel,
                progress_callback=lambda done, total: progress(
                    done / total if total else 0, f"hashing {done}/{total}"))
            return scan, dup

        started = self.app.runner.submit(
            "duplicate_scan", worker, on_done=self._on_scan_done,
            on_error=self._on_error)
        if not started:
            self.progress.stop()
            self.summary_label.configure(text="A duplicate scan is already running.")

    def _on_scan_done(self, payload) -> None:
        self.progress.stop()
        scan, result = payload
        self.groups = result.groups
        duration = int((time.monotonic() - self._scan_started) * 1000)
        self.app.repo.record_scan(
            root_path=str(scan.root), files_found=len(scan.files),
            total_bytes=scan.total_bytes,
            duplicates_found=result.duplicate_copies, duration_ms=duration,
            category_breakdown=scan.category_breakdown())
        for item in self.tree.get_children():
            self.tree.delete(item)
        for index, group in enumerate(result.groups, start=1):
            header = self.tree.insert("", "end", text="", open=True, values=(
                "", f"Group {index} — sha256 {group.digest[:12]}…",
                "", human_size(group.size), "", str(group.copies),
                human_size(group.wasted_bytes)))
            self.tree.item(header, open=True)
            for info in group.files:
                self.tree.insert(header, "end", values=(
                    UNCHECKED, info.path.name, str(info.path.parent),
                    human_size(info.size), format_timestamp(info.modified),
                    str(group.copies), human_size(group.wasted_bytes)))
        if result.errors:
            self.summary_label.configure(
                text="\n".join(result.errors[:3]))
        if result.groups:
            self.summary_label.configure(
                text=(f"{len(result.groups)} duplicate group(s), "
                      f"{result.duplicate_copies} extra cop"
                      f"{'y' if result.duplicate_copies == 1 else 'ies'} — "
                      f"keeping one copy per group could reclaim "
                      f"{human_size(result.total_wasted_bytes)}. "
                      "Click ☐ to select files for deletion."))
        else:
            self.summary_label.configure(
                text=f"No duplicates found among {len(scan.files)} scanned file(s).")

    # -- selection actions ------------------------------------------------------------
    def select_all_but_one(self) -> None:
        for group_item in self._selected_items():
            for position, item in enumerate(self._file_items(group_item)):
                self._set_checked(item, position > 0)

    def clear_selection(self) -> None:
        for group_item in self._selected_items():
            for item in self._file_items(group_item):
                self._set_checked(item, False)

    def _enforce_keep_one(self) -> list[str]:
        """Uncheck the first file of any fully-selected group; return warnings."""
        warnings = []
        for index, group_item in enumerate(self._selected_items(), start=1):
            items = self._file_items(group_item)
            if items and all(self._is_checked(i) for i in items):
                self._set_checked(items[0], False)
                warnings.append(f"Group {index}: kept one copy ({self.tree.set(items[0], 'filename')}).")
        return warnings

    def _collect_selected(self) -> list[tuple[int, str]]:
        selected = []
        for group_index, group_item in enumerate(self._selected_items()):
            for item in self._file_items(group_item):
                if self._is_checked(item):
                    selected.append((group_index, item))
        return selected

    def reveal_selected(self) -> None:
        selected = self._collect_selected()
        if not selected:
            self.app.notify("Select at least one file first.")
            return
        first_path = self.tree.set(selected[0][1], "location")
        name = self.tree.set(selected[0][1], "filename")
        reveal_in_file_manager(str(__import__("pathlib").Path(first_path) / name))
        self.app.notify(f"Revealed {name} ({len(selected)} selected).")

    def export_csv(self) -> None:
        if not self.groups:
            self.app.notify("Run a duplicate scan first.")
            return
        destination = filedialog.asksaveasfilename(
            title="Export duplicate report", defaultextension=".csv",
            initialfile="duplicate-report.csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not destination:
            return
        try:
            export_duplicates_csv(self.groups, destination)
            self.app.notify(f"Report exported to {destination}")
        except OSError as exc:
            self.app.show_error("Export failed", str(exc))

    def delete_selected(self) -> None:
        warnings = self._enforce_keep_one()
        selected = self._collect_selected()
        if not selected:
            self.app.notify("No files selected for deletion.")
            return
        paths = []
        from pathlib import Path

        for group_index, item in selected:
            file_path = Path(self.tree.set(item, "location")) / self.tree.set(item, "filename")
            paths.append(file_path)
        if self.app.settings.get("confirm_before_delete", True):
            extra = ("\n" + "\n".join(warnings)) if warnings else ""
            if not self.app.confirm(
                    "Delete duplicate files",
                    f"Move {len(paths)} selected file(s) to the SmartSort trash?"
                    f"{extra}\n\nOne copy per group is always kept. "
                    "Trashed files can be restored from Activity History."):
                return
        batch_id = uuid.uuid4().hex[:16]
        trash_dir = self.app.paths.trash_dir
        repo = self.app.repo
        self.progress.start()

        def worker(progress, cancel):
            return delete_files_to_trash(paths, trash_dir, repository=repo,
                                         batch_id=batch_id)

        started = self.app.runner.submit(
            "duplicate_delete", worker, on_done=self._on_delete_done,
            on_error=self._on_error)
        if not started:
            self.progress.stop()
            self.summary_label.configure(text="A deletion task is already running.")

    def _on_delete_done(self, result) -> None:
        self.progress.stop()
        moved, failures = result
        message = f"Moved {len(moved)} file(s) to trash; {len(failures)} failed."
        self.summary_label.configure(text=message)
        self.app.notify(message)
        if moved:
            self.start_scan()  # refresh groups from disk

    def _on_error(self, traceback_text: str) -> None:
        self.progress.stop()
        self.summary_label.configure(text="Scan failed — see error dialog.")
        self.app.show_error("SmartSort error", traceback_text[-800:])

    def on_show(self) -> None:
        pass
