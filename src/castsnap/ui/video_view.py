"""Video display and the crop region drawn on top of it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtMultimedia import QVideoFrame, QVideoSink
from PySide6.QtWidgets import QSizePolicy, QWidget

from castsnap.core.geometry import (
    Region,
    Size,
    ViewRect,
    fit_rect,
    move_region,
    region_from_points,
    region_to_view,
    view_to_video,
)
from castsnap.i18n import tr
from castsnap.ui import theme

_GRAB = 9
_CLICK_SLOP = 4
_NEW, _MOVE = "new", "move"
_CURSORS = {
    _NEW: Qt.CursorShape.CrossCursor,
    _MOVE: Qt.CursorShape.SizeAllCursor,
    "l": Qt.CursorShape.SizeHorCursor,
    "r": Qt.CursorShape.SizeHorCursor,
    "t": Qt.CursorShape.SizeVerCursor,
    "b": Qt.CursorShape.SizeVerCursor,
    "lt": Qt.CursorShape.SizeFDiagCursor,
    "rb": Qt.CursorShape.SizeFDiagCursor,
    "rt": Qt.CursorShape.SizeBDiagCursor,
    "lb": Qt.CursorShape.SizeBDiagCursor,
}


@dataclass(frozen=True, slots=True)
class Area:
    """A capture area to draw; without a name it is the common one."""

    region: Region | None
    name: str = ""
    colour: str = theme.PAPER


class VideoView(QWidget):
    clicked = Signal()
    region_edited = Signal(object)  # Region, in video pixels
    frame_shown = Signal(object)  # time in microseconds

    def __init__(self) -> None:
        super().__init__()
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self._frame: QVideoFrame | None = None
        self._image = QImage()
        self._time_us: int | None = None
        self._painted_us: int | None = None
        self._holding = False
        self._video_size: Size | None = None
        self._edited: Area | None = None
        self._region: Region | None = None
        self._others: Sequence[Area] = ()
        self._press: QPointF | None = None
        self._grip = ""
        self._drag_from: Region | None = None
        self._moved = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(320, 200)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(960, 540)

    # --- frames -------------------------------------------------------------

    @property
    def shown_us(self) -> int | None:
        """Timestamp of the frame the user is looking at."""
        return self._time_us if self._painted_us is None else self._painted_us

    @property
    def is_holding(self) -> bool:
        return self._holding

    def hold(self, image: QImage, time_us: int) -> None:
        """Show an exact frame and ignore the player until :meth:`release`."""
        self._holding = True
        self._frame = None
        self._show(image, time_us)

    def release(self) -> None:
        """Let the next frame of the player replace the held one."""
        self._holding = False

    def _show(self, image: QImage, time_us: int) -> None:
        self._image = image
        self._time_us = time_us
        if not self.isVisible():
            self._painted_us = None
        self.update()
        self.frame_shown.emit(time_us)

    def clear(self) -> None:
        self._frame = None
        self._image = QImage()
        self._time_us = None
        self._painted_us = None
        self._holding = False
        self._video_size = None
        self.update()

    def set_video_size(self, size: Size | None) -> None:
        """Set the pixel size after rotation; regions cannot be edited without it."""
        self._video_size = size
        self._update_cursor(None)
        self.update()

    @Slot(QVideoFrame)
    def _on_frame(self, frame: QVideoFrame) -> None:
        # Qt sends an empty frame at the end of the video; keep showing the last one.
        if not frame.isValid() or self._holding:
            return
        # Python only borrows the signal's argument, so keep a copy. It is converted
        # when painted, which skips the work for frames that never reach the screen.
        self._frame = QVideoFrame(frame)
        self._show(QImage(), frame.startTime())

    # --- region -------------------------------------------------------------

    def set_areas(self, edited: Area | None, others: Sequence[Area] = ()) -> None:
        """Show the area that can be dragged with the mouse, and outlines of the others."""
        self._edited = edited
        self._region = edited.region if edited else None
        self._others = others
        self._press = None
        self._update_cursor(None)
        self.update()

    def _view_rect(self) -> ViewRect:
        if self._image.isNull():
            return ViewRect(0, 0, 0, 0)
        aspect = self._image.width() / self._image.height()
        return fit_rect(aspect, self.width(), self.height())

    def _region_rect(self, region: Region | None) -> QRectF | None:
        if region is None or self._video_size is None or self._image.isNull():
            return None
        shown = region_to_view(region, self._view_rect(), self._video_size)
        return QRectF(shown.x, shown.y, shown.width, shown.height)

    @property
    def _can_edit(self) -> bool:
        return (
            self._edited is not None and self._video_size is not None and not self._image.isNull()
        )

    def _grip_at(self, point: QPointF) -> str:
        """Return which part of the region is under ``point``."""
        rect = self._region_rect(self._region)
        if rect is None or not rect.adjusted(-_GRAB, -_GRAB, _GRAB, _GRAB).contains(point):
            return _NEW
        # Small regions keep a zone in the middle that still moves them.
        reach_x, reach_y = min(_GRAB, rect.width() / 4), min(_GRAB, rect.height() / 4)
        grip = ""
        if point.x() <= rect.left() + reach_x:
            grip = "l"
        elif point.x() >= rect.right() - reach_x:
            grip = "r"
        if point.y() <= rect.top() + reach_y:
            grip += "t"
        elif point.y() >= rect.bottom() - reach_y:
            grip += "b"
        return grip or _MOVE

    def _update_cursor(self, point: QPointF | None) -> None:
        if not self._can_edit:
            self.unsetCursor()
        else:
            self.setCursor(_CURSORS[_NEW if point is None else self._grip_at(point)])

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self._press = event.position()
        self._moved = False
        self._drag_from = self._region
        self._grip = self._grip_at(self._press) if self._can_edit else ""

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        point = event.position()
        if self._press is None:
            self._update_cursor(point)
            return
        if (point - self._press).manhattanLength() >= _CLICK_SLOP:
            self._moved = True
        if self._moved and self._grip and self._can_edit:
            self._region = self._dragged_region(self._press, point)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        self._press = None
        if not self._moved:
            self.clicked.emit()
        elif self._grip and self._region is not None and self._region != self._drag_from:
            self.region_edited.emit(self._region)
        self._update_cursor(event.position())

    def _dragged_region(self, start: QPointF, point: QPointF) -> Region:
        assert self._video_size is not None
        view, video = self._view_rect(), self._video_size
        x, y = view_to_video(point.x(), point.y(), view, video)
        base = self._drag_from
        if self._grip == _NEW or base is None:
            return region_from_points(
                view_to_video(start.x(), start.y(), view, video), (x, y), video
            )
        if self._grip == _MOVE:
            dx = (point.x() - start.x()) / view.width * video[0]
            dy = (point.y() - start.y()) / view.height * video[1]
            return move_region(base, dx, dy, video)
        left, top = base.x, base.y
        right, bottom = base.x + base.width, base.y + base.height
        return region_from_points(
            (x if "l" in self._grip else left, y if "t" in self._grip else top),
            (x if "r" in self._grip else right, y if "b" in self._grip else bottom),
            video,
        )

    # --- painting -----------------------------------------------------------

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        # An unfinished painter crashes Qt, so end it even when painting fails.
        with QPainter(self) as painter:
            self._paint(painter)

    def _paint(self, painter: QPainter) -> None:
        painter.fillRect(self.rect(), QColor(theme.STAGE))
        if self._image.isNull() and self._frame is not None:
            self._image = self._frame.toImage()
        if self._image.isNull():
            return
        self._painted_us = self._time_us
        view = self._view_rect()
        target = QRectF(view.x, view.y, view.width, view.height)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(target, self._image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._edited is not None:
            self._paint_edited(painter, target, self._edited)
        for area in self._others:
            rect = self._region_rect(area.region)
            if rect is not None:
                painter.setPen(QPen(QColor(area.colour), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(rect)
                self._paint_name(painter, rect, area)

    def _paint_edited(self, painter: QPainter, picture: QRectF, area: Area) -> None:
        rect = self._region_rect(self._region)
        if rect is None:
            key = "region.prompt_for" if area.name else "region.prompt"
            self._paint_tag(painter, picture.center(), tr(key, name=area.name))
            return
        shade = QPainterPath()
        shade.addRect(picture)
        hole = QPainterPath()
        hole.addRect(rect)
        painter.fillPath(shade.subtracted(hole), QColor(0, 0, 0, 130))
        painter.setPen(QPen(QColor(area.colour), 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        self._paint_corners(painter, rect, QColor(area.colour))
        if area.name:
            self._paint_name(painter, rect, area)
        if self._press is not None and self._moved and self._region is not None:
            text = f"{self._region.width} × {self._region.height}"
            self._paint_tag(painter, rect.center(), text)

    @staticmethod
    def _paint_corners(painter: QPainter, rect: QRectF, colour: QColor) -> None:
        painter.setPen(QPen(colour, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap))
        arm = min(16.0, rect.width() / 3, rect.height() / 3)
        for corner, across, down in (
            (rect.topLeft(), 1, 1),
            (rect.topRight(), -1, 1),
            (rect.bottomLeft(), 1, -1),
            (rect.bottomRight(), -1, -1),
        ):
            painter.drawLine(corner, corner + QPointF(arm * across, 0))
            painter.drawLine(corner, corner + QPointF(0, arm * down))

    @staticmethod
    def _paint_name(painter: QPainter, rect: QRectF, area: Area) -> None:
        """Write the name on a flag in the top left corner of the area."""
        painter.setFont(theme.font(12, QFont.Weight.DemiBold))
        metrics = painter.fontMetrics()
        room = max(24, int(rect.width()) - 14)
        name = metrics.elidedText(area.name, Qt.TextElideMode.ElideRight, room)
        flag = QRectF(rect.left(), rect.top(), metrics.horizontalAdvance(name) + 14, 21)
        painter.fillRect(flag, QColor(area.colour))
        painter.setPen(QColor(theme.INK))
        painter.drawText(flag, Qt.AlignmentFlag.AlignCenter, name)

    @staticmethod
    def _paint_tag(painter: QPainter, center: QPointF, text: str) -> None:
        painter.setFont(theme.font(14))
        box = QRectF(0, 0, painter.fontMetrics().horizontalAdvance(text) + 28, 34)
        box.moveCenter(center)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 190))
        painter.drawRoundedRect(box, 8, 8)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._update_cursor(None)
        super().leaveEvent(event)
