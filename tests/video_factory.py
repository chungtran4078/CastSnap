"""Build tiny test videos in which every frame carries its own readable index."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path

import av
import numpy as np

BITS = 8
CELL = 16
TIME_BASE = Fraction(1, 90_000)

# 16.16 / 2.30 fixed point matrix that MP4 players read as "rotate 90 degrees clockwise".
_ROTATE_90_CW = [0, 0x00010000, 0, -0x00010000, 0, 0, 0, 0, 0x40000000]


def marked_frame(index: int, width: int, height: int) -> np.ndarray:
    """Return a grey image whose top-left cells spell ``index`` in binary."""
    image = np.full((height, width, 3), 128, dtype=np.uint8)
    for bit in range(BITS):
        value = 255 if index >> bit & 1 else 0
        image[:CELL, bit * CELL : (bit + 1) * CELL] = value
    return image


def read_index(image: np.ndarray) -> int:
    """Read back the index drawn by :func:`marked_frame`."""
    half = CELL // 2
    return sum(1 << bit for bit in range(BITS) if int(image[half, bit * CELL + half].mean()) > 128)


def make_video(
    path: Path,
    times_ms: Sequence[int],
    *,
    size: tuple[int, int] = (320, 180),
    start_ms: int = 0,
    gop: int = 10,
    codec: str = "mpeg4",
    b_frames: int = 0,
) -> Path:
    """Write one marked frame at each time in ``times_ms``."""
    width, height = size
    with av.open(str(path), "w") as container:
        stream = container.add_stream(codec, rate=25)
        context = stream.codec_context
        context.width, context.height = width, height
        context.pix_fmt = "yuv420p"
        context.bit_rate = 4_000_000
        context.gop_size = gop
        context.max_b_frames = b_frames
        if codec != "mpeg4":
            stream.time_base = context.time_base = TIME_BASE
        else:
            # MPEG-4 part 2 cannot store a time base finer than 1/65535.
            stream.time_base = context.time_base = Fraction(1, 1000)
        base = context.time_base
        for index, time_ms in enumerate(times_ms):
            frame = av.VideoFrame.from_ndarray(marked_frame(index, width, height), format="rgb24")
            frame.pts = round(Fraction(time_ms + start_ms, 1000) / base)
            frame.time_base = base
            container.mux(stream.encode(frame))
        container.mux(stream.encode(None))
    return path


def set_rotation_90_cw(path: Path) -> None:
    """Patch the MP4 track header so that players rotate the picture clockwise."""
    data = bytearray(path.read_bytes())
    start = data.index(b"tkhd") + 4
    # version/flags, times, track id, duration, reserved, layer, group, volume, reserved
    offset = start + (4 + 32 + 16 if data[start] == 1 else 4 + 20 + 16)
    for position, value in enumerate(_ROTATE_90_CW):
        at = offset + position * 4
        data[at : at + 4] = value.to_bytes(4, "big", signed=True)
    path.write_bytes(bytes(data))
