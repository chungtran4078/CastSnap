"""Automatic capture when the player drops frames, as it does on a slow machine."""

from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from castsnap.ui.auto_capture import AutoCapture, AutoPlan
from castsnap.ui.video_view import VideoView

FRAME_US = 40_000
PLAN = AutoPlan(Path("a.mp4"), None, "png", ())


class FakePlayer(QObject):
    playing_changed = Signal(bool)
    position_changed = Signal(object)
    seeking = Signal(object)
    is_playing = False
    is_at_end = False

    def play(self, playing: bool) -> None:
        self.is_playing = playing
        self.playing_changed.emit(playing)


class FakeQueue:
    """Remember the first and the last frame of every run."""

    def __init__(self) -> None:
        self.runs: list[list[int]] = []

    def start_run(self, _video: Path, start_us: int, *_settings: object) -> int:
        self.runs.append([start_us // FRAME_US] * 2)
        return len(self.runs) - 1

    def extend_run(self, run: int, until_us: int) -> None:
        self.runs[run][1] = until_us // FRAME_US

    finish_run = extend_run


class Stage:
    def __init__(self, qtbot) -> None:
        self.view = VideoView()
        qtbot.addWidget(self.view)
        self.view.show()
        self.player = FakePlayer()
        self.queue = FakeQueue()
        self.view.frame_shown.connect(self.player.position_changed)
        self.auto = AutoCapture(self.player, self.view, self.queue, lambda: PLAN, self.view)

    def deliver(self, *frames: int) -> None:
        """Hand over frames of the player and paint each of them."""
        for frame in frames:
            self.view._show(QImage(64, 36, QImage.Format.Format_RGB888), frame * FRAME_US)
            QApplication.processEvents()
            self.view.repaint()
            assert self.view.shown_us == frame * FRAME_US


@pytest.fixture
def stage(qtbot) -> Stage:
    stage = Stage(qtbot)
    stage.deliver(0)
    stage.player.play(True)
    return stage


@pytest.mark.parametrize("last", [13, 15, 30])
def test_a_pause_includes_the_frame_on_screen(stage: Stage, last: int) -> None:
    stage.deliver(11, 12, last)
    stage.player.play(False)
    assert stage.queue.runs == [[0, last]]
    # Playing on continues there, without a gap.
    stage.player.play(True)
    assert stage.queue.runs[1][0] == last


def test_a_changed_setting_leaves_no_gap(stage: Stage) -> None:
    stage.deliver(11, 12, 30)
    stage.auto.refresh()
    first, second = stage.queue.runs
    assert second[0] <= first[1] + 1
