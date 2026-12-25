"""The logo with the name sliding out from behind it."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QWidget

from castsnap.ui import theme
from castsnap.ui.icons import app_mark

MARK_HEIGHT = 104
TEXT_SIZE = 64
GAP = 26
# Let the window settle first, or the start of the movement is lost.
DELAY_MS = 350
DURATION_MS = 900


class Brand(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setAccessibleName("CastSnap")
        self._mark = app_mark(MARK_HEIGHT, QGuiApplication.primaryScreen().devicePixelRatio())
        self._mark_width = self._mark.deviceIndependentSize().width()
        self._name, self._name_width = _name_path()
        self._progress = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setDuration(DURATION_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._set_progress)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(DELAY_MS)
        self._delay.timeout.connect(self._animation.start)
        self.setFixedHeight(MARK_HEIGHT)

    @property
    def progress(self) -> float:
        """How far the name is out: 0 is hidden behind the logo, 1 is in place."""
        return self._progress

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(round(self._mark_width + GAP + self._name_width), MARK_HEIGHT)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        # A spontaneous event is only the window coming back from being minimised.
        if event.spontaneous():
            return
        # Keep the hints in a variable: PySide deletes what a temporary one returned.
        hints = QGuiApplication.styleHints()
        if hints.accessibility().motionPreference() == Qt.MotionPreference.ReducedMotion:
            self._set_progress(1.0)
        else:
            self._set_progress(0.0)
            self._delay.start()

    def _set_progress(self, value: float) -> None:
        self._progress = value
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawPixmap(0, 0, self._mark)
            # The logo has gaps, so cut the name at its edge instead of drawing it below.
            painter.setClipRect(QRectF(self._mark_width, 0, self.width(), self.height()))
            hidden = (1 - self._progress) * (GAP + self._name_width)
            painter.translate(self._mark_width + GAP - hidden, self.height() / 2)
            painter.fillPath(self._name, QColor(theme.TEXT))


def _name_path() -> tuple[QPainterPath, float]:
    """Return the name, vertically centred on its capitals, and its width.

    Outlines move by fractions of a pixel; text would jump from pixel to pixel.
    """
    path = QPainterPath()
    # Letters may be drawn with overlapping strokes; the default rule leaves holes there.
    path.setFillRule(Qt.FillRule.WindingFill)
    x = 0.0
    for text, weight in (("Cast", QFont.Weight.Bold), ("Snap", QFont.Weight.Light)):
        font = theme.font(TEXT_SIZE, weight)
        metrics = QFontMetricsF(font)
        path.addText(x, metrics.capHeight() / 2, font, text)
        x += metrics.horizontalAdvance(text)
    return path, x
