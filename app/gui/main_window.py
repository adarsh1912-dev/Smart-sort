"""Main window: sidebar navigation, status bar and view management."""

from __future__ import annotations

import tkinter as tk
import tkinter.messagebox as messagebox

import customtkinter as ctk

from app.config import AppPaths, default_settings, effective_category_map
from app.database.repository import Repository
from app.gui.sidebar import NAV_ITEMS, Sidebar
from app.gui.theme import style_treeview
from app.gui.workers import TaskRunner
from app.utils.logger import get_logger


class MainWindow(ctk.CTk):
    def __init__(self, paths: AppPaths | None = None):
        super().__init__()
        self.paths = paths or AppPaths.from_environment()
        self.paths.ensure_directories()
        self.logger = get_logger("smartsort", self.paths.log_path)
        self.repo = Repository(self.paths.db_path)
        self.settings: dict = {}
        self.reload_settings()

        ctk.set_appearance_mode(str(self.settings.get("theme", "Dark")))
        ctk.set_default_color_theme("green")
        style_treeview()

        self.title("SmartSort — Intelligent File Organizer")
        self.geometry("1180x780")
        self.minsize(960, 620)

        self.runner = TaskRunner(self)
        self.views: dict[str, ctk.CTkFrame] = {}
        self._current: str | None = None

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True)
        self.sidebar = Sidebar(body, on_navigate=self.show_view)
        self.sidebar.pack(side="left", fill="y")

        self.content = ctk.CTkFrame(body, fg_color="transparent")
        self.content.pack(side="left", fill="both", expand=True)

        self._status_var = tk.StringVar(value="Ready.")
        status = ctk.CTkLabel(
            self, textvariable=self._status_var, anchor="w",
            font=("Sans", 10))
        status.pack(fill="x", padx=12, pady=(2, 6))

        self._factories: dict[str, type] = {}
        self._create_views()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.show_view("dashboard")
        self.logger.info("SmartSort started (db=%s)", self.paths.db_path)

    # -- settings -----------------------------------------------------------------
    def reload_settings(self) -> None:
        merged = default_settings()
        merged.update(self.repo.get_all_settings())
        self.settings = merged

    @property
    def category_map(self) -> dict[str, list[str]]:
        custom = self.settings.get("custom_category_map") or {}
        return effective_category_map(custom)

    # -- views ---------------------------------------------------------------------
    def _create_views(self) -> None:
        """Register view factories; views are built lazily on first show.

        Creating every CustomTkinter frame hidden up-front triggers spurious
        draw callbacks on some Tk versions, so each view is only built when
        the user (or a quick action) first navigates to it.
        """
        from app.gui.analytics_view import AnalyticsView
        from app.gui.dashboard import DashboardView
        from app.gui.duplicate_view import DuplicateView
        from app.gui.history_view import HistoryView
        from app.gui.monitor_view import MonitorView
        from app.gui.organizer_view import OrganizerView
        from app.gui.settings_view import SettingsView

        self._factories = {
            "dashboard": DashboardView,
            "organizer": OrganizerView,
            "duplicates": DuplicateView,
            "monitor": MonitorView,
            "history": HistoryView,
            "analytics": AnalyticsView,
            "settings": SettingsView,
        }

    def _ensure_view(self, key: str) -> ctk.CTkFrame:
        if key not in self.views:
            self.views[key] = self._factories[key](self.content, self)
        return self.views[key]

    def show_view(self, key: str) -> None:
        if key not in self._factories:
            return
        target = self._ensure_view(key)
        for view in self.views.values():
            if view is target:
                view.pack(fill="both", expand=True)
            else:
                view.pack_forget()
        self.sidebar.set_active(key)
        self._current = key
        handler = getattr(self.views[key], "on_show", None)
        if callable(handler):
            handler()

    # -- user feedback ---------------------------------------------------------------
    def notify(self, message: str) -> None:
        self._status_var.set(message)
        self.logger.info(message)

    def show_error(self, title: str, message: str) -> None:
        self._status_var.set(f"{title}: {message}")
        self.logger.error("%s: %s", title, message)
        messagebox.showerror(title, message, parent=self)

    def confirm(self, title: str, message: str) -> bool:
        return bool(messagebox.askyesno(title, message, parent=self))

    # -- shutdown ------------------------------------------------------------------------
    def on_close(self) -> None:
        self.logger.info("SmartSort shutting down")
        monitor_view = self.views.get("monitor")
        shutdown = getattr(monitor_view, "shutdown", None)
        if callable(shutdown):
            shutdown()
        self.runner.shutdown(timeout=3.0)
        self.destroy()
