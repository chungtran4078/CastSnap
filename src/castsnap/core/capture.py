"""Find a frame by timestamp in the source video, crop it and save it.

Times are microseconds from the container's ``start_time``. That is the clock used by
``QVideoFrame.startTime()``, also for files whose timestamps do not begin at zero.
"""

from __future__ import annotations

import contextlib
import io
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from types import TracebackType
from typing import Self

import av
import numpy as np
from av.video.reformatter import Colorspace
from PIL import Image

from castsnap.core.errors import CaptureError, VideoError
from castsnap.core.geometry import Region, Size, clamp_region
from castsnap.core.naming import numbered
from castsnap.i18n import tr

JPEG_QUALITY = 95

# Images are saved by several threads. One at a time may look for a free name, or a file
# that is half written would not be recognised as identical.
_NAMING = threading.Lock()

# Frame times are compared in microseconds; allow for the player rounding differently.
_ROUNDING_US = 1
# Some indexes point past the requested time. Retry from further back, then from the start.
_SEEK_BACK_US = (0, 2_000_000, 15_000_000)
_COLORSPACE_UNSPECIFIED = 2


@dataclass(frozen=True, slots=True)
class Frame:
    """A decoded picture with rotation applied."""

    time_us: int
    pixels: np.ndarray

    @property
    def size(self) -> Size:
        return self.pixels.shape[1], self.pixels.shape[0]


