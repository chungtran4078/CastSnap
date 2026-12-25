"""Background work of automatic capture: one thread decodes, a few others save.

A run covers one stretch of playback. The window only reports how far playback has come;
the frames are read from the file here, so none is lost when the player skips one or when
saving is slower than playing.
"""

from __future__ import annotations

import os
import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QImage

from castsnap import workers
from castsnap.core.capture import Frame, FrameSweep, crop, save_image
from castsnap.core.geometry import Region
from castsnap.core.naming import capture_stem

SAVE_THREADS = min(6, max(2, (os.cpu_count() or 4) // 2))
# Decoded frames are large: wait for the savers instead of piling them up.
MAX_WAITING = 2 * SAVE_THREADS


@dataclass(frozen=True, slots=True)
class Target:
    """Where one character's images go, and which part of the picture they show."""

    folder: Path
    region: Region | None


@dataclass(frozen=True, slots=True)
class AutoRun:
    id: int
    video: Path
    start_us: int
    interval_us: int | None  # None takes every frame
    image_format: str
    targets: tuple[Target, ...]


@dataclass(slots=True)
class _Progress:
    run: AutoRun
    sweep: FrameSweep | None = None
    waiting: deque[Future[workers.CaptureResult | None]] = field(default_factory=deque)
    results: list[workers.CaptureResult] = field(default_factory=list)
    failed: bool = False


class AutoSaver(QObject):
    """Lives in its own thread. Queued signals are its first-in, first-out queue."""

    saved = Signal(object)  # CaptureResult
    # Times travel as ``object``: a Qt int would overflow after 35 minutes.
    reached = Signal(object)  # microseconds
    failed = Signal(int, str)
    finished = Signal(int, int)  # run id, number of images
    undone = Signal(object, int)  # list of CaptureResult, number that could not be moved

    def __init__(self) -> None:
        super().__init__()
        self._sources = workers.SourceCache()
        self._pool = ThreadPoolExecutor(SAVE_THREADS, "save")
        self._runs: dict[int, _Progress] = {}
        # Set from the UI thread, which cannot wait for the queued work.
        self.cancelled = threading.Event()

    @Slot(object)
    def start(self, run: AutoRun) -> None:
        self._runs[run.id] = _Progress(run)

    @Slot(int, object)
    def extend(self, run_id: int, until_us: int | None) -> None:
        progress = self._runs[run_id]
        if not progress.failed and not self.cancelled.is_set():
            try:
                self._advance(progress, until_us)
            except Exception as error:
                self._fail(progress, error)
        if until_us is not None:
            self.reached.emit(until_us)

    @Slot(int, object)
    def finish(self, run_id: int, until_us: int | None) -> None:
        self.extend(run_id, until_us)
        progress = self._runs[run_id]
        try:
            self._collect(progress, 0)
        except Exception as error:
            self._fail(progress, error)
        progress.sweep = None
        if not progress.results:
            del self._runs[run_id]
        self.finished.emit(run_id, len(progress.results))

    @Slot(int)
    def undo(self, run_id: int) -> None:
        # A run that saved nothing is already forgotten.
        progress = self._runs.pop(run_id, None)
        moved: list[workers.CaptureResult] = []
        stuck = 0
        for result in progress.results if progress else ():
            if not os.path.exists(result.path) or workers.move_to_trash(result.path):
                moved.append(result)
            else:
                stuck += 1
        self.undone.emit(moved, stuck)

    @Slot()
    def stop(self) -> None:
        self._pool.shutdown()
        self._sources.close()
        self.thread().quit()

    def _advance(self, progress: _Progress, until_us: int | None) -> None:
        run = progress.run
        if progress.sweep is None:
            source = self._sources.get(run.video)
            progress.sweep = FrameSweep(source, run.start_us, run.interval_us)
        for frame in progress.sweep.until(until_us):
            for target in run.targets:
                progress.waiting.append(self._pool.submit(_save, run, target, frame))
            self._collect(progress, MAX_WAITING)
            if self.cancelled.is_set():
                break
        self._collect(progress, MAX_WAITING)

    def _collect(self, progress: _Progress, allowed: int) -> None:
        """Report finished images; wait while more than ``allowed`` are unfinished."""
        waiting = progress.waiting
        while waiting and (len(waiting) > allowed or waiting[0].done()):
            result = waiting.popleft().result()
            if result is not None:
                # Undo needs the path only; do not hold on to every thumbnail.
                progress.results.append(replace(result, thumbnail=QImage()))
                self.saved.emit(result)

    def _fail(self, progress: _Progress, error: Exception) -> None:
        # Reopen the file next time: the decoder may be in a bad state.
        self._sources.close()
        already_reported, progress.failed = progress.failed, True
        # The other images of the same moment may have been saved all the same.
        while progress.waiting:
            try:
                self._collect(progress, 0)
            except Exception as another:
                workers.log.debug("Another image failed as well", exc_info=another)
        if not already_reported:
            self.failed.emit(progress.run.id, workers.describe_error(error))


def _save(run: AutoRun, target: Target, frame: Frame) -> workers.CaptureResult | None:
    """Save one image; ``None`` when the folder already has an identical one."""
    if target.region is not None:
        frame = crop(frame, target.region)
    stem = capture_stem(run.video, frame.time_us)
    path, created = save_image(frame.pixels, target.folder, stem, run.image_format)
    if not created:
        return None
    job = workers.CaptureJob(
        run.id, run.video, frame.time_us, target.region, run.image_format, target.folder
    )
    # Many small previews: skipping pixels is far quicker than scaling smoothly.
    step = max(1, min(frame.size) // workers.THUMBNAIL_SIZE)
    small = Frame(frame.time_us, np.ascontiguousarray(frame.pixels[::step, ::step]))
    thumbnail = workers.to_image(small, workers.THUMBNAIL_SIZE)
    return workers.CaptureResult(job, path, frame.time_us, thumbnail)
