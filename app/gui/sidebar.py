"""Sidebar navigation for the main window."""

from __future__ import annotations

from collections.abc import Callable

import customtkinter as ctk

from app.gui.theme import ACCENT, SIDEBAR_BG, SURFACE_ALT, TEXT

NAV_ITEMS: list[tuple[str, str]] = [
    ("dashboard", "Dashboard"),
    ("organizer", "Organize Files"),
    ("duplicates", "Duplicate Finder"),
    ("monitor", "Directory Monitor"),
    ("history", "Activity History"),
    ("analytics", "Storage Analytics"),
    ("settings", "Settings"),
]


class Sidebar(ctk.CTkFrame):
    def __init__(self, parent, on_navigate: Callable[[str], None]):
        super().__init__(parent, width=215, fg_color=SIDEBAR_BG, corner_radius=0)
        self._on_navigate = on_navigate
        self._buttons: dict[str, ctk.CTkButton] = {}

        self.propagate(False)
        ctk.CTkLabel(
            self, text="SmartSort", font=("Sans", 22, "bold"), text_color=TEXT,
        ).pack(padx=18, pady=(22, 2), anchor="w")
        ctk.CTkLabel(
            self, text="Intelligent File Organizer", font=("Sans", 10),
        ).pack(padx=18, pady=(0, 18), anchor="w")

        for key, label in NAV_ITEMS:
            button = ctk.CTkButton(
                self, text=label, anchor="w", height=38,
                fg_color="transparent", hover_color=SURFACE_ALT,
                text_color=TEXT, font=("Sans", 12),
                command=lambda k=key: self._on_navigate(k),
            )
            button.pack(fill="x", padx=10, pady=3)
            self._buttons[key] = button

        ctk.CTkLabel(
            self, text="v1.0.0", font=("Sans", 9),
        ).pack(side="bottom", padx=18, pady=12, anchor="w")

    def set_active(self, key: str) -> None:
        for name, button in self._buttons.items():
            button.configure(fg_color=ACCENT if name == key else "transparent")
