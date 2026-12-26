"""Automatic capture and own areas, in the real window with real playback."""

from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from castsnap import auto_saver
from castsnap.core.errors import CaptureError
from castsnap.core.geometry import Region
from castsnap.ui.main_window import MainWindow
from video_factory import make_video
from window_tools import TIMES, drag_region, open_video, saved_index, show_frame, wait_saved


def prepare(qtbot, window: MainWindow, root: Path, *names: str, auto: str = "frame") -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES, size=(640, 360)))
    for name in names:
        window._add_character(name)
    window.panel.auto.button(auto).click()


def frames(root: Path, name: str) -> list[int]:
    folder = root / name
    return sorted(map(saved_index, folder.iterdir())) if folder.exists() else []


def play_to_end(qtbot, window: MainWindow) -> None:
    window.player.toggle()
    qtbot.waitUntil(lambda: window.player.is_playing)
    qtbot.waitUntil(lambda: not window.player.is_playing, timeout=10_000)
    wait_saved(qtbot, window)


def play_until(qtbot, window: MainWindow, time_ms: int) -> None:
    window.player.toggle()
    qtbot.waitUntil(lambda: window.view.shown_us >= time_ms * 1000)


def test_playing_saves_every_frame(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan")
    assert window.auto.run is None
    play_to_end(qtbot, window)
    assert frames(root, "Lan") == list(range(75))
    assert window.panel.is_capturing
    assert window.panel.button("Lan").count == 75
    assert len(window._lanes["Lan"].times_us) == 75


@pytest.mark.parametrize("rate", [0.5, 2.0])
def test_no_frame_is_lost_at_another_speed(
    qtbot, window: MainWindow, root: Path, rate: float
) -> None:
    prepare(qtbot, window, root, "Lan")
    window._set_rate(rate)
    if rate < 1:
        show_frame(qtbot, window, 45)
    play_to_end(qtbot, window)
    assert frames(root, "Lan") == list(range(45 if rate < 1 else 0, 75))


def test_interval_picks_the_frame_at_each_tick(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan", auto="interval")
    assert window.panel.interval.field.value() == 500
    play_to_end(qtbot, window)
    assert frames(root, "Lan") == [tick // 40 for tick in range(0, 3000, 500)]


def test_pause_stops_and_play_continues(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan")
    received: list[int] = []
    window.player.position_changed.connect(received.append)
    play_until(qtbot, window, 600)
    window.player.toggle()
    last = received[-1] // 40_000
    wait_saved(qtbot, window)
    saved = frames(root, "Lan")
    assert saved == list(range(last + 1))
    qtbot.wait(300)
    assert frames(root, "Lan") == saved
    play_to_end(qtbot, window)
    assert frames(root, "Lan") == list(range(75))


def test_each_character_gets_its_own_area(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan", "Minh", "Hoa", auto="interval")
    lan, minh, hoa = window._project.characters
    lan.region, minh.region = Region(0, 0, 200, 100), Region(300, 50, 120, 240)
    window._set_takes_part(hoa, False)
    play_to_end(qtbot, window)
    for name, size in (("Lan", (200, 100)), ("Minh", (120, 240))):
        images = list((root / name).iterdir())
        assert len(images) == 6
        for path in images:
            with Image.open(path) as image:
                assert image.size == size
    assert frames(root, "Hoa") == []


def test_seeking_does_not_capture_what_was_skipped(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan")
    play_until(qtbot, window, 300)
    before = window.view.shown_us // 40_000
    window.player.seek(2200)
    qtbot.waitUntil(lambda: not window.player.is_playing, timeout=10_000)
    wait_saved(qtbot, window)
    saved = frames(root, "Lan")
    assert set(range(before)) <= set(saved)
    assert set(range(57, 75)) <= set(saved)
    assert not set(range(before + 4, 40)) & set(saved)


def test_playing_again_saves_nothing_twice(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan", auto="interval")
    play_to_end(qtbot, window)
    play_to_end(qtbot, window)
    assert len(list((root / "Lan").iterdir())) == 6


def test_undo_takes_back_the_whole_run(
    qtbot,
    window: MainWindow,
    root: Path,
    trash: Path,
) -> None:
    prepare(qtbot, window, root, "Lan")
    QTest.keyClick(window, Qt.Key.Key_1)
    window.panel.set_capturing(True)
    show_frame(qtbot, window, 10)
    QTest.keyClick(window, Qt.Key.Key_1)
    show_frame(qtbot, window, 40)
    play_until(qtbot, window, 2000)
    window._undo()
    assert not window.player.is_playing
    wait_saved(qtbot, window)
    assert frames(root, "Lan") == [10]
    assert len(list(trash.iterdir())) >= 10
    assert window.panel.button("Lan").count == 1
    assert window._lanes["Lan"].times_us == [400_000]
    window._undo()
    wait_saved(qtbot, window)
    assert frames(root, "Lan") == []
    assert not window.queue.can_undo


def test_a_changed_setting_applies_while_playing(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan")
    received: list[int] = []
    window.player.position_changed.connect(received.append)
    play_until(qtbot, window, 400)
    window.panel.auto.button("off").click()
    stopped = received[-1] // 40_000
    play_until_us = window.view.shown_us + 600_000
    qtbot.waitUntil(lambda: window.view.shown_us >= play_until_us)
    window.player.pause()
    wait_saved(qtbot, window)
    assert frames(root, "Lan") == list(range(stopped + 1))


def test_a_failure_stops_playback(qtbot, window: MainWindow, root: Path, monkeypatch) -> None:
    def fail(*_args: object) -> None:
        raise CaptureError("disk full")

    prepare(qtbot, window, root, "Lan")
    monkeypatch.setattr(auto_saver, "save_image", fail)
    window.player.toggle()
    qtbot.waitUntil(lambda: "disk full" in window.toast.text())
    assert not window.player.is_playing
    wait_saved(qtbot, window)
    assert not window.queue.can_undo


def test_closing_finishes_the_run(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan")
    play_until(qtbot, window, 600)
    window.close()
    qtbot.waitUntil(lambda: not window.isVisible())
    saved = frames(root, "Lan")
    assert len(saved) >= 14
    assert saved == list(range(len(saved)))


def test_drawing_an_own_area(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan", "Minh")
    row = window.panel.row("Lan")
    row.region_button.click()
    assert window.view._edited.name == "Lan"
    drag_region(window, (100, 50), (300, 250))
    region = window._project.characters[0].region
    assert abs(region.x - 100) <= 1 and abs(region.width - 200) <= 2
    assert str(region.width) in row._region_text.text()

    # Nothing is captured by itself until the area is done.
    window.player.toggle()
    qtbot.waitUntil(lambda: window.view.shown_us >= 200_000)
    assert window.auto.run is None
    window.player.pause()
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert window.view._edited is None

    # A key press uses the own area as well; the other character keeps the full picture.
    window.panel.set_capturing(True)
    QTest.keyClick(window, Qt.Key.Key_1)
    QTest.keyClick(window, Qt.Key.Key_2)
    wait_saved(qtbot, window)
    sizes = []
    for name in ("Lan", "Minh"):
        with Image.open(next((root / name).iterdir())) as image:
            sizes.append(image.size)
    assert sizes == [(region.width, region.height), (640, 360)]

    window.panel.set_capturing(False)
    row._forget.click()
    assert window._project.characters[0].region is None


def test_an_own_area_outside_the_video_is_explained(qtbot, window: MainWindow, root: Path) -> None:
    prepare(qtbot, window, root, "Lan", auto="off")
    window._project.characters[0].region = Region(5000, 0, 100, 100)
    window.capture(window._project.characters[0])
    assert "Lan" in window.toast.text()
    assert window.queue.pending == 0
