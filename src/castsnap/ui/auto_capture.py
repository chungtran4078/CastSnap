"""Follows playback and tells the capture queue which part of the video to capture."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from castsnap.auto_saver import Target
from castsnap.capture_queue import CaptureQueue
from castsnap.ui.player import Player
from castsnap.ui.video_view import VideoView

# While the user drags along the timeline, wait for a place to stay.
SETTLE_MS = 300
# Right after a seek the player may still deliver a frame from the old place.
NEAR_US = 500_000
MAX_STRAY_FRAMES = 8
# A pause may let one more frame through; on resuming, nothing may be missing.
RESUME_GAP_US = 200_000


@dataclass(frozen=True, slots=True)
class AutoPlan:
    video: Path
    interval_us: int | None
    image_format: str
    targets: tuple[Target, ...]


class AutoCapture(QObject):
    active_changed = Signal(bool)

    def __init__(
        self,
        player: Player,
        view: VideoView,
        queue: CaptureQueue,
        make_plan: Callable[[], AutoPlan | None],
        parent: QObject,
    ) -> None:
        super().__init__(parent)
        self._player = player
        self._view = view
        self._queue = queue
        self._make_plan = make_plan
        self._run: int | None = None
        self._until_us = 0
        self._paused_us: int | None = None
        # After a seek: its target, and the frames seen near it so far.
        self._target_us: int | None = None
        self._strays = 0
        self._landed: tuple[int, int] | None = None
        self._settle = QTimer(self, singleShot=True, interval=SETTLE_MS)
        self._settle.timeout.connect(self._on_settled)
        player.playing_changed.connect(self._on_playing_changed)
        player.position_changed.connect(self._on_frame)
        player.seeking.connect(self._on_seek)

    @property
    def run(self) -> int | None:
        """The id of the current run, or ``None`` while nothing is being captured."""
        return self._run

    def refresh(self) -> None:
        """Apply changed settings, also in the middle of playback."""
        if self._player.is_playing and self._target_us is None:
            self._finish(self._until_us)
            self._begin(self._view.shown_us)

    @Slot(bool)
    def _on_playing_changed(self, playing: bool) -> None:
        if playing:
            if self._target_us is not None:
                self._settle.start()
                return
            shown, paused = self._view.shown_us, self._paused_us
            if shown is not None and paused is not None and 0 < shown - paused <= RESUME_GAP_US:
                shown = paused
            self._begin(shown)
            return
        if self._settle.isActive():
            self._settle.stop()
            self._begin_where_landed()
        self._paused_us = self._until_us if self._run is not None else None
        self._finish(None if self._player.is_at_end else self._until_us)

    @Slot(object)
    def _on_seek(self, target_us: int) -> None:
        self._finish(self._until_us)
        self._target_us = target_us
        self._strays = 0
        self._landed = None
        self._paused_us = None
        if self._player.is_playing:
            self._settle.start()

    @Slot(object)
    def _on_frame(self, time_us: int) -> None:
        shown = self._view.shown_us
        if shown is None:
            return
        if self._target_us is not None:
            self._land(shown)
        elif self._run is not None and self._player.is_playing:
            # ``shown`` is still the frame before this one, which is painted a moment later.
            # Relying on it would leave a gap when the player drops frames before a pause.
            if time_us < self._until_us:
                # Playback started over from the beginning.
                self._finish(self._until_us)
                self._begin(time_us)
            else:
                self._until_us = time_us
                self._queue.extend_run(self._run, time_us)

    def _land(self, shown: int) -> None:
        assert self._target_us is not None
        self._strays += 1
        if abs(shown - self._target_us) > NEAR_US and self._strays <= MAX_STRAY_FRAMES:
            return
        first, last = self._landed or (shown, shown)
        self._landed = min(first, shown), max(last, shown)
        if not self._settle.isActive():
            # Nothing is playing: the next start can trust the frame on screen.
            self._target_us = self._landed = None

    @Slot()
    def _on_settled(self) -> None:
        if self._player.is_playing:
            self._begin_where_landed()

    def _begin_where_landed(self) -> None:
        shown = self._view.shown_us
        first, last = self._landed or (shown, shown)
        self._target_us = self._landed = None
        self._begin(first)
        if self._run is not None and last is not None:
            self._until_us = last
            self._queue.extend_run(self._run, last)

    def _begin(self, start_us: int | None) -> None:
        plan = self._make_plan() if start_us is not None else None
        if plan is None or start_us is None:
            return
        self._until_us = start_us
        self._run = self._queue.start_run(
            plan.video, start_us, plan.interval_us, plan.image_format, plan.targets
        )
        self._queue.extend_run(self._run, start_us)
        self.active_changed.emit(True)

    def _finish(self, until_us: int | None) -> None:
        if self._run is not None:
            run, self._run = self._run, None
            self._queue.finish_run(run, until_us)
            self.active_changed.emit(False)
