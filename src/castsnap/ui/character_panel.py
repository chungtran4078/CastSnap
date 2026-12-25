"""The side panel: edit the characters, then capture with one button each."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from castsnap.core.naming import sanitize_name
from castsnap.core.project import (
    FORMATS,
    HOTKEYS,
    MAX_INTERVAL_MS,
    MAX_OFFSET_MS,
    MIN_INTERVAL_MS,
    CaptureSettings,
    Character,
)
from castsnap.i18n import tr
from castsnap.ui import theme
from castsnap.ui.icons import icon
from castsnap.ui.language import show_text
from castsnap.ui.widgets import ElidedLabel, Segments, Stepper, icon_button, label, push_button

PANEL_WIDTH = 336


class CharacterButton(QAbstractButton):
    """Captures on press, not on release. Shows the key, the count and the last image."""

    def __init__(self, character: Character) -> None:
        super().__init__()
        self.character = character
        self._count = 0
        self._takes_part = False
        self._thumbnail = QImage()
        self._colour = theme.character_colour(character)
        self._flash = QVariantAnimation(self)
        self._flash.setStartValue(0.6)
        self._flash.setEndValue(0.0)
        self._flash.setDuration(420)
        self._flash.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._flash.valueChanged.connect(lambda _: self.update())
        self.pressed.connect(self.flash)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        key = "capture.for_key" if character.hotkey else "capture.for"
        self.setToolTip(tr(key, name=character.name, key=character.hotkey))
        self._describe()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(280, 66)

    @property
    def count(self) -> int:
        return self._count

    def set_count(self, count: int) -> None:
        self._count = count
        self._describe()
        self.update()

    def set_automatic(self, takes_part: bool) -> None:
        """Show whether automatic capture includes this character."""
        self._takes_part = takes_part
        self.update()

    def set_thumbnail(self, thumbnail: QImage) -> None:
        self._thumbnail = thumbnail
        self.update()

    def flash(self) -> None:
        self._flash.stop()
        self._flash.start()

    def _describe(self) -> None:
        self.setAccessibleName(tr("capture.describe", name=self.character.name, count=self._count))

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        # An unfinished painter crashes Qt, so end it even when painting fails.
        with QPainter(self) as painter:
            self._paint(painter)

    def _paint(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        shape = QPainterPath()
        shape.addRoundedRect(box, theme.RADIUS, theme.RADIUS)
        painter.save()
        painter.setClipPath(shape)
        painter.fillRect(box, QColor(theme.HOVER if self.underMouse() else theme.RAISED))
        key = QRectF(box.left(), box.top(), 50, box.height())
        painter.fillRect(key, self._colour)
        right = self._paint_thumbnail(painter, box)
        if self._flash.state() == QAbstractAnimation.State.Running:
            glow = QColor(self._colour)
            glow.setAlphaF(self._flash.currentValue())
            painter.fillRect(box, glow)
        painter.restore()

        painter.setPen(QColor(theme.INK))
        painter.setFont(theme.font(22, QFont.Weight.Bold))
        painter.drawText(key, Qt.AlignmentFlag.AlignCenter, self.character.hotkey or "·")
        text = QRectF(key.right() + 14, box.top() + 11, right - key.right() - 24, 22)
        painter.setPen(QColor(theme.TEXT))
        painter.setFont(theme.font(16, QFont.Weight.DemiBold))
        name = painter.fontMetrics().elidedText(
            self.character.name, Qt.TextElideMode.ElideRight, int(text.width())
        )
        painter.drawText(text, Qt.AlignmentFlag.AlignVCenter, name)
        painter.setPen(QColor(theme.MUTED))
        painter.setFont(theme.font(13))
        details = painter.fontMetrics().elidedText(
            self._details(), Qt.TextElideMode.ElideRight, int(text.width())
        )
        painter.drawText(text.translated(0, 23), Qt.AlignmentFlag.AlignVCenter, details)
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.PAPER), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shape)

    def _details(self) -> str:
        count = tr("capture.count", count=self._count) if self._count else tr("capture.none")
        parts = [count]
        if self._takes_part:
            parts.append(tr("auto.tag"))
        if self.character.folder != sanitize_name(self.character.name):
            parts.append(self.character.folder)
        return " · ".join(parts)

    def _paint_thumbnail(self, painter: QPainter, box: QRectF) -> float:
        """Fill the right side with the last image; return where the text must end."""
        if self._thumbnail.isNull():
            return box.right()
        frame = QRectF(box.right() - 92, box.top(), 92, box.height())
        scale = max(
            frame.width() / self._thumbnail.width(), frame.height() / self._thumbnail.height()
        )
        source = QRectF(0, 0, frame.width() / scale, frame.height() / scale)
        source.moveCenter(QRectF(self._thumbnail.rect()).center())
        painter.drawImage(frame, self._thumbnail, source)
        return frame.left()


class CharacterRow(QWidget):
    """One editable character."""

    renamed = Signal(object, str)
    hotkey_chosen = Signal(object, str)
    removed = Signal(object)
    region_requested = Signal(object)
    region_removed = Signal(object)
    auto_chosen = Signal(object, bool)

    def __init__(self, character: Character) -> None:
        super().__init__()
        self.character = character
        colour = self._colour = theme.character_colour(character).name()
        key = QToolButton()
        key.setText(character.hotkey or "·")
        key.setToolTip(tr("characters.change_hotkey"))
        shown = character.hotkey or tr("characters.hotkey_none")
        key.setAccessibleName(tr("characters.hotkey_of", name=character.name, key=shown))
        key.setFixedSize(36, 36)
        key.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        key.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        key.setStyleSheet(
            f"QToolButton {{ background: {colour}; color: {theme.INK}; font-size: 16px;"
            "font-weight: 700; padding: 0; }"
            f"QToolButton:focus {{ border: 2px solid {theme.PAPER}; }}"
        )
        menu = QMenu(key)
        for value in (*HOTKEYS, ""):
            name = "characters.hotkey" if value else "characters.no_hotkey"
            action = menu.addAction(tr(name, key=value))
            action.triggered.connect(
                lambda _=False, value=value: self.hotkey_chosen.emit(self.character, value)
            )
        key.setMenu(menu)

        self.name = QLineEdit(character.name)
        self.name.setAccessibleName(tr("characters.name"))
        self.name.setMaxLength(100)
        self.name.setMinimumHeight(36)
        self.name.editingFinished.connect(self._finish)
        remove = icon_button("remove", "characters.remove", name=character.name)
        remove.clicked.connect(lambda: self.removed.emit(self.character))

        self.auto_button = icon_button("auto", "auto.member", name=character.name)
        self.auto_button.setCheckable(True)
        self.auto_button.setVisible(False)
        self.auto_button.clicked.connect(
            lambda checked: self.auto_chosen.emit(self.character, checked)
        )
        self.region_button = icon_button("crop", "region.draw_own", name=character.name)
        self.region_button.setProperty("role", "toggle")
        self.region_button.setCheckable(True)
        self.region_button.clicked.connect(lambda: self.region_requested.emit(self.character))

        # A second line says what the own area is, only when there is one.
        self._region_line = QWidget()
        self._region_text = label("", "muted")
        forget = push_button("region.remove_own", "link")
        show_text(forget, "region.remove_own_hint", "setToolTip", name=character.name)
        forget.clicked.connect(lambda: self.region_removed.emit(self.character))
        self._forget = forget
        line = QHBoxLayout(self._region_line)
        line.setContentsMargins(44, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(self._region_text, 1)
        line.addWidget(forget)

        controls = QHBoxLayout()
        controls.setSpacing(2)
        controls.addWidget(key)
        controls.addSpacing(6)
        controls.addWidget(self.name, 1)
        controls.addSpacing(4)
        for button in (self.auto_button, self.region_button, remove):
            controls.addWidget(button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(controls)
        layout.addWidget(self._region_line)
        self.update_state(drawing=False, automatic=False)

    def update_state(self, *, drawing: bool, automatic: bool) -> None:
        """Show the area and the part in automatic capture as they are now."""
        region = self.character.region
        self.region_button.setChecked(drawing)
        self.region_button.setIcon(icon("crop", self._colour if region else theme.MUTED))
        self.auto_button.setVisible(automatic)
        self.auto_button.setChecked(self.character.auto)
        self.auto_button.setIcon(
            icon("auto", self._colour if self.character.auto else theme.CONTROL_LINE)
        )
        self._region_line.setVisible(drawing or region is not None)
        self._forget.setVisible(region is not None)
        if region is not None:
            size = {"width": region.width, "height": region.height}
            show_text(self._region_text, "region.own_size", **size)
        else:
            show_text(self._region_text, "region.drawing")

    def _finish(self) -> None:
        if self.name.text() != self.character.name:
            self.renamed.emit(self.character, self.name.text())
        self.name.setText(self.character.name)


class CharacterPanel(QWidget):
    add_requested = Signal(str)
    rename_requested = Signal(object, str)
    hotkey_requested = Signal(object, str)
    remove_requested = Signal(object)
    capture_requested = Signal(object)
    capturing_changed = Signal(bool)
    undo_requested = Signal()
    mode_chosen = Signal(str)
    format_chosen = Signal(str)
    offset_changed = Signal(int)
    region_requested = Signal(object)
    region_removed = Signal(object)
    auto_chosen = Signal(object, bool)
    auto_mode_chosen = Signal(str)
    auto_interval_changed = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(PANEL_WIDTH)
        self._buttons: dict[str, CharacterButton] = {}
        self._rows_by_folder: dict[str, CharacterRow] = {}
        self._drawing: Character | None = None
        self._has_video = False
        self._automatic = False

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_editor())
        self.pages.addWidget(self._build_capture())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(16)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self._build_settings())

    # --- construction -------------------------------------------------------

    def _build_editor(self) -> QWidget:
        page = QWidget()
        self.new_name = QLineEdit()
        show_text(self.new_name, "characters.name", "setPlaceholderText")
        show_text(self.new_name, "characters.new_name", "setAccessibleName")
        self.new_name.setMaxLength(100)
        self.new_name.setMinimumHeight(36)
        self.new_name.returnPressed.connect(self._add)
        add = push_button("characters.add")
        add.setMinimumHeight(36)
        add.clicked.connect(self._add)
        entry = QHBoxLayout()
        entry.setSpacing(8)
        entry.addWidget(self.new_name, 1)
        entry.addWidget(add)

        self._rows, scroll = _scrolling_column()
        self.start_button = push_button("characters.start", "primary")
        self.start_button.clicked.connect(lambda: self.set_capturing(True))
        self._hint = label("", "muted")
        self._hint.setWordWrap(True)
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(label("characters.title", "title"))
        layout.addLayout(entry)
        layout.addWidget(scroll, 1)
        layout.addWidget(self._hint)
        layout.addWidget(self.start_button)
        return page

    def _build_capture(self) -> QWidget:
        page = QWidget()
        edit = push_button("characters.edit", "quiet", "edit")
        edit.clicked.connect(lambda: self.set_capturing(False))
        header = QHBoxLayout()
        header.addWidget(label("capture.title", "title"))
        header.addStretch(1)
        header.addWidget(edit)

        self._captures, scroll = _scrolling_column()
        self.status = ElidedLabel("muted")
        self.undo_button = push_button("capture.undo", "", "undo")
        show_text(self.undo_button, "capture.undo_hint", "setToolTip")
        self.undo_button.clicked.connect(self.undo_requested)
        self.undo_button.setEnabled(False)
        footer = QHBoxLayout()
        footer.setSpacing(12)
        footer.addWidget(self.status, 1)
        footer.addWidget(self.undo_button)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(header)
        layout.addWidget(scroll, 1)
        layout.addLayout(footer)
        return page

    def _build_settings(self) -> QWidget:
        box = QWidget()
        self.mode = Segments(
            (("full", "settings.full"), ("region", "settings.region")), "settings.area_name"
        )
        self.mode.chosen.connect(self.mode_chosen)
        self.format = Segments([(item, "") for item in FORMATS], "settings.format_name")
        for item in FORMATS:
            self.format.button(item).setText(item.upper())
        self.format.chosen.connect(self.format_chosen)
        self.offset = Stepper(-MAX_OFFSET_MS, MAX_OFFSET_MS, 50, " ms", "settings.offset_name")
        show_text(self.offset, "settings.offset_hint", "setToolTip")
        self.offset.changed.connect(self.offset_changed)
        self.auto = Segments(
            (("off", "auto.off"), ("frame", "auto.frame"), ("interval", "auto.interval")),
            "auto.name",
            compact=True,
        )
        show_text(self.auto, "auto.hint", "setToolTip")
        self.auto.chosen.connect(self.auto_mode_chosen)
        self.interval = Stepper(MIN_INTERVAL_MS, MAX_INTERVAL_MS, 100, " ms", "auto.interval_name")
        self.interval.changed.connect(self.auto_interval_changed)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for text, control in (
            ("settings.area", self.mode),
            ("settings.format", self.format),
            ("settings.offset", self.offset),
            ("auto.caption", self.auto),
            ("auto.every", self.interval),
        ):
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            caption = label(text, "setting")
            caption.setFixedWidth(74)
            row.addWidget(caption)
            row.addWidget(control, 1)
            layout.addWidget(line)
        self._interval_line = line
        return box

    # --- state --------------------------------------------------------------

    @property
    def is_capturing(self) -> bool:
        return self.pages.currentIndex() == 1

    def set_capturing(self, capturing: bool) -> None:
        if capturing and not self.start_button.isEnabled():
            return
        if capturing != self.is_capturing:
            self.pages.setCurrentIndex(int(capturing))
            self.capturing_changed.emit(capturing)

    def set_characters(self, characters: list[Character]) -> None:
        """Rebuild both pages. Counts and images are set by the caller afterwards."""
        _clear(self._rows)
        _clear(self._captures)
        self._buttons = {}
        self._rows_by_folder = {}
        for character in characters:
            row = CharacterRow(character)
            row.renamed.connect(self.rename_requested)
            row.hotkey_chosen.connect(self.hotkey_requested)
            row.removed.connect(self.remove_requested)
            row.region_requested.connect(self.region_requested)
            row.region_removed.connect(self.region_removed)
            row.auto_chosen.connect(self.auto_chosen)
            self._rows.addWidget(row)
            self._rows_by_folder[character.folder] = row
            button = CharacterButton(character)
            button.pressed.connect(
                lambda character=character: self.capture_requested.emit(character)
            )
            self._captures.addWidget(button)
            self._buttons[character.folder] = button
        self._update_start()
        self.update_characters(self._drawing)

    def update_characters(self, drawing: Character | None) -> None:
        """Show changed areas and automatic capture without rebuilding the rows."""
        self._drawing = drawing
        for row in self._rows_by_folder.values():
            row.update_state(drawing=row.character is drawing, automatic=self._automatic)
        for button in self._buttons.values():
            button.set_automatic(self._automatic and button.character.auto)

    def row(self, folder: str) -> CharacterRow | None:
        return self._rows_by_folder.get(folder)

    def button(self, folder: str) -> CharacterButton | None:
        return self._buttons.get(folder)

    def set_has_video(self, has_video: bool) -> None:
        self._has_video = has_video
        self._update_start()

    def set_settings(self, settings: CaptureSettings) -> None:
        self.mode.set_value(settings.mode)
        self.format.set_value(settings.format)
        self.offset.set_value(settings.offset_ms)
        self.auto.set_value(settings.auto)
        self.interval.set_value(settings.auto_interval_ms)
        self._interval_line.setVisible(settings.auto == "interval")
        self._automatic = settings.auto != "off"
        self.update_characters(self._drawing)

    def _update_start(self) -> None:
        if not self._buttons:
            hint = "characters.need_one"
        elif not self._has_video:
            hint = "characters.need_video"
        else:
            hint = ""
        if hint:
            show_text(self._hint, hint)
        self._hint.setVisible(bool(hint))
        self.start_button.setEnabled(not hint)

    def _add(self) -> None:
        self.add_requested.emit(self.new_name.text())


def _scrolling_column() -> tuple[QVBoxLayout, QScrollArea]:
    content = QWidget()
    outer = QVBoxLayout(content)
    outer.setContentsMargins(0, 0, 0, 0)
    column = QVBoxLayout()
    column.setSpacing(8)
    outer.addLayout(column)
    outer.addStretch(1)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    scroll.setWidget(content)
    return column, scroll


def _clear(column: QVBoxLayout) -> None:
    while (item := column.takeAt(0)) is not None:
        widget = item.widget()
        if widget is not None:
            # The widget may be the sender of the signal being handled.
            widget.hide()
            widget.deleteLater()
