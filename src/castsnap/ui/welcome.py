"""First screen: choose a project folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QVBoxLayout, QWidget

from castsnap.i18n import LANGUAGES, current_language
from castsnap.ui.brand import Brand
from castsnap.ui.icons import icon
from castsnap.ui.language import language, show_text
from castsnap.ui.widgets import label, push_button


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
        content.addWidget(Brand())
        content.addSpacing(24)
        content.addWidget(label("welcome.lead", "lead"))
        content.addSpacing(28)
        choose = push_button("welcome.choose", "primary")
        choose.clicked.connect(self.choose_requested)
        row = QHBoxLayout()
        row.addWidget(choose)
        row.addStretch(1)
        content.addLayout(row)
        content.addSpacing(10)
        hint = label("welcome.hint", "muted")
        content.addWidget(hint)
        content.addSpacing(32)
        self._recent_title = label("welcome.recent", "title")
        content.addWidget(self._recent_title)
        content.addSpacing(10)
        self._recent = QVBoxLayout()
        self._recent.setSpacing(6)
        content.addLayout(self._recent)

        self.language_button = QToolButton()
        self.language_button.setProperty("role", "quiet")
        self.language_button.setIcon(icon("globe"))
        self.language_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.language_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        show_text(self.language_button, "language", "setAccessibleName")
        self._show_language()
        language.changed.connect(self._show_language)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.addWidget(self.language_button, 0, Qt.AlignmentFlag.AlignRight)
        layout.addStretch(2)
        layout.addWidget(column, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(3)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    @Slot()
    def _show_language(self) -> None:
        self.language_button.setText(f" {LANGUAGES[current_language()]}")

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
