"""Entry point."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Qt reads this when the first player is created. The frame times rely on this backend.
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from castsnap import __version__
from castsnap.i18n import use_language
from castsnap.ui.icons import app_icon
from castsnap.ui.language import initial_language
from castsnap.ui.main_window import MainWindow
from castsnap.ui.theme import apply_theme


def open_settings() -> QSettings:
    """Return the user's settings, or those in a file given for testing the app."""
    file = os.environ.get("CASTSNAP_SETTINGS")
    if file:
        return QSettings(file, QSettings.Format.IniFormat)
    return QSettings("CastSnap", "CastSnap")


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("CastSnap")
    app.setApplicationVersion(__version__)
    settings = open_settings()
    use_language(initial_language(settings))
    app.setWindowIcon(app_icon())
    apply_theme(app)
    window = MainWindow(settings)
    window.show()
    # ``castsnap <folder>`` opens a project directly.
    if len(app.arguments()) > 1:
        window.open_project(Path(app.arguments()[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
