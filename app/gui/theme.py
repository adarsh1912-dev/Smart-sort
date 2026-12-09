"""Shared theme constants and ttk styling for tables/charts."""

from __future__ import annotations

import tkinter.ttk as ttk

BG = "#1e1e1e"
SIDEBAR_BG = "#242424"
SURFACE = "#2b2b2b"
SURFACE_ALT = "#333333"
BORDER = "#3d3d3d"
TEXT = "#ececec"
MUTED = "#a3a3a3"
ACCENT = "#2e9e62"
ACCENT_HOVER = "#37b673"
DANGER = "#c0392b"
DANGER_HOVER = "#d64533"

BASE_FONT = ("Sans", 12)
HEADING_FONT = ("Sans", 17, "bold")
SUBHEADING_FONT = ("Sans", 13, "bold")
SMALL_FONT = ("Sans", 10)
MONO_FONT = ("Sans", 10)


def style_treeview() -> None:
    """Style ttk.Treeview widgets to match the dark application theme."""
    style = ttk.Style()
    style.theme_use("clam")
    style.configure(
        "SmartSort.Treeview",
        background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
        rowheight=28, borderwidth=0, font=BASE_FONT,
    )
    style.configure(
        "SmartSort.Treeview.Heading",
        background=SURFACE_ALT, foreground=TEXT, font=SUBHEADING_FONT,
        borderwidth=0,
    )
    style.map(
        "SmartSort.Treeview",
        background=[("selected", ACCENT)],
        foreground=[("selected", "#ffffff")],
    )


def make_treeview(parent, columns: tuple[str, ...], headings: dict[str, str],
                  widths: dict[str, int] | None = None):
    """Build a styled Treeview with a scrollbar."""
    widths = widths or {}
    tree = ttk.Treeview(parent, columns=columns, show="headings",
                        style="SmartSort.Treeview")
    for column in columns:
        tree.heading(column, text=headings.get(column, column))
        tree.column(column, width=widths.get(column, 140),
                    anchor="w", stretch=column in ("source", "path", "location"))
    scrollbar = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    return tree, scrollbar
