"""Playback control on top of QMediaPlayer, including exact frame stepping.

QMediaPlayer seeks by estimated frame durations, so it can miss a frame when the frame
rate varies. Single steps are therefore decoded with the same code as captures and held
on the view until playback or a seek takes over again.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from castsnap.i18n import tr
from castsnap.ui.video_view import VideoView
from castsnap.workers import StillFrame, VideoReader

# The last frame is shown for a while before the video is over.
_END_US = 2_000_000


class Player(QObject):
    playing_changed = Signal(bool)
    duration_changed = Signal(int)  # milliseconds
    position_changed = Signal(object)  # microseconds
    seeking = Signal(object)  # target in microseconds
    failed = Signal(str)

    def __init__(self, view: VideoView, reader: VideoReader, parent: QObject) -> None:
        super().__init__(parent)
        self._view = view
        self._reader = reader
        self._path: Path | None = None
        self._start_us: int | None = None
        # Stepping: while a lookup runs, further key presses are added up.
        self._step_base: int | None = None
        self._step_running = False
        self._step_outdated = False
        self._steps_waiting = 0

        self._audio = QAudioOutput(self)
        self._media = QMediaPlayer(self)
        self._media.setAudioOutput(self._audio)
        self._media.setVideoSink(view.sink)
        self._media.mediaStatusChanged.connect(self._on_status)
        self._media.playbackStateChanged.connect(
            lambda state: self.playing_changed.emit(
                state == QMediaPlayer.PlaybackState.PlayingState
            )
        )
        self._media.durationChanged.connect(lambda value: self.duration_changed.emit(int(value)))
        self._media.errorOccurred.connect(self._on_error)
        view.frame_shown.connect(self.position_changed)
        reader.stepped.connect(self._on_stepped)
        reader.step_failed.connect(self._on_step_failed)

    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def is_playing(self) -> bool:
        return self._media.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @property
    def is_at_end(self) -> bool:
        """Whether playback stopped because the video is over, not because it failed."""
        shown = self._view.shown_us
        if self._path is None or shown is None:
            return False
        stopped = self._media.playbackState() == QMediaPlayer.PlaybackState.StoppedState
        return stopped and shown >= self._media.duration() * 1000 - _END_US

    @property
    def is_muted(self) -> bool:
        return self._audio.isMuted()

    @property
    def rate(self) -> float:
        return self._media.playbackRate()

    def open(self, path: Path, start_ms: int) -> None:
        self.close()
        self._path = path
        self._start_us = start_ms * 1000
        self._media.setSource(QUrl.fromLocalFile(str(path)))

    def close(self) -> None:
        self._path = None
        self._reset_steps()
        self._media.stop()
        self._media.setSource(QUrl())
        self._view.clear()

    def toggle(self) -> None:
        if self._path is None:
            return
        self._reset_steps()
        if self.is_playing:
            self._media.pause()
            return
        if self._view.is_holding and self._view.shown_us is not None:
            self._go_to_frame(self._view.shown_us)
        self._media.play()

    def pause(self) -> None:
        if self.is_playing:
            self._media.pause()

    def seek(self, position_ms: int) -> None:
        if self._path is None:
            return
        self._reset_steps()
        self.seeking.emit(min(self._media.duration(), max(0, position_ms)) * 1000)
        self._go_to(position_ms)

    def skip(self, delta_ms: int) -> None:
        shown = self._view.shown_us
        if shown is not None:
            self.seek(shown // 1000 + delta_ms)

    def step(self, count: int) -> None:
        """Pause and move ``count`` frames, using the file's real timestamps."""
        base = self._step_base if self._step_base is not None else self._view.shown_us
        if self._path is None or base is None:
            return
        self.pause()
        self._step_base = base
        self._steps_waiting += count
        self._start_next_step()

    def set_rate(self, rate: float) -> None:
        self._media.setPlaybackRate(rate)

    def set_muted(self, muted: bool) -> None:
        self._audio.setMuted(muted)

    def _go_to(self, position_ms: int) -> None:
        position_ms = min(self._media.duration(), max(0, position_ms))
        if self._view.is_holding:
            self._view.release()
            if position_ms == self._media.position():
                # Seeking to the current position would not deliver a new picture.
                position_ms += 1 if position_ms == 0 else -1
        self._media.setPosition(position_ms)
        if self._media.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
            # A stopped player ignores the picture; a paused one shows it.
            self._media.pause()

    def _go_to_frame(self, time_us: int) -> None:
        # At the exact start of a frame Qt still shows the one before it.
        self._go_to(time_us // 1000 + 1)

    def _start_next_step(self) -> None:
        if self._step_running or not self._steps_waiting or self._path is None:
            return
        assert self._step_base is not None
        self._step_running = True
        self._reader.step(self._path, self._step_base, self._steps_waiting)
        self._steps_waiting = 0

    def _reset_steps(self) -> None:
        self._step_base = None
        self._steps_waiting = 0
        # The answer to a lookup that is still running no longer applies.
        self._step_outdated = self._step_running

    @Slot(object)
    def _on_stepped(self, still: StillFrame) -> None:
        self._step_running = False
        if self._step_outdated:
            self._step_outdated = False
        elif still.path == self._path:
            self._step_base = still.time_us
            self._view.hold(still.image, still.time_us)
        self._start_next_step()

    @Slot(object, str)
    def _on_step_failed(self, path: Path, message: str) -> None:
        self._step_running = False
        outdated, self._step_outdated = self._step_outdated, False
        if outdated:
            self._start_next_step()
        elif path == self._path:
            self._reset_steps()
            self.failed.emit(message)

    @Slot(QMediaPlayer.MediaStatus)
    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        ready = (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia)
        if status in ready and self._start_us is not None:
            start_us, self._start_us = self._start_us, None
            if start_us:
                self._go_to_frame(start_us)
            self._media.pause()

    @Slot(QMediaPlayer.Error, str)
    def _on_error(self, _error: QMediaPlayer.Error, detail: str) -> None:
        name = self._path.name if self._path else "video"
        self.failed.emit(tr("error.play", name=name, reason=detail))
