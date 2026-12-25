"""The real window on real (generated) videos, without a display."""

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QImage, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from castsnap import workers
from castsnap.core.geometry import Region
from castsnap.core.project import Project
from castsnap.ui.brand import Brand
from castsnap.ui.icons import APP_ICON_SIZES, app_icon, app_icon_pixmap, app_mark
from castsnap.ui.language import initial_language
from castsnap.ui.main_window import MainWindow
from video_factory import make_video, read_index, set_rotation_90_cw

TIMES = [index * 40 for index in range(75)]


@pytest.fixture
def trash(tmp_path: Path, monkeypatch) -> Path:
    """Stand in for the system trash, so tests never touch the real one."""
    folder = tmp_path / "trash"
    folder.mkdir()

    def move(path: Path) -> bool:
        path.rename(folder / path.name)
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


def test_key_captures_the_frame_on_screen(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "tap01.mp4", TIMES))
    start(window, "Lan", "Minh")
    show_frame(qtbot, window, 12)
    QTest.keyClick(window, Qt.Key.Key_1)
    show_frame(qtbot, window, 33)
    QTest.keyClick(window, Qt.Key.Key_2)
    wait_saved(qtbot, window)
    assert saved_index(root / "Lan" / "tap01_00-00-00-480.png") == 12
    assert saved_index(root / "Minh" / "tap01_00-00-01-320.png") == 33
    assert window.panel.button("Lan").count == 1


@pytest.mark.parametrize("name", ["late.mkv", "late.mp4"])
def test_player_and_capture_agree_when_time_starts_late(
    qtbot, window: MainWindow, root: Path, name: str
) -> None:
    open_video(qtbot, window, root, make_video(root / name, TIMES, start_ms=1500))
    start(window, "Lan")
    show_frame(qtbot, window, 20)
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    assert saved_index(root / "Lan" / "late_00-00-00-800.png") == 20


def test_rotated_video_is_saved_as_shown(qtbot, window: MainWindow, root: Path) -> None:
    video = make_video(root / "phone.mp4", TIMES)
    set_rotation_90_cw(video)
    open_video(qtbot, window, root, video)
    start(window, "Lan")
    window.grab()
    shown = window.view._image.convertToFormat(window.view._image.Format.Format_RGB888)
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    with Image.open(next((root / "Lan").iterdir())) as image:
        assert image.size == (shown.width(), shown.height()) == (180, 320)
        # The marks of frame 0 are black; compare both ends of the marked edge.
        for x, y in ((172, 8), (172, 120), (8, 8), (172, 300)):
            assert abs(image.getpixel((x, y))[0] - shown.pixelColor(x, y).red()) < 12


