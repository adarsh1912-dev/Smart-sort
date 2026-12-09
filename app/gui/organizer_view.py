"""Organize Files view: scan, preview by category, confirm, safe moves."""

from __future__ import annotations

import time
import tkinter.filedialog as filedialog
import tkinter.messagebox as messagebox

import customtkinter as ctk

from app.core.organizer import build_plan, execute_plan
from app.core.scanner import scan_directory
from app.core.undo_manager import POLICY_RENAME, POLICY_SKIP, execute_undo, plan_undo
from app.gui.theme import make_treeview
from app.utils.file_utils import human_size
from app.utils.validators import validate_directory


class OrganizerView(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.plan = None
        self._scan_started = 0.0

        ctk.CTkLabel(self, text="Organize Files", font=("Sans", 20, "bold")).pack(
            anchor="w", padx=20, pady=(16, 8))

        form = ctk.CTkFrame(self, fg_color="transparent")
        form.pack(fill="x", padx=20)
        form.columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="Source directory").grid(
            row=0, column=0, padx=(0, 8), pady=4, sticky="w")
        self.source_entry = ctk.CTkEntry(form)
        self.source_entry.grid(row=0, column=1, pady=4, sticky="ew")
        ctk.CTkButton(form, text="Browse", width=80,
                      command=self._browse_source).grid(row=0, column=2, padx=6, pady=4)

        ctk.CTkLabel(form, text="Destination").grid(
            row=1, column=0, padx=(0, 8), pady=4, sticky="w")
        self.dest_entry = ctk.CTkEntry(form)
        self.dest_entry.grid(row=1, column=1, pady=4, sticky="ew")
        ctk.CTkButton(form, text="Browse", width=80,
                      command=self._browse_dest).grid(row=1, column=2, padx=6, pady=4)

        options = ctk.CTkFrame(self, fg_color="transparent")
        options.pack(fill="x", padx=20, pady=6)
        self.recursive_var = ctk.BooleanVar(
            value=bool(app.settings.get("recursive_scanning", False)))
        ctk.CTkCheckBox(options, text="Include subdirectories (recursive)",
                        variable=self.recursive_var).pack(side="left")
        self.scan_button = ctk.CTkButton(
            options, text="Scan & Preview", command=self.scan_and_preview)
        self.scan_button.pack(side="left", padx=10)
        self.confirm_button = ctk.CTkButton(
            options, text="Confirm Organization", state="disabled",
            command=self.confirm_organization)
        self.confirm_button.pack(side="left", padx=4)
        self.cancel_button = ctk.CTkButton(
            options, text="Cancel Task", fg_color="#444444", width=90,
            command=self._cancel_task)
        self.cancel_button.pack(side="left", padx=4)
        self.undo_button = ctk.CTkButton(
            options, text="Undo Last Batch", fg_color="#444444",
            command=self.undo_last_batch)
        self.undo_button.pack(side="left", padx=4)

        self.progress = ctk.CTkProgressBar(self, mode="indeterminate")
        self.progress.pack(fill="x", padx=20, pady=4)
        self.progress.set(0)
        self.status_label = ctk.CTkLabel(self, text="Select a directory and scan to preview.", anchor="w")
        self.status_label.pack(fill="x", padx=20, pady=2)

        tree_frame = ctk.CTkFrame(self)
        tree_frame.pack(fill="both", expand=True, padx=20, pady=6)
        self.preview_tree, scrollbar = make_treeview(
            tree_frame,
            columns=("category", "files", "size"),
            headings={"category": "Destination Category", "files": "Files", "size": "Total Size"},
            widths={"category": 260, "files": 120, "size": 160},
        )
        self.preview_tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)

        ctk.CTkLabel(self, text="Move Preview (source -> destination)",
                     font=("Sans", 12, "bold")).pack(anchor="w", padx=20, pady=(6, 2))
        self.detail_text = ctk.CTkTextbox(self, height=110, font=("Sans", 10))
        self.detail_text.pack(fill="both", expand=True, padx=20, pady=(0, 14))
        self.detail_text.configure(state="disabled")

        self._prefill_from_settings()

    # -- helpers -------------------------------------------------------------
    def _prefill_from_settings(self) -> None:
        scan_dir = self.app.settings.get("default_scan_directory", "")
        dest_dir = self.app.settings.get("default_destination_directory", "")
        if scan_dir:
            self.source_entry.insert(0, scan_dir)
        if dest_dir:
            self.dest_entry.insert(0, dest_dir)

    def set_source(self, path: str, *, start_scan: bool = False) -> None:
        self.source_entry.delete(0, "end")
        self.source_entry.insert(0, path)
        if not self.dest_entry.get().strip():
            self.dest_entry.insert(0, path)
        if start_scan:
            self.scan_and_preview()

    def _browse_source(self) -> None:
        chosen = filedialog.askdirectory(title="Select source directory")
        if chosen:
            self.source_entry.delete(0, "end")
            self.source_entry.insert(0, chosen)

    def _browse_dest(self) -> None:
        chosen = filedialog.askdirectory(title="Select destination directory")
        if chosen:
            self.dest_entry.delete(0, "end")
            self.dest_entry.insert(0, chosen)

    def _cancel_task(self) -> None:
        for key in ("organize_scan", "organize_exec", "organize_undo"):
            self.app.runner.cancel(key)

    def _set_status(self, text: str) -> None:
        self.status_label.configure(text=text)

    def _set_detail(self, text: str) -> None:
        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", text)
        self.detail_text.configure(state="disabled")

    # -- scanning ---------------------------------------------------------------
    def scan_and_preview(self) -> None:
        try:
            source = validate_directory(self.source_entry.get())
        except ValueError as exc:
            self.app.show_error("Invalid directory", str(exc))
            return
        dest_text = self.dest_entry.get().strip()
        if not dest_text:
            dest_text = str(source)
            self.dest_entry.insert(0, dest_text)
        try:
            destination = validate_directory(dest_text, must_exist=False)
        except ValueError as exc:
            self.app.show_error("Invalid destination", str(exc))
            return
        recursive = bool(self.recursive_var.get())
        category_map = self.app.category_map
        self._scan_started = time.monotonic()
        self.progress.start()
        self._set_status("Scanning…")
        self.confirm_button.configure(state="disabled")

        def worker(progress, cancel):
            return scan_directory(
                source, category_map=category_map, recursive=recursive,
                exclude_paths=[destination], cancellation=cancel)

        started = self.app.runner.submit(
            "organize_scan", worker,
            on_done=lambda scan: self._on_scan_done(scan, destination),
            on_error=self._on_error)
        if not started:
            self._set_status("A scan is already running.")
            self.progress.stop()

    def _on_scan_done(self, scan, destination) -> None:
        self.progress.stop()
        duration = int((time.monotonic() - self._scan_started) * 1000)
        self.app.repo.record_scan(
            root_path=str(scan.root), files_found=len(scan.files),
            total_bytes=scan.total_bytes, duration_ms=duration,
            category_breakdown=scan.category_breakdown())
        self.plan = build_plan(scan, destination)

        for item in self.preview_tree.get_children():
            self.preview_tree.delete(item)
        sizes: dict[str, int] = {}
        for move in self.plan.moves:
            sizes[move.category] = sizes.get(move.category, 0) + move.size
        for category, count in sorted(self.plan.category_counts.items()):
            self.preview_tree.insert("", "end", values=(
                category, count, human_size(sizes.get(category, 0))))

        lines = [f"{m.source}  ->  {m.destination}" for m in self.plan.moves[:300]]
        if len(self.plan.moves) > 300:
            lines.append(f"… and {len(self.plan.moves) - 300} more")
        if scan.errors:
            lines += ["", "Warnings:"] + scan.errors[:20]
        if self.plan.skipped:
            lines += ["", "Skipped:"] + self.plan.skipped[:20]
        self._set_detail("\n".join(lines) if lines else "No files to organise.")
        self._set_status(
            f"Found {len(scan.files)} file(s) in {len(self.plan.moves)} move(s) "
            f"across {len(self.plan.category_counts)} categor"
            f"{'y' if len(self.plan.category_counts) == 1 else 'ies'}.")
        self.confirm_button.configure(
            state="normal" if self.plan.moves else "disabled")

    # -- execution ----------------------------------------------------------------
    def confirm_organization(self) -> None:
        if self.plan is None or not self.plan.moves:
            return
        total = len(self.plan.moves)
        if self.app.settings.get("confirm_before_organize", True):
            if not self.app.confirm(
                    "Confirm Organization",
                    f"Move {total} file(s) into {self.plan.destination_root}?"):
                return
        plan = self.plan
        repo = self.app.repo
        self.progress.start()

        def worker(progress, cancel):
            def on_progress(done, total_files):
                progress(done / total_files if total_files else 0,
                         f"{done}/{total_files}")

            return execute_plan(plan, repository=repo, cancellation=cancel,
                                progress_callback=on_progress)

        started = self.app.runner.submit(
            "organize_exec", worker,
            on_progress=lambda payload: self._set_status(
                f"Organising… {payload[1]}"),
            on_done=self._on_execute_done, on_error=self._on_error)
        if not started:
            self._set_status("An organisation task is already running.")
            self.progress.stop()

    def _on_execute_done(self, result) -> None:
        self.progress.stop()
        self.progress.set(0)
        message = (f"Moved {len(result.moved)} file(s); "
                   f"{len(result.failed)} failed.")
        if result.cancelled:
            message += " Cancelled."
        if result.failed:
            details = "\n".join(
                f"{m.source}: {err}" for m, err in result.failed[:5])
            self._set_detail(details)
        self._set_status(message)
        self.app.notify(message)
        self.plan = None
        self.confirm_button.configure(state="disabled")
        dashboard = self.app.views.get("dashboard")
        if dashboard:
            dashboard.refresh()

    def undo_last_batch(self) -> None:
        batch_id = self.app.repo.get_last_move_batch_id()
        if not batch_id:
            self.app.notify("No completed organisation batch to undo.")
            return
        operations = [
            op for op in self.app.repo.get_operations_by_batch(batch_id)
            if op.status == "completed"]
        if not operations:
            self.app.notify("Nothing left to undo in the last batch.")
            return
        choice = messagebox.askyesnocancel(
            "Undo last batch",
            f"Undo {len(operations)} file move(s) in batch {batch_id[:8]}…?\n\n"
            "Yes = restore, renaming any conflicting originals to unique names\n"
            "No = restore, skipping any conflicting originals\n"
            "Cancel = abort")
        if choice is None:
            return
        policy = POLICY_RENAME if choice else POLICY_SKIP
        plan = plan_undo(operations, conflict_policy=policy)
        if not plan.moves:
            skipped = "\n".join(plan.skipped[:5])
            self._set_detail("Nothing could be restored:\n" + skipped)
            self.app.notify("Nothing could be restored.")
            return
        repo = self.app.repo
        self.progress.start()

        def worker(progress, cancel):
            return execute_undo(plan, repository=repo, cancellation=cancel)

        started = self.app.runner.submit(
            "organize_undo", worker, on_done=self._on_undo_done,
            on_error=self._on_error)
        if not started:
            self.progress.stop()
            self._set_status("Another task is already running.")

    def _on_undo_done(self, result) -> None:
        self.progress.stop()
        message = (f"Undo complete: restored {len(result.restored)} file(s), "
                   f"{len(result.failed)} failed.")
        self._set_status(message)
        self.app.notify(message)
        dashboard = self.app.views.get("dashboard")
        if dashboard:
            dashboard.refresh()

    def _on_error(self, traceback_text: str) -> None:
        self.progress.stop()
        self._set_status("Task failed — see error dialog.")
        self.app.show_error("SmartSort error", traceback_text[-800:])

    def on_show(self) -> None:
        pass
