"""Draw the application icon files from the SVG sources.

Run after changing an SVG: uv run python packaging/build_icons.py
"""

from __future__ import annotations

import io
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication

from castsnap.ui.icons import app_icon_pixmap

HERE = Path(__file__).parent
ICNS_SIZES = (32, 64, 128, 256, 512, 1024)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def draw(size: int, *, trim: bool = False) -> Image.Image:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    app_icon_pixmap(size, trim=trim).save(buffer, "PNG")
    return Image.open(io.BytesIO(buffer.data().data())).convert("RGBA")


def main() -> None:
    app = QGuiApplication([])
    *others, largest = [draw(size) for size in ICNS_SIZES]
    largest.save(HERE / "castsnap.icns", append_images=others)
    # Windows icons fill their square; the margin is a macOS convention.
    *others, largest = [draw(size, trim=True) for size in ICO_SIZES]
    sizes = [(size, size) for size in ICO_SIZES]
    largest.save(HERE / "castsnap.ico", sizes=sizes, append_images=others)
    app.quit()


if __name__ == "__main__":
    main()