def test_rapid_presses_lose_nothing(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan", "Minh")
    window.player.toggle()
    pressed = set()
    for _ in range(40):
        pressed.add(window.view.shown_us // 40_000)
        QTest.keyClick(window, Qt.Key.Key_1)
        QTest.keyClick(window, Qt.Key.Key_2)
        QTest.qWait(5)
    wait_saved(qtbot, window)
    assert len(pressed) > 1
    # Every frame is there, and only once however often it was requested.
    for name in ("Lan", "Minh"):
        frames = [saved_index(path) for path in (root / name).iterdir()]
        assert sorted(frames) == sorted(pressed)


def test_same_frame_is_saved_once(qtbot, window: MainWindow, root: Path, trash: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan", "Minh")
    show_frame(qtbot, window, 5)
    for _ in range(4):
        QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    assert [path.name for path in (root / "Lan").iterdir()] == ["a_00-00-00-200.png"]
    assert window.panel.button("Lan").count == 1
    assert window._lanes["Lan"].times_us == [200_000]
    assert "a_00-00-00-200.png" in window.toast.text()

    # Another character may appear in the same frame.
    QTest.keyClick(window, Qt.Key.Key_2)
    wait_saved(qtbot, window)
    assert window.panel.button("Minh").count == 1

    # Undo skips the presses that saved nothing, and the frame can be taken again.
    window.panel.undo_button.click()
    window.panel.undo_button.click()
    wait_saved(qtbot, window)
    assert not list((root / "Lan").iterdir())
    assert not window.queue.can_undo
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    assert window.panel.button("Lan").count == 1


def test_another_region_of_the_same_frame_is_saved(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan")
    QTest.keyClick(window, Qt.Key.Key_1)
    window._project.capture.mode = "region"
    window._region = Region(0, 0, 100, 80)
    QTest.keyClick(window, Qt.Key.Key_1)
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    names = sorted(path.name for path in (root / "Lan").iterdir())
    assert names == ["a_00-00-00-000.png", "a_00-00-00-000_2.png"]


def test_offset_applies_while_playing(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    window.panel.offset.field.setValue(-120)
    start(window, "Lan")
    window.player.toggle()
    qtbot.waitUntil(lambda: window.view.shown_us >= 400_000)
    shown = window.view.shown_us // 40_000
    window.capture(window._project.characters[0])
    wait_saved(qtbot, window)
    assert [saved_index(path) for path in (root / "Lan").iterdir()] == [shown - 3]


def test_offset_is_ignored_while_paused(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    window.panel.offset.field.setValue(-120)
    start(window, "Lan")
    show_frame(qtbot, window, 10)
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    assert [saved_index(path) for path in (root / "Lan").iterdir()] == [10]


def test_typing_digits_never_captures(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan")
    field = window.panel.offset.field
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "1")
    assert window.queue.pending == 0
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert field.value() == 1
    QTest.keyClick(window, Qt.Key.Key_1)
    assert window.queue.pending == 1


def test_keys_do_nothing_before_start(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    window.panel.add_requested.emit("Lan")
    window.view.setFocus()
    QTest.keyClick(window, Qt.Key.Key_1)
    assert window.queue.pending == 0


def test_stepping_by_frame(qtbot, window: MainWindow, root: Path) -> None:
    times = [0, 33, 67, 100, 500, 517, 533, 900, 1000]
    open_video(qtbot, window, root, make_video(root / "vfr.mkv", times))
    window.view.setFocus()
    for _ in range(5):
        QTest.keyClick(window, Qt.Key.Key_Period)
    qtbot.waitUntil(lambda: window.view.shown_us == 517_000)
    QTest.keyClick(window, Qt.Key.Key_Comma)
    QTest.keyClick(window, Qt.Key.Key_Comma)
    qtbot.waitUntil(lambda: window.view.shown_us == 100_000)
    # The picture, the clock and a capture must all agree on the frame.
    start(window, "Lan")
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    assert saved_index(root / "Lan" / "vfr_00-00-00-100.png") == 3


def test_playback_continues_from_a_stepped_frame(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    show_frame(qtbot, window, 50)
    window.player.step(-2)
    qtbot.waitUntil(lambda: window.view.shown_us == 48 * 40_000)
    window.player.seek(50 * 40 + 1)
    qtbot.waitUntil(lambda: window.view.shown_us in (49 * 40_000, 50 * 40_000))
    window.player.step(-9)
    qtbot.waitUntil(lambda: window.view.is_holding)
    held = window.view.shown_us
    shown = []
    window.player.position_changed.connect(shown.append)
    window.player.toggle()
    qtbot.waitUntil(lambda: len(shown) > 2)
    assert held <= shown[0] <= held + 80_000
    window.player.pause()


def test_drag_selects_a_region_in_video_pixels(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES, size=(640, 360)))
    start(window, "Lan")
    window.panel.mode.button("region").click()
    window.grab()
    view = window.view._view_rect()

    def at(x: int, y: int) -> QPoint:
        return QPoint(round(view.x + x / 640 * view.width), round(view.y + y / 360 * view.height))

    QTest.mousePress(window.view, Qt.MouseButton.LeftButton, pos=at(160, 90))
    QTest.mouseMove(window.view, at(300, 200))
    QTest.mouseMove(window.view, at(480, 270))
    QTest.mouseRelease(window.view, Qt.MouseButton.LeftButton, pos=at(480, 270))
    region = window._project.capture.region
    assert np.allclose(region.as_list(), [160, 90, 320, 180], atol=1)

    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    with Image.open(next((root / "Lan").iterdir())) as image:
        assert image.size == (region.width, region.height)


def test_region_is_limited_to_a_smaller_video(qtbot, window: MainWindow, root: Path) -> None:
    project = Project.open(root)
    project.capture.mode, project.capture.region = "region", Region(100, 100, 1280, 720)
    project.save()
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    assert window._region == Region(100, 100, 220, 80)
    assert "320 × 180" in window.toast.text()
    # The saved region still fits the other videos of the project.
    assert window._project.capture.region == Region(100, 100, 1280, 720)


def test_undo_moves_the_last_image_to_the_trash(
    qtbot, window: MainWindow, root: Path, trash: Path
) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan")
    show_frame(qtbot, window, 5)
    QTest.keyClick(window, Qt.Key.Key_1)
    show_frame(qtbot, window, 6)
    QTest.keyClick(window, Qt.Key.Key_1)
    # Undo at once: the second image may not be on disk yet.
    window.panel.undo_button.click()
    wait_saved(qtbot, window)
    assert [path.name for path in trash.iterdir()] == ["a_00-00-00-240.png"]
    assert [path.name for path in (root / "Lan").iterdir()] == ["a_00-00-00-200.png"]
    assert window.panel.button("Lan").count == 1
    assert window._lanes["Lan"].times_us == [200_000]


def test_failed_capture_is_reported(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan")
    (root / "Lan").write_text("in the way")
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    assert "Lan" in window.toast.text()
    assert not window.queue.can_undo


def test_closing_waits_for_queued_images(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    names = ("Lan", "Minh", "Hoa", "Nam", "Mai")
    start(window, *names)
    for key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4, Qt.Key.Key_5):
        QTest.keyClick(window, key)
    window.close()
    qtbot.waitUntil(lambda: not window.isVisible())
    assert all(len(list((root / name).iterdir())) == 1 for name in names)


def test_reopening_restores_everything(
    qtbot, window: MainWindow, root: Path, tmp_path: Path
) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan")
    window.panel.format.button("jpg").click()
    show_frame(qtbot, window, 40)
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    window.close()

    again = MainWindow(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(again)
    assert again._recent_folders() == [root.resolve()]
    again.open_project(root)
    qtbot.waitUntil(lambda: again.view.shown_us == 40 * 40_000)
    assert again._project.capture.format == "jpg"
    assert again.panel.button("Lan").count == 1
    assert again._lanes["Lan"].times_us == [1_600_000]
    again.close()


def test_missing_video_asks_for_another(qtbot, window: MainWindow, root: Path) -> None:
    project = Project.open(root)
    project.video.last_file = "gone.mp4"
    project.save()
    window.open_project(root)
    assert window.empty_title.text() == "Không tìm thấy video"
    assert not window.panel.start_button.isEnabled()


def test_unreadable_video_is_explained(qtbot, window: MainWindow, root: Path) -> None:
    broken = root / "broken.mp4"
    broken.write_bytes(b"nope")
    window.open_project(root)
    window.open_video(broken)
    qtbot.waitUntil(lambda: window.empty_title.text() == "Không mở được video")
    assert "broken.mp4" in window.empty_text.text()


def test_broken_project_file_is_reported(qtbot, window: MainWindow, root: Path) -> None:
    (root / "castsnap.toml").write_text("version = \n")
    window.open_project(root)
    assert "cú pháp" in window.toast.text()
    assert window.pages.currentIndex() == 0


def test_playing_again_after_the_end(qtbot, window: MainWindow, root: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    show_frame(qtbot, window, 72)
    window.player.toggle()
    qtbot.waitUntil(lambda: not window.player.is_playing)
    assert window.view.shown_us == 74 * 40_000
    show_frame(qtbot, window, 3)
    show_frame(qtbot, window, 74)
    window.player.toggle()
    qtbot.waitUntil(lambda: not window.player.is_playing)
    window.player.toggle()
    qtbot.waitUntil(lambda: window.view.shown_us < 1_000_000)


def test_app_icon_is_drawn_at_every_size(qapp) -> None:
    # A missing or broken SVG would give an empty picture without raising.
    assert len(app_icon().availableSizes()) == len(APP_ICON_SIZES)
    for size in APP_ICON_SIZES:
        assert app_icon_pixmap(size).toImage().pixelColor(size // 2, size // 2).alpha() == 255
    mark = app_mark(100, 2.0)
    assert mark.height() == 200
    assert mark.toImage().pixelColor(mark.width() // 2, 10).name() == "#ff8068"


def test_name_slides_out_from_behind_the_logo(qtbot) -> None:
    brand = Brand()
    qtbot.addWidget(brand)
    brand.resize(brand.sizeHint())

    def lit_columns() -> int:
        image = QImage(brand.size(), QImage.Format.Format_Grayscale8)
        image.fill(0)
        # Leave out the window background, which is as light as the name.
        brand.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        pixels = np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), -1)
        name = pixels[:, round(brand._mark_width) + 1 : image.width()]
        return int((name.max(axis=0) > 60).sum())

    brand.show()
    assert brand.progress == 0
    assert lit_columns() == 0
    qtbot.waitUntil(lambda: brand.progress > 0.3)
    partly = lit_columns()
    qtbot.waitUntil(lambda: brand.progress == 1)
    assert 0 < partly < lit_columns()


def test_language_changes_at_once(qtbot, window: MainWindow, root: Path, tmp_path: Path) -> None:
    open_video(qtbot, window, root, make_video(root / "a.mp4", TIMES))
    start(window, "Lan")
    QTest.keyClick(window, Qt.Key.Key_1)
    wait_saved(qtbot, window)
    window.languages.action("ja").trigger()
    assert window.panel.start_button.text() == "開始"
    assert window.play_button.toolTip() == "再生 (Space)"
    assert window.panel.button("Lan")._details() == "1 枚"
    assert window.panel.is_capturing
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    assert initial_language(settings) == "ja"


def test_language_of_the_first_start(tmp_path: Path, monkeypatch) -> None:
    settings = QSettings(str(tmp_path / "new.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr("castsnap.ui.language.match_language", lambda _: "ru")
    assert initial_language(settings) == "ru"
    # Someone who used the Vietnamese-only version keeps that language.
    settings.setValue("recent", ["/somewhere"])
    assert initial_language(settings) == "vi"
