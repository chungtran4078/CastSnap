"""First screen: choose a project folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from castsnap.ui.icons import app_mark
from castsnap.ui.widgets import label, push_button

MARK_HEIGHT = 104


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
        mark = QLabel()
        mark.setPixmap(app_mark(MARK_HEIGHT, QGuiApplication.primaryScreen().devicePixelRatio()))
        content.addWidget(mark)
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
