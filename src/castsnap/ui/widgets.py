"""Small shared widgets."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QWidget,
)

from castsnap.ui import theme
from castsnap.ui.icons import icon
from castsnap.ui.language import show_text


def label(key: str, role: str) -> QLabel:
    """Create a label; ``key`` names its text, or is empty to set one later."""
    result = QLabel()
    if key:
        show_text(result, key)
    result.setProperty("role", role)
    return result


def push_button(key: str, role: str = "", icon_name: str = "") -> QPushButton:
    button = QPushButton()
    if key:
        show_text(button, key)
    if role:
        button.setProperty("role", role)
    if icon_name:
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(18, 18))
    # Clicking must not take the focus, or Space would press the button again.
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    return button


def icon_button(icon_name: str, key: str, shortcut_hint: str = "", **values: object) -> QToolButton:
    button = QToolButton()
    button.setProperty("role", "quiet")
    button.setIcon(icon(icon_name))
    button.setIconSize(QSize(20, 20))
    name_button(button, key, shortcut_hint, **values)
    button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    return button


def name_button(
    button: QAbstractButton, key: str, shortcut_hint: str = "", **values: object
) -> None:
    """Describe a button without text, for the mouse and for screen readers."""
    show_text(button, key, "setAccessibleName", **values)
    wrap = f"{{}} ({shortcut_hint})" if shortcut_hint else "{}"
    show_text(button, key, "setToolTip", wrap, **values)


class ElidedLabel(QLabel):
    """A label that shortens its text instead of forcing the window wider."""

    def __init__(self, role: str, mode: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle) -> None:
        super().__init__()
        self.setProperty("role", role)
        self._mode = mode
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self._full, self._mode, self.width()))


class Segments(QFrame):
    """A row of mutually exclusive choices, given as (value, text key)."""

    chosen = Signal(str)

    def __init__(
        self, options: Sequence[tuple[str, str]], name: str, *, compact: bool = False
    ) -> None:
        super().__init__()
        self.setObjectName("segments")
        self.setProperty("compact", compact)
        show_text(self, name, "setAccessibleName")
        self._buttons: dict[str, QPushButton] = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        group = QButtonGroup(self)
        for value, key in options:
            button = push_button(key)
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, value=value: self.chosen.emit(value))
            group.addButton(button)
            layout.addWidget(button, 1)
            self._buttons[value] = button

    def set_value(self, value: str) -> None:
        self._buttons[value].setChecked(True)

    def button(self, value: str) -> QPushButton:
        return self._buttons[value]


class Stepper(QWidget):
    """A number field with minus and plus buttons."""

    changed = Signal(int)

    def __init__(self, low: int, high: int, step: int, suffix: str, name: str) -> None:
        super().__init__()
        self.field = QSpinBox()
        self.field.setRange(low, high)
        self.field.setSingleStep(step)
        self.field.setSuffix(suffix)
        self.field.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.field.setKeyboardTracking(False)
        show_text(self.field, name, "setAccessibleName")
        # Return hands the keyboard back to the capture shortcuts.
        self.field.lineEdit().returnPressed.connect(self.field.clearFocus)
        self.field.valueChanged.connect(self.changed)
        less = icon_button("minus", "settings.decrease", step=f"{step}{suffix}")
        more = icon_button("plus", "settings.increase", step=f"{step}{suffix}")
        less.setAutoRepeat(True)
        more.setAutoRepeat(True)
        less.clicked.connect(self.field.stepDown)
        more.clicked.connect(self.field.stepUp)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(less)
        layout.addWidget(self.field, 1)
        layout.addWidget(more)

    def set_value(self, value: int) -> None:
        """Show a value without reporting it as an edit."""
        self.field.blockSignals(True)
        self.field.setValue(value)
        self.field.blockSignals(False)


class Toast(QLabel):
    """A short message at the bottom of its parent. Click to dismiss."""

    INFO_MS = 4000
    ERROR_MS = 10_000

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._anchor = parent
        parent.installEventFilter(self)
        self.hide()

    def set_anchor(self, anchor: QWidget) -> None:
        """Place messages at the bottom of ``anchor``, a descendant of the parent."""
        self._anchor.removeEventFilter(self)
        self._anchor = anchor
        anchor.installEventFilter(self)

    def show_message(self, text: str, *, error: bool = False) -> None:
        border = theme.ERROR if error else theme.CONTROL_LINE
        self.setStyleSheet(
            f"background: {theme.RAISED}; border: 1px solid {border}; border-radius: 10px;"
            "padding: 11px 18px; font-weight: 500;"
        )
        self.setText(text)
        self._place()
        self.show()
        self.raise_()
        self._timer.start(self.ERROR_MS if error else self.INFO_MS)

    def _place(self) -> None:
        area = self._anchor.rect()
        limit = max(200, min(560, area.width() - 48))
        self.setMinimumWidth(0)
        self.setMaximumWidth(limit)
        lines = self.text().split("\n")
        natural = max(self.fontMetrics().horizontalAdvance(line) for line in lines) + 48
        width = min(limit, natural)
        height = self.heightForWidth(width)
        self.setFixedSize(width, height)
        corner = QPoint((area.width() - width) // 2, area.height() - height - 20)
        self.move(self._anchor.mapTo(self.parentWidget(), corner))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.hide()
        event.accept()
