"""Activity History view: search/filter/paginate SQLite operations, undo."""

from __future__ import annotations

import tkinter.messagebox as messagebox

import customtkinter as ctk

from app.core.undo_manager import POLICY_RENAME, POLICY_SKIP, execute_undo, plan_undo
from app.gui.theme import make_treeview
from app.utils.file_utils import human_size
from app.utils.validators import validate_date_string

TYPE_OPTIONS = ["All", "move", "undo", "duplicate_scan", "duplicate_delete",
                "monitor", "scan"]
STATUS_OPTIONS = ["All", "completed", "failed", "undone"]
PAGE_SIZE = 50


class HistoryView(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.page = 0
        self.total_count = 0

        ctk.CTkLabel(self, text="Activity History", font=("Sans", 20, "bold")).pack(
            anchor="w", padx=20, pady=(16, 8))

        filters = ctk.CTkFrame(self, fg_color="transparent")
        filters.pack(fill="x", padx=20, pady=2)
        self.search_entry = ctk.CTkEntry(filters, placeholder_text="Search paths…", width=200)
        self.search_entry.pack(side="left", padx=(0, 8))
        self.type_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(filters, variable=self.type_var, values=TYPE_OPTIONS,
                          width=150).pack(side="left", padx=4)
        self.status_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(filters, variable=self.status_var, values=STATUS_OPTIONS,
                          width=120).pack(side="left", padx=4)
        self.sort_var = ctk.StringVar(value="Newest first")
        ctk.CTkOptionMenu(filters, variable=self.sort_var,
                          values=["Newest first", "Oldest first"],
                          width=130).pack(side="left", padx=4)
        ctk.CTkLabel(filters, text="From (YYYY-MM-DD)").pack(side="left", padx=(10, 2))
        self.from_entry = ctk.CTkEntry(filters, width=105)
        self.from_entry.pack(side="left", padx=2)
        ctk.CTkLabel(filters, text="To").pack(side="left", padx=(6, 2))
        self.to_entry = ctk.CTkEntry(filters, width=105)
        self.to_entry.pack(side="left", padx=2)
        ctk.CTkButton(filters, text="Apply Filters", width=110,
                      command=self.apply_filters).pack(side="left", padx=8)

        tree_frame = ctk.CTkFrame(self)
        tree_frame.pack(fill="both", expand=True, padx=20, pady=8)
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)
        self.tree, scrollbar = make_treeview(
            tree_frame,
            columns=("time", "type", "source", "destination", "category",
                     "size", "status"),
            headings={"time": "Time", "type": "Type", "source": "Source",
                      "destination": "Destination", "category": "Category",
                      "size": "Size", "status": "Status"},
            widths={"time": 140, "type": 110, "source": 300,
                    "destination": 300, "category": 110, "size": 85,
                    "status": 90})
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(fill="x", padx=20, pady=(0, 14))
        ctk.CTkButton(bottom, text="Previous", width=90,
                      command=self.previous_page).pack(side="left", padx=4)
        ctk.CTkButton(bottom, text="Next", width=90,
                      command=self.next_page).pack(side="left", padx=4)
        self.page_label = ctk.CTkLabel(bottom, text="Page 1 of 1")
        self.page_label.pack(side="left", padx=10)
        ctk.CTkButton(bottom, text="Undo Selected Batch", fg_color="#444444",
                      command=self.undo_selected).pack(side="left", padx=10)
        self.clear_button = ctk.CTkButton(
            bottom, text="Clear History", fg_color="#c0392b", width=120,
            command=self.clear_history)
        self.clear_button.pack(side="right")

    # -- querying ------------------------------------------------------------------
    def _filters(self) -> dict:
        try:
            date_from = validate_date_string(self.from_entry.get())
            date_to = validate_date_string(self.to_entry.get())
        except ValueError as exc:
            self.app.show_error("Invalid date filter", str(exc))
            raise
        status_text = self.status_var.get()
        return {
            "search": self.search_entry.get().strip(),
            "operation_type": self.type_var.get(),
            "status": None if status_text == "All" else status_text,
            "date_from": date_from,
            "date_to": date_to,
            "ascending": self.sort_var.get() == "Oldest first",
        }

    def reload(self) -> None:
        try:
            filters = self._filters()
        except ValueError:
            return
        total_pages = max(1, (self.app.repo.count_operations(
            search=filters["search"], operation_type=filters["operation_type"],
            status=filters["status"], date_from=filters["date_from"],
            date_to=filters["date_to"]) + PAGE_SIZE - 1) // PAGE_SIZE)
        self.page = min(self.page, total_pages - 1)
        operations = self.app.repo.get_operations(
            **filters, limit=PAGE_SIZE, offset=self.page * PAGE_SIZE)
        self.total_count = total_pages * PAGE_SIZE  # label uses pages below
        for item in self.tree.get_children():
            self.tree.delete(item)
        for op in operations:
            self.tree.insert("", "end", iid=str(op.id), values=(
                op.created_at, op.operation_type, op.source_path or "",
                op.destination_path or "", op.category or "",
                human_size(op.size_bytes), op.status))
        self.page_label.configure(
            text=f"Page {self.page + 1} of {total_pages}  •  {len(operations)} shown")

    def apply_filters(self) -> None:
        self.page = 0
        self.reload()

    def previous_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self.reload()

    def next_page(self) -> None:
        self.page += 1
        before = self.page
        self.reload()
        # reload() clamps to the last page; detect no-op growth
        if "Page 1 of 1" in self.page_label.cget("text") and before > 0:
            self.page = 0
            self.reload()

    # -- actions ---------------------------------------------------------------------
    def undo_selected(self) -> None:
        selection = self.tree.selection()
        if not selection:
            self.app.notify("Select an operation row first.")
            return
        op_id = int(selection[0])
        operations = self.app.repo.get_operations(limit=10000)
        target = next((op for op in operations if op.id == op_id), None)
        if target is None or not target.batch_id:
            self.app.notify("That operation has no batch to undo.")
            return
        batch_ops = [op for op in self.app.repo.get_operations_by_batch(target.batch_id)
                     if op.status == "completed"]
        if not batch_ops:
            self.app.notify("That batch has nothing left to undo.")
            return
        choice = messagebox.askyesnocancel(
            "Undo batch",
            f"Undo {len(batch_ops)} operation(s) in this batch?\n\n"
            "Yes = rename conflicting restores to unique names\n"
            "No = skip conflicting restores\nCancel = abort")
        if choice is None:
            return
        policy = POLICY_RENAME if choice else POLICY_SKIP
        plan = plan_undo(batch_ops, conflict_policy=policy)
        if not plan.moves:
            self.app.notify("Nothing in this batch can be restored.")
            return
        repo = self.app.repo

        def worker(progress, cancel):
            return execute_undo(plan, repository=repo, cancellation=cancel)

        self.app.runner.submit(
            "history_undo", worker,
            on_done=lambda result: self._on_undo_done(result),
            on_error=lambda tb: self.app.show_error("Undo failed", tb[-800:]))

    def _on_undo_done(self, result) -> None:
        message = (f"Undo complete: restored {len(result.restored)}, "
                   f"failed {len(result.failed)}.")
        self.app.notify(message)
        self.reload()

    def clear_history(self) -> None:
        if not self.app.confirm(
                "Clear history",
                "Delete all recorded operations and scan history?\n"
                "Settings and monitored directories are kept. This cannot be undone."):
            return
        self.app.repo.clear_history()
        self.page = 0
        self.reload()
        self.app.notify("History cleared.")

    def on_show(self) -> None:
        if self.page == 0:
            self.reload()
