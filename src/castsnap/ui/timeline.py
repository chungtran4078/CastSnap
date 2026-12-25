"""The seek bar, with one coloured mark per captured frame.

Each character has a lane, so the bar doubles as a map of who appears where.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from castsnap.core.naming import format_timestamp
from castsnap.ui import theme
from castsnap.ui.language import show_text

_MARGIN = 16
_LANES_TOP = 8
_LANES_HEIGHT = 30
_TRACK_TOP = _LANES_TOP + _LANES_HEIGHT + 6
_TRACK_HEIGHT = 6


@dataclass(slots=True)
class Lane:
    colour: QColor
    times_us: list[int] = field(default_factory=list)


class Timeline(QWidget):
    seek_requested = Signal(int)  # milliseconds

    def __init__(self) -> None:
        super().__init__()
        self._duration_us = 0
        self._position_us = 0
        self._lanes: Sequence[Lane] = ()
        # Automatic capture can leave thousands of marks: draw each of them only once.
        self._marks = QPixmap()
        self._hover_x: float | None = None
        self._dragging = False
        self.setMouseTracking(True)
        show_text(self, "player.timeline", "setAccessibleName")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(400, _TRACK_TOP + _TRACK_HEIGHT + 12)

    def set_duration(self, duration_ms: int) -> None:
        self._duration_us = duration_ms * 1000
        self._marks = QPixmap()
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if duration_ms else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def set_position(self, position_us: int) -> None:
        if not self._dragging:
            self._position_us = position_us
            self.update()

    def set_lanes(self, lanes: Sequence[Lane]) -> None:
        self._lanes = lanes
        self.redraw_marks()

    def redraw_marks(self) -> None:
        self._marks = QPixmap()
        self.update()

    def add_mark(self, lane: Lane, time_us: int) -> None:
        lane.times_us.append(time_us)
        if not self._marks.isNull():
            with QPainter(self._marks) as painter:
                self._paint_marks(painter, only=(lane, time_us))
        self.update()

    def _x_of(self, time_us: int) -> float:
        share = min(1.0, time_us / self._duration_us) if self._duration_us else 0.0
        return _MARGIN + share * (self.width() - 2 * _MARGIN)

    def _time_at(self, x: float) -> int:
        share = (x - _MARGIN) / max(1, self.width() - 2 * _MARGIN)
        return round(min(1.0, max(0.0, share)) * self._duration_us)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        # An unfinished painter crashes Qt, so end it even when painting fails.
        with QPainter(self) as painter:
            self._paint(painter)

    def _paint(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        width = self.width() - 2 * _MARGIN

        painter.setBrush(QColor(theme.STAGE))
        painter.drawRoundedRect(QRectF(_MARGIN, _LANES_TOP, width, _LANES_HEIGHT), 5, 5)
        if self._marks.isNull():
            scale = self.devicePixelRatioF()
            self._marks = QPixmap(self.size() * scale)
            self._marks.setDevicePixelRatio(scale)
            self._marks.fill(Qt.GlobalColor.transparent)
            with QPainter(self._marks) as marks:
                self._paint_marks(marks)
        painter.drawPixmap(0, 0, self._marks)

        track = QRectF(_MARGIN, _TRACK_TOP, width, _TRACK_HEIGHT)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.LINE))
        painter.drawRoundedRect(track, 3, 3)
        if not self._duration_us:
            return
        playhead = self._x_of(self._position_us)
        painter.setBrush(QColor(theme.MUTED))
        painter.drawRoundedRect(QRectF(_MARGIN, _TRACK_TOP, playhead - _MARGIN, 6), 3, 3)
        painter.setBrush(QColor(theme.PAPER))
        painter.drawRect(QRectF(playhead - 1, _LANES_TOP - 3, 2, _LANES_HEIGHT + 9))
        painter.drawEllipse(QPointF(playhead, track.center().y()), 7, 7)
        if self._hover_x is not None:
            self._paint_hover(painter, self._hover_x)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        self._marks = QPixmap()
        super().resizeEvent(event)

    def _paint_marks(self, painter: QPainter, only: tuple[Lane, int] | None = None) -> None:
        if not self._lanes or not self._duration_us:
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        inner_top, inner_height = _LANES_TOP + 3, _LANES_HEIGHT - 6
        lane_height = inner_height / len(self._lanes)
        gap = 1 if lane_height > 4 else 0
        for row, lane in enumerate(self._lanes):
            if only is not None and lane is not only[0]:
                continue
            painter.setBrush(lane.colour)
            top = inner_top + row * lane_height
            times = lane.times_us if only is None else [only[1]]
            # Marks closer than half a pixel look the same as one.
            for x in {round(self._x_of(time_us) * 2) / 2 for time_us in times}:
                painter.drawRoundedRect(QRectF(x - 1.5, top, 3, lane_height - gap), 1, 1)

    def _paint_hover(self, painter: QPainter, x: float) -> None:
        text = format_timestamp(self._time_at(x), ":", ".")
        painter.setFont(theme.timecode_font(12))
        width = painter.fontMetrics().horizontalAdvance(text) + 14
        left = min(self.width() - _MARGIN - width, max(_MARGIN, x - width / 2))
        painter.setPen(QPen(QColor(theme.MUTED), 1))
        painter.drawLine(QPointF(x, _LANES_TOP), QPointF(x, _TRACK_TOP + _TRACK_HEIGHT))
        painter.setBrush(QColor(theme.RAISED))
        painter.setPen(QColor(theme.LINE))
        bubble = QRectF(left, _LANES_TOP + 4, width, 22)
        painter.drawRoundedRect(bubble, 5, 5)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(bubble, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._duration_us:
            self._dragging = True
            self._seek(event.position().x())
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        x = event.position().x()
        self._hover_x = min(self.width() - _MARGIN, max(_MARGIN, x))
        if self._dragging:
            self._seek(x)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._dragging = False
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        self._hover_x = None
        self.update()
        super().leaveEvent(event)

    def _seek(self, x: float) -> None:
        self._position_us = self._time_at(x)
        self.seek_requested.emit(self._position_us // 1000)
        self.update()
