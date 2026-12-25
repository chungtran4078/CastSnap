"""Background work: saving captures and reading video timestamps."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from PySide6.QtCore import QFile, QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QImage

from castsnap.core.capture import Frame, VideoSource, crop, save_image
from castsnap.core.errors import CastSnapError
from castsnap.core.geometry import Region, Size
from castsnap.core.naming import capture_stem
from castsnap.i18n import tr

log = logging.getLogger(__name__)

THUMBNAIL_SIZE = 192


@dataclass(frozen=True, slots=True)
class CaptureJob:
    """Everything needed to save one image, frozen at the moment of the key press."""

    id: int
    video: Path
    time_us: int
    region: Region | None
    image_format: str
    folder: Path


@dataclass(frozen=True, slots=True)
class CaptureResult:
    job: CaptureJob
    path: Path
    time_us: int
    thumbnail: QImage


@dataclass(frozen=True, slots=True)
class VideoInfo:
    path: Path
    size: Size


@dataclass(frozen=True, slots=True)
class StillFrame:
    """An exactly decoded frame, ready to be shown."""

    path: Path
    time_us: int
    image: QImage


def describe_error(error: Exception) -> str:
    """Return a message for the user; log anything that was not anticipated."""
    if isinstance(error, CastSnapError):
        return str(error)
    log.error("Unexpected error in a background task", exc_info=error)
    return tr("error.unexpected", reason=str(error) or type(error).__name__)


def move_to_trash(path: Path) -> bool:
    result = QFile.moveToTrash(str(path))
    return bool(result[0] if isinstance(result, tuple) else result)


class SourceCache:
    """Keeps the current video open between tasks of one thread."""

    def __init__(self) -> None:
        self._source: VideoSource | None = None

    def get(self, path: Path) -> VideoSource:
        if self._source is None or self._source.path != path:
            self.close()
            self._source = VideoSource(path)
        return self._source

    def close(self) -> None:
        if self._source is not None:
            self._source.close()
            self._source = None


class Saver(QObject):
    """Runs in the capture thread. Queued signals are its first-in, first-out queue."""

    saved = Signal(object)
    skipped = Signal(object, object)
    failed = Signal(object, str)
    undone = Signal(object)
    undo_failed = Signal(int, str, bool)  # job id, message, can retry

    def __init__(self) -> None:
        super().__init__()
        self._sources = SourceCache()
        self._results: dict[int, CaptureResult] = {}

    @Slot(object)
    def capture(self, job: CaptureJob) -> None:
        try:
            frame = self._sources.get(job.video).frame_at(job.time_us)
            if job.region is not None:
                frame = crop(frame, job.region)
            stem = capture_stem(job.video, frame.time_us)
            path, created = save_image(frame.pixels, job.folder, stem, job.image_format)
            if not created:
                self.skipped.emit(job, path)
                return
            result = CaptureResult(job, path, frame.time_us, to_image(frame, THUMBNAIL_SIZE))
        except Exception as error:
            # Reopen the file next time: the decoder may be in a bad state.
            self._sources.close()
            self.failed.emit(job, describe_error(error))
        else:
            # Undo needs the path only; do not hold on to every thumbnail.
            self._results[job.id] = replace(result, thumbnail=QImage())
            self.saved.emit(result)

    @Slot(int)
    def undo(self, job_id: int) -> None:
        result = self._results.get(job_id)
        if result is None:
            # Nothing was saved for this job and that was already reported.
            self.undo_failed.emit(job_id, "", False)
            return
        name = result.path.name
        # Unlike Path.exists(), this never raises, for example when a drive is gone.
        if not os.path.exists(result.path):
            del self._results[job_id]
            self.undo_failed.emit(job_id, tr("capture.undo_gone", name=name), False)
        elif move_to_trash(result.path):
            del self._results[job_id]
            self.undone.emit(result)
        else:
            self.undo_failed.emit(job_id, tr("capture.undo_failed", name=name), True)

    @Slot()
    def release(self) -> None:
        self._sources.close()

    @Slot()
    def stop(self) -> None:
        # Runs after all queued tasks; calling quit() from the UI thread would drop them.
        self._sources.close()
        self.thread().quit()


def to_image(frame: Frame, bound: int | None = None) -> QImage:
    width, height = frame.size
    image = QImage(frame.pixels.data, width, height, width * 3, QImage.Format.Format_RGB888)
    if bound is not None:
        image = image.scaled(
            bound,
            bound,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    # Detach from the numpy buffer, which is freed with the frame.
    return image.copy()


class _Reader(QObject):
    """Runs in the reading thread, so navigation never waits for captures."""

    probed = Signal(object)
    probe_failed = Signal(object, str)
    stepped = Signal(object)
    step_failed = Signal(object, str)

    def __init__(self) -> None:
        super().__init__()
        self._sources = SourceCache()

    @Slot(object)
    def probe(self, path: Path) -> None:
        self._run(
            lambda: self.probed.emit(VideoInfo(path, self._sources.get(path).frame_at(0).size)),
            lambda message: self.probe_failed.emit(path, message),
        )

    @Slot(object, object, int)
    def step(self, path: Path, time_us: int, count: int) -> None:
        def task() -> None:
            source = self._sources.get(path)
            frame = source.frame_at(source.step(time_us, count))
            self.stepped.emit(StillFrame(path, frame.time_us, to_image(frame)))

        self._run(task, lambda message: self.step_failed.emit(path, message))

    def _run(self, task: Callable[[], None], fail: Callable[[str], None]) -> None:
        try:
            task()
        except Exception as error:
            self._sources.close()
            fail(describe_error(error))

    @Slot()
    def release(self) -> None:
        self._sources.close()

    @Slot()
    def stop(self) -> None:
        # Runs after all queued tasks; calling quit() from the UI thread would drop them.
        self._sources.close()
        self.thread().quit()


class VideoReader(QObject):
    """UI-side handle of the thread that reads sizes and frame times."""

    # Times travel as ``object``: a Qt int would overflow after 35 minutes.
    probed = Signal(object)  # VideoInfo
    probe_failed = Signal(object, str)  # Path, message
    stepped = Signal(object)  # StillFrame
    step_failed = Signal(object, str)  # Path, message

    _probe = Signal(object)
    _step = Signal(object, object, int)
    _release = Signal()
    _stop = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._reader = _Reader()
        self._thread = start_thread(self, self._reader, "reader")
        self._probe.connect(self._reader.probe)
        self._step.connect(self._reader.step)
        self._release.connect(self._reader.release)
        self._stop.connect(self._reader.stop)
        self._reader.probed.connect(self.probed)
        self._reader.probe_failed.connect(self.probe_failed)
        self._reader.stepped.connect(self.stepped)
        self._reader.step_failed.connect(self.step_failed)

    def probe(self, path: Path) -> None:
        self._probe.emit(path)

    def step(self, path: Path, time_us: int, count: int) -> None:
        self._step.emit(path, time_us, count)

    def release_video(self) -> None:
        self._release.emit()

    def shut_down(self) -> None:
        if self._thread.isRunning():
            self._stop.emit()
            self._thread.wait()


def start_thread(parent: QObject, worker: QObject, name: str) -> QThread:
    thread = QThread(parent)
    thread.setObjectName(name)
    worker.moveToThread(thread)
    thread.start()
    return thread
