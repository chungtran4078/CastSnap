"""Conversions between widget coordinates and video pixels.

Widget coordinates are Qt's logical pixels, so the screen scale (HiDPI) never enters
these formulas. The video size is always the size *after* rotation metadata is applied.
"""

from __future__ import annotations

from dataclasses import dataclass

Size = tuple[int, int]


@dataclass(frozen=True, slots=True)
class Region:
    """A crop rectangle in video pixels."""

    x: int
    y: int
    width: int
    height: int

    def as_list(self) -> list[int]:
        return [self.x, self.y, self.width, self.height]


@dataclass(frozen=True, slots=True)
class ViewRect:
    """The area of a widget that the picture covers, black bars excluded."""

    x: float
    y: float
    width: float
    height: float


def fit_rect(aspect: float, width: float, height: float) -> ViewRect:
    """Center a picture of the given aspect ratio inside ``width`` x ``height``."""
    if aspect <= 0 or width <= 0 or height <= 0:
        return ViewRect(0, 0, 0, 0)
    if width / height > aspect:
        fitted = height * aspect
        return ViewRect((width - fitted) / 2, 0, fitted, height)
    fitted = width / aspect
    return ViewRect(0, (height - fitted) / 2, width, fitted)


def view_to_video(x: float, y: float, view: ViewRect, video: Size) -> tuple[float, float]:
    """Map a widget point to video pixels, clamped to the picture."""
    if view.width <= 0 or view.height <= 0:
        return 0.0, 0.0
    across = min(1.0, max(0.0, (x - view.x) / view.width))
    down = min(1.0, max(0.0, (y - view.y) / view.height))
    return across * video[0], down * video[1]


def region_to_view(region: Region, view: ViewRect, video: Size) -> ViewRect:
    """Map a region in video pixels to widget coordinates."""
    scale_x, scale_y = view.width / video[0], view.height / video[1]
    return ViewRect(
        view.x + region.x * scale_x,
        view.y + region.y * scale_y,
        region.width * scale_x,
        region.height * scale_y,
    )


def region_from_points(a: tuple[float, float], b: tuple[float, float], video: Size) -> Region:
    """Build the region spanned by two video points; it is at least one pixel large."""
    left, right = _span(a[0], b[0], video[0])
    top, bottom = _span(a[1], b[1], video[1])
    return Region(left, top, right - left, bottom - top)


def _span(a: float, b: float, limit: int) -> tuple[int, int]:
    low = min(limit - 1, max(0, round(min(a, b))))
    high = min(limit, max(low + 1, round(max(a, b))))
    return low, high


def move_region(region: Region, dx: float, dy: float, video: Size) -> Region:
    """Shift a region without letting it leave the picture or change size."""
    x = min(video[0] - region.width, max(0, round(region.x + dx)))
    y = min(video[1] - region.height, max(0, round(region.y + dy)))
    return Region(x, y, region.width, region.height)


def clamp_region(region: Region, video: Size) -> Region | None:
    """Limit a region to the picture; ``None`` when they do not overlap."""
    left, top = max(0, region.x), max(0, region.y)
    right = min(video[0], region.x + region.width)
    bottom = min(video[1], region.y + region.height)
    if right <= left or bottom <= top:
        return None
    return Region(left, top, right - left, bottom - top)
