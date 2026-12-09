"""Storage Analytics view: category/extension charts and largest files."""

from __future__ import annotations

import tkinter.filedialog as filedialog

import customtkinter as ctk

from app.gui.dashboard import _load_matplotlib
from app.gui.theme import make_treeview
from app.services.analytics_service import analyze_directory
from app.utils.file_utils import human_size
from app.utils.validators import validate_directory


class AnalyticsView(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self._figure_canvas = None

        ctk.CTkLabel(self, text="Storage Analytics", font=("Sans", 20, "bold")).pack(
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
        self.recursive_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(options, text="Include subdirectories",
                        variable=self.recursive_var).pack(side="left")
        ctk.CTkButton(options, text="Analyze Storage",
                      command=self.start_analysis).pack(side="left", padx=10)
        ctk.CTkButton(options, text="Cancel", fg_color="#444444", width=80,
                      command=lambda: self.app.runner.cancel("analytics")
                      ).pack(side="left")

        self.progress = ctk.CTkProgressBar(self, mode="indeterminate")
        self.progress.pack(fill="x", padx=20, pady=4)
        self.progress.set(0)
        self.summary_label = ctk.CTkLabel(
            self, text="Analyse a directory to see where storage goes.", anchor="w")
        self.summary_label.pack(fill="x", padx=20, pady=2)

        self.chart_frame = ctk.CTkFrame(self, fg_color="#242424", height=210)
        self.chart_frame.pack(fill="x", padx=20, pady=4)
        self.chart_frame.pack_propagate(False)
        self._empty_label = ctk.CTkLabel(
            self.chart_frame, text="Charts will appear here after an analysis.")
        self._empty_label.pack(pady=85)

        tables = ctk.CTkFrame(self, fg_color="transparent")
        tables.pack(fill="both", expand=True, padx=20, pady=6)
        tables.columnconfigure(0, weight=1)
        tables.columnconfigure(1, weight=1)

        left = ctk.CTkFrame(tables)
        left.grid(row=0, column=0, padx=(0, 6), sticky="nsew")
        ctk.CTkLabel(left, text="By Category", font=("Sans", 12, "bold")).pack(
            anchor="w", padx=8, pady=6)
        self.category_tree, _ = make_treeview(
            left, columns=("category", "files", "size", "share"),
            headings={"category": "Category", "files": "Files", "size": "Size",
                      "share": "Share"},
            widths={"category": 140, "files": 70, "size": 100, "share": 70})
        self.category_tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        right = ctk.CTkFrame(tables)
        right.grid(row=0, column=1, padx=(6, 0), sticky="nsew")
        ctk.CTkLabel(right, text="Largest Files", font=("Sans", 12, "bold")).pack(
            anchor="w", padx=8, pady=6)
        self.largest_tree, _ = make_treeview(
            right, columns=("name", "size", "category"),
            headings={"name": "File", "size": "Size", "category": "Category"},
            widths={"name": 200, "size": 100, "category": 120})
        self.largest_tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.extension_label = ctk.CTkLabel(
            self, text="Extension breakdown appears in the chart above.",
            anchor="w", font=("Sans", 10))
        self.extension_label.pack(fill="x", padx=20, pady=(0, 12))

        default_dir = app.settings.get("default_scan_directory", "")
        if default_dir:
            self.dir_entry.insert(0, default_dir)

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="Select directory to analyse")
        if chosen:
            self.dir_entry.delete(0, "end")
            self.dir_entry.insert(0, chosen)

    def start_analysis(self) -> None:
        try:
            root = validate_directory(self.dir_entry.get())
        except ValueError as exc:
            self.app.show_error("Invalid directory", str(exc))
            return
        recursive = bool(self.recursive_var.get())
        category_map = self.app.category_map
        self.progress.start()

        def worker(progress, cancel):
            return analyze_directory(root, recursive=recursive,
                                     category_map=category_map,
                                     cancellation=cancel)

        started = self.app.runner.submit(
            "analytics", worker, on_done=self._on_done,
            on_error=self._on_error)
        if not started:
            self.progress.stop()
            self.summary_label.configure(text="An analysis is already running.")

    def _on_done(self, report) -> None:
        self.progress.stop()
        breakdown = {
            cat: {"files": report.category_files[cat],
                  "bytes": report.category_bytes[cat]}
            for cat in report.category_files}
        self.app.repo.record_scan(
            root_path=str(report.root), files_found=report.total_files,
            total_bytes=report.total_bytes, category_breakdown=breakdown)
        self.summary_label.configure(
            text=(f"{report.total_files} file(s) • {human_size(report.total_bytes)}"
                  + (f" • {len(report.errors)} warning(s)" if report.errors else "")))

        for item in self.category_tree.get_children():
            self.category_tree.delete(item)
        for category in sorted(report.category_files,
                               key=lambda c: -report.category_bytes[c]):
            share = (100.0 * report.category_bytes[category] / report.total_bytes
                     if report.total_bytes else 0.0)
            self.category_tree.insert("", "end", values=(
                category, report.category_files[category],
                human_size(report.category_bytes[category]), f"{share:.1f}%"))

        for item in self.largest_tree.get_children():
            self.largest_tree.delete(item)
        for info in report.largest_files:
            self.largest_tree.insert("", "end", values=(
                info.path.name, human_size(info.size), info.category))

        top_extensions = report.extension_files.most_common(6)
        if top_extensions:
            self.extension_label.configure(text="Top extensions: " + ", ".join(
                f".{ext} ({count})" for ext, count in top_extensions))
        self._draw_charts(report)

    def _draw_charts(self, report) -> None:
        if report.total_bytes == 0:
            return
        self._empty_label.pack_forget()
        try:
            _load_matplotlib()
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
        except Exception:
            return
        figure = Figure(figsize=(9, 2.4), dpi=100, facecolor="#242424")
        ax = figure.add_subplot(1, 2, 1)
        ax.set_facecolor("#242424")
        sizes = [report.category_bytes[c] for c in report.category_bytes]
        ax.pie(sizes, labels=list(report.category_bytes),
               autopct=lambda p: f"{p:.0f}%" if p >= 6 else "",
               textprops={"color": "#ececec", "fontsize": 8},
               wedgeprops={"edgecolor": "#242424"})
        ax.set_title("Storage by Category", color="#ececec", fontsize=10)

        ax2 = figure.add_subplot(1, 2, 2)
        ax2.set_facecolor("#242424")
        top = report.extension_files.most_common(8)
        ax2.barh([f".{ext}" for ext, _ in top][::-1],
                 [count for _, count in top][::-1], color="#2e9e62")
        ax2.tick_params(colors="#a3a3a3", labelsize=8)
        for spine in ax2.spines.values():
            spine.set_color("#3d3d3d")
        ax2.set_title("Files by Extension (top 8)", color="#ececec", fontsize=10)
        figure.tight_layout()
        if self._figure_canvas is not None:
            self._figure_canvas.get_tk_widget().destroy()
        self._figure_canvas = FigureCanvasTkAgg(figure, master=self.chart_frame)
        self._figure_canvas.get_tk_widget().pack(fill="both", expand=True)
        self._figure_canvas.draw()

    def _on_error(self, traceback_text: str) -> None:
        self.progress.stop()
        self.summary_label.configure(text="Analysis failed — see error dialog.")
        self.app.show_error("SmartSort error", traceback_text[-800:])

    def on_show(self) -> None:
        pass
