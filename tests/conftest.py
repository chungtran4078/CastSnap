import os
from collections.abc import Iterator
from pathlib import Path

import pytest

# Set before Qt is imported.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

from PySide6.QtCore import QSettings

from castsnap import workers
from castsnap.core.naming import numbered
from castsnap.i18n import use_language
from castsnap.ui.main_window import MainWindow


@pytest.fixture(autouse=True)
def vietnamese() -> Iterator[None]:
    """Give the checks of messages one fixed language."""
    use_language("vi")
    yield
    use_language("vi")


@pytest.fixture
def trash(tmp_path: Path, monkeypatch) -> Path:
    """Stand in for the system trash, so tests never touch the real one."""
    folder = tmp_path / "trash"
    folder.mkdir()

    def move(path: Path) -> bool:
        # Like a real trash, keep files of the same name from different folders apart.
        target = next(folder / name for name in numbered(path.name) if not (folder / name).exists())
        path.rename(target)
        return True

    monkeypatch.setattr(workers, "move_to_trash", move)
    return folder


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    return folder


@pytest.fixture
def window(qtbot, tmp_path: Path, trash: Path) -> Iterator[MainWindow]:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings)
    window.player.set_muted(True)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    yield window
    qtbot.waitUntil(lambda: window.queue.pending == 0)
    window.close()