class VideoSource:
    """An open video file. Not thread-safe: use one instance per thread."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            self._container = av.open(str(path))
        except (av.FFmpegError, OSError) as error:
            raise VideoError(
                tr("error.video_open", name=path.name, reason=_reason(error))
            ) from error
        if not self._container.streams.video:
            self._container.close()
            raise VideoError(tr("error.video_no_picture", name=path.name))
        self._stream = self._container.streams.video[0]
        self._stream.codec_context.thread_type = "AUTO"
        # PyAV has its own rational type, without floor division.
        base = self._stream.time_base
        self._time_base = Fraction(base.numerator, base.denominator)
        self._origin_us = self._container.start_time or 0

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._container.close()

    def frame_at(self, time_us: int) -> Frame:
        """Return the last frame with a timestamp at or before ``time_us``.

        A time before the first frame gives the first frame.
        """
        target = max(0, time_us) + _ROUNDING_US
        first: av.VideoFrame | None = None
        with self._reading():
            for start in self._seek_points(target):
                found: av.VideoFrame | None = None
                for frame in self._decode_from(start):
                    if self._time_of(frame) > target:
                        first = frame
                        break
                    found = frame
                if found is not None:
                    return self._convert(found)
            if first is not None:
                return self._convert(first)
        raise VideoError(tr("error.no_frame", name=self.path.name))

    def step(self, time_us: int, count: int) -> int:
        """Return the time ``count`` frames after (or before, if negative) ``time_us``.

        Only packets are read, so this is fast. Stops at the first and last frame.
        """
        current = time_us
        with self._reading():
            for _ in range(abs(count)):
                neighbour = self._next(current) if count > 0 else self._previous(current)
                if neighbour is None:
                    break
                current = neighbour
        return current

    def frames_from(self, time_us: int) -> Iterator[av.VideoFrame]:
        """Decode forward, beginning at or before ``time_us`` where that is possible."""
        for start in self._seek_points(time_us + _ROUNDING_US):
            frames = self._decode_from(start)
            first = next(frames, None)
            if first is None:
                continue
            if start is None or self._time_of(first) <= time_us + _ROUNDING_US:
                yield first
                yield from frames
                return

    def _next(self, time_us: int) -> int | None:
        after = time_us + _ROUNDING_US
        best: int | None = None
        for shown, decoded in self._packets_from(time_us):
            if shown > after and (best is None or shown < best):
                best = shown
            # Packets come in decode order: nothing later can be shown before ``decoded``.
            if best is not None and decoded is not None and decoded >= best:
                break
        return best

    def _previous(self, time_us: int) -> int | None:
        before = time_us - _ROUNDING_US
        for start in self._seek_points(before - 1):
            best: int | None = None
            for shown, decoded in self._packets_from(start):
                if shown < before and (best is None or shown > best):
                    best = shown
                if decoded is not None and decoded >= before:
                    break
            if best is not None:
                return best
        return None

    def _packets_from(self, time_us: int | None) -> Iterator[tuple[int, int | None]]:
        self._seek(time_us)
        for packet in self._container.demux(self._stream):
            # AVI stores no PTS, only the decode time.
            pts = packet.pts if packet.pts is not None else packet.dts
            if pts is not None:
                decoded = None if packet.dts is None else self._to_us(packet.dts)
                yield self._to_us(pts), decoded

    def _decode_from(self, time_us: int | None) -> Iterator[av.VideoFrame]:
        self._seek(time_us)
        for frame in self._container.decode(self._stream):
            if self._pts_of(frame) is not None:
                yield frame

    @staticmethod
    def _seek_points(target: int) -> Iterator[int | None]:
        for back in _SEEK_BACK_US:
            if target - back > 0:
                yield target - back
        yield None

    def _seek(self, time_us: int | None) -> None:
        """Seek to the keyframe at or before ``time_us``, or to the start for ``None``."""
        if time_us is not None:
            offset = Fraction(time_us + self._origin_us, 1_000_000) // self._time_base
            # An index without an earlier keyframe refuses the seek: use the start instead.
            with contextlib.suppress(av.FFmpegError):
                self._container.seek(offset, stream=self._stream, backward=True)
                return
        start = self._stream.start_time or 0
        try:
            self._container.seek(min(0, start), stream=self._stream, backward=True)
        except av.FFmpegError:
            self._container.seek(start, stream=self._stream, backward=True)

    @staticmethod
    def _pts_of(frame: av.VideoFrame) -> int | None:
        # AVI and raw streams may lack a PTS; FFmpeg then estimates one.
        return frame.pts if frame.pts is not None else frame.best_effort_timestamp

    def _time_of(self, frame: av.VideoFrame) -> int:
        pts = self._pts_of(frame)
        assert pts is not None
        return self._to_us(pts)

    def _to_us(self, pts: int) -> int:
        return int(pts * self._time_base * 1_000_000 // 1) - self._origin_us

    def _convert(self, frame: av.VideoFrame) -> Frame:
        colorspace = None
        if frame.colorspace == _COLORSPACE_UNSPECIFIED:
            # Same guess as video players: HD is BT.709, SD is BT.601.
            colorspace = Colorspace.ITU709 if frame.height > 576 else Colorspace.ITU601
        pixels = frame.to_ndarray(format="rgb24", src_colorspace=colorspace)
        # ``rotation`` is counterclockwise, like numpy's rot90.
        turns = round(frame.rotation / 90) % 4
        return Frame(max(0, self._time_of(frame)), np.ascontiguousarray(np.rot90(pixels, turns)))

    @contextlib.contextmanager
    def _reading(self) -> Iterator[None]:
        try:
            yield
        except (av.FFmpegError, OSError) as error:
            raise VideoError(
                tr("error.video_read", name=self.path.name, reason=_reason(error))
            ) from error


class FrameSweep:
    """Walks forward through a video and picks the frames for automatic capture.

    It decodes the file itself, so no frame is lost when the player drops one or when
    saving falls behind. The source must not be used for anything else meanwhile.
    """

    def __init__(self, source: VideoSource, start_us: int, interval_us: int | None) -> None:
        """Take every frame from ``start_us`` on, or one every ``interval_us``.

        Intervals are counted from the start of the video, not from ``start_us``. Playing
        the same part twice therefore picks the same frames.
        """
        self._source = source
        self._start_us = max(0, start_us)
        self._interval_us = interval_us
        self._frames = source.frames_from(self._start_us)
        self._ahead: av.VideoFrame | None = None
        self._current: av.VideoFrame | None = None
        self._tick_us = -(-self._start_us // interval_us) * interval_us if interval_us else 0

    def until(self, end_us: int | None) -> Iterator[Frame]:
        """Yield the next frames up to ``end_us``, or up to the end of the video."""
        pick = self._pick_every if self._interval_us is None else self._pick_at_ticks
        with self._source._reading():
            for frame in pick(float("inf") if end_us is None else end_us + _ROUNDING_US):
                yield self._source._convert(frame)

    def _peek(self) -> av.VideoFrame | None:
        if self._ahead is None:
            self._ahead = next(self._frames, None)
        return self._ahead

    def _pick_every(self, limit: float) -> Iterator[av.VideoFrame]:
        while (frame := self._peek()) is not None:
            time_us = self._source._time_of(frame)
            if time_us > limit:
                return
            self._ahead = None
            if time_us >= self._start_us - _ROUNDING_US:
                yield frame

    def _pick_at_ticks(self, limit: float) -> Iterator[av.VideoFrame]:
        assert self._interval_us is not None
        while self._tick_us <= limit:
            following = self._peek()
            if following is None:
                # Past the last frame there is nothing new to capture.
                last, self._current = self._current, None
                if last is not None and self._source._time_of(last) >= self._tick_us - _ROUNDING_US:
                    yield last
                return
            time_us = self._source._time_of(following)
            if time_us <= self._tick_us + _ROUNDING_US:
                self._current, self._ahead = following, None
                continue
            shown = self._current
            # A frame that stays longer than the interval is needed only once.
            steps = -(-(time_us - _ROUNDING_US - self._tick_us) // self._interval_us)
            self._tick_us += max(1, steps) * self._interval_us
            if shown is not None:
                yield shown


def capture_time(shown_us: int, offset_ms: int) -> int:
    """Apply the reaction delay to the time of the frame on screen."""
    return max(0, shown_us + offset_ms * 1000)


def _reason(error: Exception) -> str:
    return getattr(error, "strerror", None) or str(error)


def crop(frame: Frame, region: Region) -> Frame:
    """Cut ``region`` out of a frame."""
    inside = clamp_region(region, frame.size)
    if inside is None:
        raise CaptureError(tr("error.region_outside"))
    rows = slice(inside.y, inside.y + inside.height)
    columns = slice(inside.x, inside.x + inside.width)
    return Frame(frame.time_us, np.ascontiguousarray(frame.pixels[rows, columns]))


def save_image(pixels: np.ndarray, folder: Path, stem: str, image_format: str) -> tuple[Path, bool]:
    """Save under ``folder`` and return the path and whether a file was created.

    A different image of the same name gets ``_2``, ``_3``... instead of being overwritten.
    An identical one is kept as it is: encoding is deterministic, so equal bytes mean the
    same frame and region.
    """
    buffer = io.BytesIO()
    image = Image.fromarray(pixels)
    if image_format == "jpg":
        image.save(buffer, "JPEG", quality=JPEG_QUALITY, subsampling=0)
    else:
        image.save(buffer, "PNG", compress_level=3)
    data = buffer.getvalue()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with _NAMING:
            return _write(data, folder, stem, image_format)
    except OSError as error:
        raise CaptureError(
            tr("error.image_save", folder=folder.name, reason=_reason(error))
        ) from error


def _write(data: bytes, folder: Path, stem: str, image_format: str) -> tuple[Path, bool]:
    for name in numbered(stem):
        path = folder / f"{name}.{image_format}"
        try:
            # Exclusive mode makes "does it exist?" and "create it" one step.
            stream = open(path, "xb")  # noqa: SIM115
        except FileExistsError:
            if _has_content(path, data):
                return path, False
            continue
        try:
            with stream:
                stream.write(data)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path, True
    raise AssertionError("numbered() never ends")


def _has_content(path: Path, data: bytes) -> bool:
    # The size alone settles most cases without reading the file.
    return path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data
