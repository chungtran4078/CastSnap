"""Folder and file names that are safe on Windows, macOS and Linux."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Iterator
from pathlib import Path

IMAGE_SUFFIXES = frozenset({".png", ".jpg"})

# File systems allow 255 bytes per name; leave room for the timestamp and suffixes.
MAX_NAME_BYTES = 180

_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED = re.compile(
    r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])\s*(?:\..*)?", re.I
)
_CAPTURE_TAIL = re.compile(r"_(\d{2,})-([0-5]\d)-([0-5]\d)-(\d{3})(?:_\d+)?", re.ASCII)


def sanitize_name(name: str, fallback: str = "_") -> str:
    """Turn ``name`` into a single safe path component, keeping Vietnamese accents."""
    cleaned = _FORBIDDEN.sub("_", unicodedata.normalize("NFC", name)).strip()
    cleaned = _truncate(cleaned, MAX_NAME_BYTES).rstrip(". ")
    if not cleaned:
        return fallback
    if _RESERVED.fullmatch(cleaned):
        return f"_{cleaned}"
    return cleaned


def _truncate(text: str, max_bytes: int) -> str:
    return text.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")


def name_key(name: str) -> str:
    """Return a key that is equal for names a file system may treat as the same."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def unique_folder(name: str, taken: Iterable[str]) -> str:
    """Sanitize ``name`` and add ``_2``, ``_3``... until it differs from ``taken``."""
    base = sanitize_name(name)
    used = {name_key(item) for item in taken}
    return next(item for item in numbered(base) if name_key(item) not in used)


def numbered(base: str) -> Iterator[str]:
    """Yield ``base``, ``base_2``, ``base_3``..."""
    yield base
    number = 2
    while True:
        yield f"{base}_{number}"
        number += 1


def format_timestamp(time_us: int, separator: str = "-", last_separator: str = "-") -> str:
    """Format microseconds as ``HH-MM-SS-mmm``."""
    seconds, millis = divmod(max(0, time_us) // 1000, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return separator.join((f"{hours:02}", f"{minutes:02}", f"{seconds:02}")) + (
        f"{last_separator}{millis:03}"
    )


def capture_stem(video: Path, time_us: int) -> str:
    """Return the image name, without suffix, for a frame of ``video``."""
    return f"{sanitize_name(video.stem, 'video')}_{format_timestamp(time_us)}"


def parse_capture_time(image_name: str, video: Path) -> int | None:
    """Return the time in microseconds if ``image_name`` is a capture of ``video``."""
    stem, dot, suffix = unicodedata.normalize("NFC", image_name).rpartition(".")
    prefix = sanitize_name(video.stem, "video")
    if f"{dot}{suffix}".lower() not in IMAGE_SUFFIXES or not stem.startswith(prefix):
        return None
    match = _CAPTURE_TAIL.fullmatch(stem, len(prefix))
    if match is None:
        return None
    hours, minutes, seconds, millis = map(int, match.groups())
    return (((hours * 60 + minutes) * 60 + seconds) * 1000 + millis) * 1000
