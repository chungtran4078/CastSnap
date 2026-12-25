"""First screen: choose a project folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from castsnap.ui import theme
from castsnap.ui.widgets import label, push_button

# Position and lane of each mark: scenes in which one or more characters appear.
_MARKS = (
    (0.02, 0), (0.05, 0), (0.09, 2), (0.13, 0), (0.15, 2), (0.24, 1), (0.27, 1), (0.31, 3),
    (0.34, 1), (0.36, 3), (0.45, 0), (0.48, 4), (0.52, 4), (0.55, 0), (0.63, 2), (0.66, 2),
    (0.68, 1), (0.77, 3), (0.80, 4), (0.83, 3), (0.90, 0), (0.93, 1), (0.95, 2), (0.98, 4),
)  # fmt: skip


class _Strip(QWidget):
    """The timeline marks as a brand image: one lane and colour per character."""

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(520, 74)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        # An unfinished painter crashes Qt, so end it even when painting fails.
        with QPainter(self) as painter:
            self._paint(painter)

    def _paint(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        lane = self.height() / 5
        for position, row in _MARKS:
            painter.setBrush(QColor(theme.CHARACTER_COLOURS[row]))
            x = position * (self.width() - 6)
            painter.drawRoundedRect(QRectF(x, row * lane, 6, lane - 3), 2, 2)


class WelcomePage(QWidget):
    choose_requested = Signal()
    recent_chosen = Signal(object)  # Path

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        column = QWidget()
        column.setFixedWidth(520)
        content = QVBoxLayout(column)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        strip = _Strip()
        strip.setFixedHeight(74)
        content.addWidget(strip)
        content.addSpacing(28)
        content.addWidget(label("CastSnap", "hero"))
        content.addSpacing(4)
        content.addWidget(label("Chụp frame từ video, xếp sẵn theo từng nhân vật.", "lead"))
        content.addSpacing(28)
        choose = push_button("Chọn thư mục project", "primary")
        choose.clicked.connect(self.choose_requested)
        row = QHBoxLayout()
        row.addWidget(choose)
        row.addStretch(1)
        content.addLayout(row)
        content.addSpacing(10)
        hint = label("Thư mục chưa có project sẽ được tạo mới. Ảnh lưu ngay trong đó.", "muted")
        content.addWidget(hint)
        content.addSpacing(32)
        self._recent_title = label("Mở gần đây", "title")
        content.addWidget(self._recent_title)
        content.addSpacing(10)
        self._recent = QVBoxLayout()
        self._recent.setSpacing(6)
        content.addLayout(self._recent)

        layout = QVBoxLayout(self)
        layout.addStretch(2)
        layout.addWidget(column, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(3)

    def set_recent(self, folders: list[Path]) -> None:
        while (item := self._recent.takeAt(0)) is not None:
            item.widget().hide()
            item.widget().deleteLater()
        self._recent_title.setVisible(bool(folders))
        for folder in folders:
            button = push_button("", "recent", "folder")
            metrics = button.fontMetrics()
            place = metrics.elidedText(
                str(folder.parent), Qt.TextElideMode.ElideMiddle, 400 - _width(metrics, folder)
            )
            # A single & would mark a keyboard mnemonic.
            button.setText(f"  {folder.name}   {place}".replace("&", "&&"))
            button.setToolTip(str(folder))
            button.clicked.connect(lambda _=False, folder=folder: self.recent_chosen.emit(folder))
            self._recent.addWidget(button)


def _width(metrics: object, folder: Path) -> int:
    return min(250, metrics.horizontalAdvance(folder.name))  # type: ignore[attr-defined]
