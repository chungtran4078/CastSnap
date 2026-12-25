"""Steps that the tests of the window share."""

from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from castsnap.ui.main_window import MainWindow
from video_factory import read_index

TIMES = [index * 40 for index in range(75)]


def open_video(qtbot, window: MainWindow, root: Path, video: Path) -> None:
    window.open_project(root)
    window.open_video(video)
    qtbot.waitUntil(lambda: window.view.shown_us == 0 and window._video_size is not None)


def start(window: MainWindow, *names: str) -> None:
    for name in names:
        QTest.keyClicks(window.panel.new_name, name)
        QTest.keyClick(window.panel.new_name, Qt.Key.Key_Return)
    window.panel.start_button.click()


def show_frame(qtbot, window: MainWindow, index: int) -> None:
    window.player.seek(index * 40 + 1)
    qtbot.waitUntil(lambda: window.view.shown_us == index * 40_000)


def saved_index(path: Path) -> int:
    with Image.open(path) as image:
        return read_index(np.asarray(image.convert("RGB")))


def wait_saved(qtbot, window: MainWindow) -> None:
    qtbot.waitUntil(lambda: window.queue.pending == 0)


def drag_region(window: MainWindow, start: tuple[int, int], end: tuple[int, int]) -> None:
    """Drag between two points given in the pixels of a 640 x 360 video."""
    window.grab()
    view = window.view._view_rect()

    def at(x: int, y: int) -> QPoint:
        return QPoint(round(view.x + x / 640 * view.width), round(view.y + y / 360 * view.height))

    QTest.mousePress(window.view, Qt.MouseButton.LeftButton, pos=at(*start))
    QTest.mouseMove(window.view, at((start[0] + end[0]) // 2, (start[1] + end[1]) // 2))
    QTest.mouseMove(window.view, at(*end))
    QTest.mouseRelease(window.view, Qt.MouseButton.LeftButton, pos=at(*end))
