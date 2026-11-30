#!/usr/bin/env python3
#Author: FR-4 <frivera4@byu.edu>
#License: GPL-3.0
"""
Application entry point for Scripture Library Qt.
Initializes QApplication, registers desktop file name,
applies palette-aware stylesheet, and launches MainWindow.
"""

import sys
import os
from PySide6.QtWidgets import QApplication
from main_window import MainWindow, get_app_icon

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("scripturelibrary")
    app.setApplicationDisplayName("Scripture Library")
    # desktop file name association for Wayland / KWin / taskbar
    app.setDesktopFileName("scripturelibrary")

    # Set application-wide icon
    icon = get_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)

    # Load palette-aware stylesheet if present
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    qss_paths = [
        os.path.join(base_dir, "assets", "style.qss"),
        "/usr/share/scripturelibrary/assets/style.qss"
    ]
    for qss_path in qss_paths:
        if os.path.exists(qss_path):
            try:
                with open(qss_path, "r", encoding="utf-8") as f:
                    app.setStyleSheet(f.read())
                break
            except Exception:
                pass

    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
