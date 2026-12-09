#!/usr/bin/env python3
"""SmartSort — Intelligent File Organizer.

Entry point. All application logic lives in the ``app`` package; this file
only wires paths/logging and starts the main window.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> int:
    try:
        from app.gui.main_window import MainWindow
    except ImportError as exc:
        print(
            "SmartSort could not start its graphical interface.\n"
            f"Missing component: {exc}\n"
            "Install dependencies with:  pip install -r requirements.txt\n"
            "On Linux, Tkinter may need a system package "
            "(e.g. Debian/Ubuntu: sudo apt install python3-tk).",
            file=sys.stderr,
        )
        return 1
    window = MainWindow()
    window.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
