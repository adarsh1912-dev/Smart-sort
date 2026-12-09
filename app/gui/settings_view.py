"""Settings view: paths, preferences, theme, custom category mappings."""

from __future__ import annotations

import json
import tkinter.filedialog as filedialog

import customtkinter as ctk

from app.utils.validators import validate_category_map, validate_directory

CUSTOM_MAP_HELP = (
    'Custom extension mappings as JSON, for example:\n'
    '{"Documents": ["md", "txt"], "Images": ["heic"]}\n'
    "Extensions listed here override the default categories."
)


class SettingsView(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app

        ctk.CTkLabel(self, text="Settings", font=("Sans", 20, "bold")).pack(
            anchor="w", padx=20, pady=(16, 8))

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=20, pady=4)
        scroll.columnconfigure(1, weight=1)

        # Directories
        ctk.CTkLabel(scroll, text="Default scan directory", anchor="w").grid(
            row=0, column=0, padx=(0, 8), pady=6, sticky="w")
        self.scan_entry = ctk.CTkEntry(scroll)
        self.scan_entry.grid(row=0, column=1, pady=6, sticky="ew")
        ctk.CTkButton(scroll, text="Browse", width=80,
                      command=lambda: self._browse(self.scan_entry)).grid(
                          row=0, column=2, padx=6, pady=6)
        ctk.CTkLabel(scroll, text="Default destination directory", anchor="w").grid(
            row=1, column=0, padx=(0, 8), pady=6, sticky="w")
        self.dest_entry = ctk.CTkEntry(scroll)
        self.dest_entry.grid(row=1, column=1, pady=6, sticky="ew")
        ctk.CTkButton(scroll, text="Browse", width=80,
                      command=lambda: self._browse(self.dest_entry)).grid(
                          row=1, column=2, padx=6, pady=6)

        # Theme
        ctk.CTkLabel(scroll, text="Theme", anchor="w").grid(
            row=2, column=0, padx=(0, 8), pady=6, sticky="w")
        self.theme_var = ctk.StringVar(value="Dark")
        ctk.CTkOptionMenu(scroll, variable=self.theme_var,
                          values=["Dark", "Light", "System"],
                          width=160).grid(row=2, column=1, pady=6, sticky="w")

        # Preferences
        self.recursive_var = ctk.BooleanVar(value=False)
        self.auto_var = ctk.BooleanVar(value=False)
        self.monitor_recursive_var = ctk.BooleanVar(value=False)
        self.confirm_org_var = ctk.BooleanVar(value=True)
        self.confirm_del_var = ctk.BooleanVar(value=True)
        prefs = [
            (3, "Recursive scanning by default", self.recursive_var),
            (4, "Auto-organize newly detected files (monitoring preference)",
             self.auto_var),
            (5, "Watch subdirectories when monitoring", self.monitor_recursive_var),
            (6, "Confirm before organizing files", self.confirm_org_var),
            (7, "Confirm before deleting duplicates", self.confirm_del_var),
        ]
        for row, text, var in prefs:
            ctk.CTkCheckBox(scroll, text=text, variable=var).grid(
                row=row, column=0, columnspan=3, padx=0, pady=5, sticky="w")

        # Custom category mappings
        ctk.CTkLabel(scroll, text="Custom category mappings",
                     font=("Sans", 12, "bold")).grid(
                         row=8, column=0, columnspan=3, pady=(14, 2), sticky="w")
        ctk.CTkLabel(scroll, text=CUSTOM_MAP_HELP, anchor="w",
                     font=("Sans", 10)).grid(
                         row=9, column=0, columnspan=3, pady=2, sticky="w")
        self.custom_text = ctk.CTkTextbox(scroll, height=110, font=("Sans", 11))
        self.custom_text.grid(row=10, column=0, columnspan=3, pady=6, sticky="ew")
        ctk.CTkButton(scroll, text="Reset Mappings to Defaults",
                      fg_color="#444444", width=200,
                      command=self._reset_mappings).grid(
                          row=11, column=0, pady=4, sticky="w")

        self.status_label = ctk.CTkLabel(scroll, text="", anchor="w")
        self.status_label.grid(row=12, column=0, columnspan=3, pady=6, sticky="w")

        self.save_button = ctk.CTkButton(
            self, text="Save Settings", command=self.save)
        self.save_button.pack(padx=20, pady=(6, 16), anchor="w")
        self.on_show()

    # -- helpers -----------------------------------------------------------------
    def _browse(self, entry: ctk.CTkEntry) -> None:
        chosen = filedialog.askdirectory(title="Select directory")
        if chosen:
            entry.delete(0, "end")
            entry.insert(0, chosen)

    def _reset_mappings(self) -> None:
        self.custom_text.delete("1.0", "end")
        self.custom_text.insert("1.0", "{}")

    def on_show(self) -> None:
        settings = self.app.settings
        for entry, key in ((self.scan_entry, "default_scan_directory"),
                           (self.dest_entry, "default_destination_directory")):
            entry.delete(0, "end")
            if settings.get(key):
                entry.insert(0, str(settings[key]))
        self.theme_var.set(str(settings.get("theme", "Dark")))
        self.recursive_var.set(bool(settings.get("recursive_scanning", False)))
        self.auto_var.set(bool(settings.get("auto_organize", False)))
        self.monitor_recursive_var.set(
            bool(settings.get("monitor_recursive", False)))
        self.confirm_org_var.set(bool(settings.get("confirm_before_organize", True)))
        self.confirm_del_var.set(bool(settings.get("confirm_before_delete", True)))
        custom = settings.get("custom_category_map") or {}
        self.custom_text.delete("1.0", "end")
        self.custom_text.insert(
            "1.0", json.dumps(custom, indent=2) if custom else "{}")
        self.status_label.configure(text="")

    # -- saving ---------------------------------------------------------------------
    def save(self) -> None:
        try:
            scan_dir = self.scan_entry.get().strip()
            dest_dir = self.dest_entry.get().strip()
            if scan_dir:
                validate_directory(scan_dir)
            if dest_dir:
                validate_directory(dest_dir)
            raw = self.custom_text.get("1.0", "end").strip() or "{}"
            parsed = json.loads(raw)
            custom_map = validate_category_map(parsed)
        except (ValueError, json.JSONDecodeError) as exc:
            self.status_label.configure(text=f"Could not save: {exc}")
            self.app.show_error("Invalid settings", str(exc))
            return

        new_settings = {
            "default_scan_directory": scan_dir,
            "default_destination_directory": dest_dir,
            "theme": self.theme_var.get(),
            "recursive_scanning": bool(self.recursive_var.get()),
            "auto_organize": bool(self.auto_var.get()),
            "monitor_recursive": bool(self.monitor_recursive_var.get()),
            "confirm_before_organize": bool(self.confirm_org_var.get()),
            "confirm_before_delete": bool(self.confirm_del_var.get()),
            "custom_category_map": custom_map,
        }
        for key, value in new_settings.items():
            self.app.repo.set_setting(key, value)
        self.app.reload_settings()
        self.status_label.configure(text="Settings saved.")
        self.app.notify("Settings saved.")
