"""Dashboard: real statistics from SQLite plus quick actions and charts."""

from __future__ import annotations

import tkinter.filedialog as filedialog

import customtkinter as ctk

matplotlib = None  # charts are optional at import time; loaded lazily


def _load_matplotlib():
    global matplotlib
    if matplotlib is None:
        import matplotlib as mpl

        mpl.use("TkAgg")
        matplotlib = mpl
    return matplotlib


class DashboardView(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self._stat_labels: dict[str, ctk.CTkLabel] = {}

        ctk.CTkLabel(self, text="Dashboard", font=("Sans", 20, "bold")).pack(
            anchor="w", padx=20, pady=(16, 4))
        ctk.CTkLabel(
            self, text="Overview of scans, organisation and storage.",
            font=("Sans", 11),
        ).pack(anchor="w", padx=20, pady=(0, 12))

        cards = [
            ("files_scanned", "Total Files Scanned"),
            ("files_organized", "Total Files Organized"),
            ("duplicates_detected", "Duplicate Copies Found"),
            ("storage_analyzed", "Storage Analyzed"),
            ("monitored", "Monitored Directories"),
        ]
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=4)
        for index, (key, title) in enumerate(cards):
            row.columnconfigure(index, weight=1)
            card = ctk.CTkFrame(row, fg_color="#2b2b2b", corner_radius=8)
            card.grid(row=0, column=index, padx=5, sticky="nsew")
            ctk.CTkLabel(card, text=title, font=("Sans", 10)).pack(
                padx=10, pady=(10, 2), anchor="w")
            label = ctk.CTkLabel(card, text="0", font=("Sans", 20, "bold"))
            label.pack(padx=10, pady=(0, 10), anchor="w")
            self._stat_labels[key] = label

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.pack(fill="x", padx=20, pady=12)
        for text, command in [
            ("Scan Directory", self._quick_scan),
            ("Organize Files", lambda: self.app.show_view("organizer")),
            ("Find Duplicates", lambda: self.app.show_view("duplicates")),
            ("Start Monitoring", lambda: self.app.show_view("monitor")),
        ]:
            ctk.CTkButton(actions, text=text, command=command).pack(
                side="left", padx=(0, 8))

        self._chart_title = ctk.CTkLabel(
            self, text="Storage by Category / Recent Activity",
            font=("Sans", 13, "bold"))
        self._chart_title.pack(anchor="w", padx=20, pady=(8, 2))
        self.chart_frame = ctk.CTkFrame(self, fg_color="#242424", height=230)
        self.chart_frame.pack(fill="x", padx=20, pady=4)
        self.chart_frame.pack_propagate(False)
        self._empty_label = ctk.CTkLabel(
            self.chart_frame,
            text="No scans yet — scan a directory to see storage charts.",
        )
        self._empty_label.pack(pady=90)
        self._figure_canvas = None

        ctk.CTkLabel(self, text="Recent Operations", font=("Sans", 13, "bold")).pack(
            anchor="w", padx=20, pady=(10, 2))
        self.recent_text = ctk.CTkTextbox(self, height=110, font=("Sans", 10))
        self.recent_text.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        self.recent_text.configure(state="disabled")

    # -- actions ------------------------------------------------------------
    def _quick_scan(self) -> None:
        chosen = filedialog.askdirectory(title="Select directory to scan")
        if not chosen:
            return
        self.app.show_view("organizer")
        view = self.app.views.get("organizer")
        if view:
            view.set_source(chosen, start_scan=True)

    # -- refresh --------------------------------------------------------------
    def on_show(self) -> None:
        self.refresh()
    def refresh(self) -> None:
        from app.utils.file_utils import human_size

        stats = self.app.repo.dashboard_stats()
        self._stat_labels["files_scanned"].configure(
            text=str(stats["total_files_scanned"]))
        self._stat_labels["files_organized"].configure(
            text=str(stats["total_files_organized"]))
        self._stat_labels["duplicates_detected"].configure(
            text=str(stats["total_duplicates_detected"]))
        self._stat_labels["storage_analyzed"].configure(
            text=human_size(stats["total_storage_analyzed"]))
        self._stat_labels["monitored"].configure(
            text=str(stats["monitored_directories"]))

        recent = self.app.repo.recent_operations(limit=8)
        lines = []
        for op in recent:
            lines.append(
                f"{op.created_at}  {op.operation_type:<18} {op.status:<10} "
                f"{op.source_path or ''} -> {op.destination_path or ''}")
        text = "\n".join(lines) if lines else "No operations recorded yet."
        self.recent_text.configure(state="normal")
        self.recent_text.delete("1.0", "end")
        self.recent_text.insert("1.0", text)
        self.recent_text.configure(state="disabled")
        self._draw_charts(stats)

    def _draw_charts(self, stats: dict) -> None:
        category_bytes = {
            k: v for k, v in stats.get("category_bytes", {}).items() if v > 0}
        activity = self.app.repo.activity_by_day(days=14)
        if not category_bytes and not activity:
            if self._figure_canvas is not None:
                self._figure_canvas.get_tk_widget().destroy()
                self._figure_canvas = None
            self._empty_label.pack(pady=90)
            return
        self._empty_label.pack_forget()
        try:
            mpl = _load_matplotlib()
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
        except Exception:
            return
        figure = Figure(figsize=(9, 2.6), dpi=100, facecolor="#242424")
        if category_bytes:
            ax = figure.add_subplot(1, 2, 1)
            ax.set_facecolor("#242424")
            ax.pie(list(category_bytes.values()), labels=list(category_bytes),
                   autopct=lambda p: f"{p:.0f}%" if p >= 6 else "",
                   textprops={"color": "#ececec", "fontsize": 8},
                   wedgeprops={"edgecolor": "#242424"})
            ax.set_title("Storage by Category", color="#ececec", fontsize=10)
        if activity:
            ax2 = figure.add_subplot(1, 2, 2)
            ax2.set_facecolor("#242424")
            days = sorted(activity)
            ax2.bar([d[5:] for d in days], [activity[d] for d in days],
                    color="#2e9e62")
            ax2.tick_params(colors="#a3a3a3", labelsize=8)
            for spine in ax2.spines.values():
                spine.set_color("#3d3d3d")
            ax2.set_title("Operations (last 14 days)", color="#ececec", fontsize=10)
        figure.tight_layout()
        if self._figure_canvas is not None:
            self._figure_canvas.get_tk_widget().destroy()
        self._figure_canvas = FigureCanvasTkAgg(figure, master=self.chart_frame)
        self._figure_canvas.get_tk_widget().pack(fill="both", expand=True)
        self._figure_canvas.draw()
