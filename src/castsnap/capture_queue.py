"""The queue between the window and the threads that save images."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from castsnap.auto_saver import AutoRun, AutoSaver, Target
from castsnap.core.geometry import Region
from castsnap.workers import CaptureJob, CaptureResult, Saver, start_thread


class CaptureQueue(QObject):
    """UI-side handle of the capture threads: single captures and automatic runs."""

    saved = Signal(object)  # CaptureResult
    skipped = Signal(object, object)  # CaptureJob, Path of the identical image
    failed = Signal(object, str)  # CaptureJob, message
    undone = Signal(object)  # CaptureResult
    undo_failed = Signal(str)
    run_failed = Signal(int, str)  # run id, message
    run_undone = Signal(object, int)  # list of CaptureResult, number that stayed
    run_reached = Signal()
    pending_changed = Signal(int)

    _capture = Signal(object)
    _undo = Signal(int)
    _release = Signal()
    _stop = Signal()

    _start_run = Signal(object)
    _extend_run = Signal(int, object)
    _finish_run = Signal(int, object)
    _undo_run = Signal(int)
    _stop_runs = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._next_id = 0
        self._history: list[int] = []
        self._pending = 0
        self._saver = Saver()
        self._thread = start_thread(self, self._saver, "capture")
        self._capture.connect(self._saver.capture)
        self._undo.connect(self._saver.undo)
        self._release.connect(self._saver.release)
        self._stop.connect(self._saver.stop)
        self._saver.saved.connect(self._on_saved)
        self._saver.skipped.connect(self._on_skipped)
        self._saver.failed.connect(self._on_failed)
        self._saver.undone.connect(self._on_undone)
        self._saver.undo_failed.connect(self._on_undo_failed)

        self._runs: set[int] = set()
        self._unfinished_runs = 0
        self._requested_us = self._reached_us = 0
        # A thread of its own, so that a long run never delays a key press.
        self._auto = AutoSaver()
        self._auto_thread = start_thread(self, self._auto, "auto capture")
        self._start_run.connect(self._auto.start)
        self._extend_run.connect(self._auto.extend)
        self._finish_run.connect(self._auto.finish)
        self._undo_run.connect(self._auto.undo)
        self._stop_runs.connect(self._auto.stop)
        self._auto.saved.connect(self.saved)
        self._auto.reached.connect(self._on_run_reached)
        self._auto.failed.connect(self.run_failed)
        self._auto.finished.connect(self._on_run_finished)
        self._auto.undone.connect(self._on_run_undone)

    @property
    def pending(self) -> int:
        return self._pending

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    def submit(
        self, video: Path, time_us: int, region: Region | None, image_format: str, folder: Path
    ) -> None:
        self._next_id += 1
        job = CaptureJob(self._next_id, video, time_us, region, image_format, folder)
        self._history.append(job.id)
        self._set_pending(self._pending + 1)
        self._capture.emit(job)

    def undo(self) -> None:
        """Trash the most recent image or run, even when it is still waiting to be saved."""
        if self._history:
            job_id = self._history.pop()
            self._set_pending(self._pending + 1)
            if job_id in self._runs:
                self._runs.discard(job_id)
                self._undo_run.emit(job_id)
            else:
                self._undo.emit(job_id)

    @property
    def next_undo(self) -> int | None:
        """The id of what :meth:`undo` would remove."""
        return self._history[-1] if self._history else None

    # --- automatic runs -----------------------------------------------------

    @property
    def unfinished_runs(self) -> int:
        return self._unfinished_runs

    @property
    def behind_us(self) -> int:
        """How much video has been played but not saved yet."""
        return max(0, self._requested_us - self._reached_us) if self._unfinished_runs else 0

    def start_run(
        self,
        video: Path,
        start_us: int,
        interval_us: int | None,
        image_format: str,
        targets: tuple[Target, ...],
    ) -> int:
        """Begin capturing by itself from ``start_us``; counts as one step for undo."""
        self._next_id += 1
        run = AutoRun(self._next_id, video, start_us, interval_us, image_format, targets)
        self._history.append(run.id)
        self._runs.add(run.id)
        self._unfinished_runs += 1
        self._requested_us = start_us
        if self._unfinished_runs == 1:
            self._reached_us = start_us
        self._start_run.emit(run)
        self._set_pending(self._pending + 1)
        return run.id

    def extend_run(self, run_id: int, until_us: int) -> None:
        self._requested_us = until_us
        self._extend_run.emit(run_id, until_us)

    def finish_run(self, run_id: int, until_us: int | None) -> None:
        """End a run at ``until_us``, or at the end of the video."""
        self._finish_run.emit(run_id, until_us)

    def cancel_runs(self) -> None:
        """Drop everything that automatic capture has not saved yet."""
        self._auto.cancelled.set()

    @Slot(object)
    def _on_run_reached(self, time_us: int) -> None:
        self._reached_us = time_us
        self.run_reached.emit()

    @Slot(int, int)
    def _on_run_finished(self, run_id: int, count: int) -> None:
        if not count:
            # Nothing was saved, so undo must reach the step before.
            self._runs.discard(run_id)
            if run_id in self._history:
                self._history.remove(run_id)
        self._unfinished_runs -= 1
        self._set_pending(self._pending - 1)

    @Slot(object, int)
    def _on_run_undone(self, results: list[CaptureResult], stuck: int) -> None:
        self.run_undone.emit(results, stuck)
        self._set_pending(self._pending - 1)

    def forget_history(self) -> None:
        """Stop offering undo for images of a project that is no longer open."""
        self._history.clear()

    def release_video(self) -> None:
        """Close the cached file once the queued work is done."""
        self._release.emit()

    def shut_down(self) -> None:
        """Finish all queued work, then stop the threads."""
        if self._thread.isRunning():
            self._stop.emit()
            self._stop_runs.emit()
            self._thread.wait()
            self._auto_thread.wait()

    def _set_pending(self, value: int) -> None:
        self._pending = value
        self.pending_changed.emit(value)

    @Slot(object)
    def _on_saved(self, result: CaptureResult) -> None:
        self.saved.emit(result)
        self._set_pending(self._pending - 1)

    @Slot(object, object)
    def _on_skipped(self, job: CaptureJob, path: Path) -> None:
        self._forget(job)
        self.skipped.emit(job, path)
        self._set_pending(self._pending - 1)

    @Slot(object, str)
    def _on_failed(self, job: CaptureJob, message: str) -> None:
        self._forget(job)
        self.failed.emit(job, message)
        self._set_pending(self._pending - 1)

    def _forget(self, job: CaptureJob) -> None:
        """Drop a job that created no file, so undo reaches the last real image."""
        if job.id in self._history:
            self._history.remove(job.id)

    @Slot(object)
    def _on_undone(self, result: CaptureResult) -> None:
        self.undone.emit(result)
        self._set_pending(self._pending - 1)

    @Slot(int, str, bool)
    def _on_undo_failed(self, job_id: int, message: str, can_retry: bool) -> None:
        if can_retry:
            self._history.append(job_id)
        if message:
            self.undo_failed.emit(message)
        self._set_pending(self._pending - 1)
