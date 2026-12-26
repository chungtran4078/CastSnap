"""Main window: connects the project, the player and the capture queue."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QTimer, QUrl, Slot
from PySide6.QtGui import (
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QStackedLayout,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from castsnap.auto_saver import Target
from castsnap.capture_queue import CaptureQueue
from castsnap.core.capture import capture_time
from castsnap.core.errors import CaptureError, CastSnapError, ProjectError
from castsnap.core.geometry import Region, Size, clamp_region
from castsnap.core.naming import format_timestamp, parse_capture_time
from castsnap.core.project import HOTKEYS, Character, Project
from castsnap.i18n import format_decimal, tr
from castsnap.ui import theme
from castsnap.ui.auto_capture import AutoCapture, AutoPlan
from castsnap.ui.character_panel import CharacterPanel
from castsnap.ui.footer import Footer
from castsnap.ui.icons import icon
from castsnap.ui.language import LanguageMenu, language, show_text
from castsnap.ui.player import Player
from castsnap.ui.timeline import Lane, Timeline
from castsnap.ui.video_view import Area, VideoView
from castsnap.ui.welcome import WelcomePage
from castsnap.ui.widgets import ElidedLabel, Toast, icon_button, label, name_button, push_button
from castsnap.workers import CaptureJob, CaptureResult, VideoInfo, VideoReader

VIDEO_FILTER = (
    "Video (*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.ts *.m2ts *.mts *.wmv *.flv *.mpg *.mpeg"
    " *.ogv *.3gp)"
)
RATES = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
SKIP_MS = 5000
SAVE_DELAY_MS = 500
POSITION_SAVE_MS = 10_000
MAX_RECENT = 5
MAX_THUMBNAILS = 200
# Saving that falls behind playback by this many seconds is worth mentioning.
SHOW_BEHIND_S = 2


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings) -> None:
        super().__init__()
        self._settings = settings
        self._project: Project | None = None
        self._video_size: Size | None = None
        self._region: Region | None = None
        self._lanes: dict[str, Lane] = {}
        self._recent_results: list[CaptureResult] = []
        self._drawing: Character | None = None
        self._auto_count = 0
        self._closing = False
        self._save_failed = False

        self.queue = CaptureQueue(self)
        self.reader = VideoReader(self)
        self.view = VideoView()
        self.player = Player(self.view, self.reader, self)
        self.auto = AutoCapture(self.player, self.view, self.queue, self._auto_plan, self)
        self.timeline = Timeline()
        self.panel = CharacterPanel()
        self.welcome = WelcomePage()

        self._save_timer = QTimer(self, singleShot=True, interval=SAVE_DELAY_MS)
        self._save_timer.timeout.connect(self._save)
        self._position_timer = QTimer(self, interval=POSITION_SAVE_MS)
        self._position_timer.timeout.connect(self._save)

        self.setWindowTitle("CastSnap")
        self.setAcceptDrops(True)
        self.setMinimumSize(900, 600)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.welcome)
        self.pages.addWidget(self._build_workspace())
        self.footer = Footer()
        central = QWidget()
        rows = QVBoxLayout(central)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        rows.addWidget(self.pages, 1)
        rows.addWidget(self.footer)
        self.setCentralWidget(central)
        self.toast = Toast(self.pages)
        self.languages = LanguageMenu(settings, self)
        self.welcome.language_button.setMenu(self.languages.fill(QMenu(self)))
        self._build_menus()
        self._build_shortcuts()
        self._connect()
        self.welcome.set_recent(self._recent_folders())
        # Otherwise Qt picks the language button, which then looks selected.
        self.welcome.setFocus()
        if not self.restoreGeometry(self._settings.value("geometry", b"")):
            self.resize(1280, 800)

    # --- construction -------------------------------------------------------

    def _build_workspace(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_top_bar())
        body = QHBoxLayout()
        body.setSpacing(0)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(self._build_stage(), 1)
        left.addWidget(self.timeline)
        left.addWidget(self._build_transport())
        body.addLayout(left, 1)
        body.addWidget(self.panel)
        layout.addLayout(body, 1)
        return page

    def _build_top_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("topBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.project_button = push_button("", "quiet", "folder")
        show_text(self.project_button, "project.open_other", "setToolTip")
        self.project_button.clicked.connect(self.choose_project)
        self.video_label = ElidedLabel("muted")
        self.auto_chip = label("", "chip")
        self.auto_chip.hide()
        open_video = push_button("video.open", "", "film")
        open_video.clicked.connect(self.choose_video)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 8, 20, 8)
        layout.setSpacing(10)
        layout.addWidget(self.project_button)
        layout.addWidget(self.video_label, 1)
        layout.addWidget(self.auto_chip)
        layout.addWidget(open_video)
        return bar

    def _build_stage(self) -> QWidget:
        stage = self.stage_area = QWidget()
        empty = QWidget()
        empty.setObjectName("empty")
        empty.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        empty.setStyleSheet(f"QWidget#empty {{ background: {theme.STAGE}; }}")
        self.empty_title = label("", "title")
        self.empty_text = label("", "muted")
        self.empty_text.setWordWrap(True)
        self.empty_text.setTextFormat(Qt.TextFormat.PlainText)
        self.empty_button = push_button("", "primary")
        self.empty_button.clicked.connect(self.choose_video)
        column = QVBoxLayout(empty)
        column.setContentsMargins(40, 40, 40, 40)
        column.setSpacing(12)
        column.addStretch(1)
        for widget in (self.empty_title, self.empty_text):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(widget)
        column.addSpacing(8)
        column.addWidget(self.empty_button, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addStretch(1)
        self.stage = QStackedLayout(stage)
        self.stage.addWidget(empty)
        self.stage.addWidget(self.view)
        return stage

    def _build_transport(self) -> QWidget:
        bar = QWidget()
        self.play_button = icon_button("play", "player.play", "Space")
        self.play_button.setIconSize(QSize(26, 26))
        self.back_button = icon_button("step-back", "player.back", ",")
        self.forward_button = icon_button("step-forward", "player.forward", ".")
        for button in (self.back_button, self.forward_button):
            button.setAutoRepeat(True)
        self.time_label = label("", "time")
        self.time_label.setFont(theme.timecode_font(17))
        self.time_label.setStyleSheet("font-size: 17px;")
        self.duration_label = label("", "muted")
        self.duration_label.setFont(theme.timecode_font(13))
        self.rate_button = QToolButton()
        self.rate_button.setProperty("role", "quiet")
        show_text(self.rate_button, "player.rate", "setToolTip", "{} ([ ])")
        self.rate_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.rate_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        rates = QMenu(self.rate_button)
        for rate in RATES:
            rates.addAction(_rate_text(rate)).triggered.connect(
                lambda _=False, rate=rate: self._set_rate(rate)
            )
        self.rate_button.setMenu(rates)
        self.mute_button = icon_button("volume", "player.mute", "M")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 0, 12, 12)
        layout.setSpacing(4)
        for widget in (self.play_button, self.back_button, self.forward_button):
            layout.addWidget(widget)
        layout.addSpacing(10)
        layout.addWidget(self.time_label)
        layout.addSpacing(6)
        layout.addWidget(self.duration_label)
        layout.addStretch(1)
        layout.addWidget(self.rate_button)
        layout.addWidget(self.mute_button)
        self._set_rate(1.0)
        self._show_position(0)
        self._show_duration(0)
        return bar

    def _build_menus(self) -> None:
        project = self.menuBar().addMenu("")
        show_text(project, "menu.project", "setTitle")
        open_project = project.addAction("", QKeySequence("Ctrl+Shift+O"), self.choose_project)
        show_text(open_project, "menu.open_project")
        self._video_action = project.addAction("", QKeySequence.StandardKey.Open, self.choose_video)
        show_text(self._video_action, "menu.open_video")
        project.addSeparator()
        self._reveal_action = project.addAction("", self._reveal_project)
        show_text(self._reveal_action, "menu.reveal")
        edit = self.menuBar().addMenu("")
        show_text(edit, "menu.edit", "setTitle")
        self._undo_action = edit.addAction("", QKeySequence.StandardKey.Undo, self._undo)
        show_text(self._undo_action, "menu.undo")
        languages = self.menuBar().addMenu("")
        show_text(languages, "language", "setTitle")
        self.languages.fill(languages)
        self._undo_action.setEnabled(False)
        self._video_action.setEnabled(False)
        self._reveal_action.setEnabled(False)

    @Slot()
    def _on_language_changed(self) -> None:
        # The texts that are put together here; all others were updated already.
        rates = self.rate_button.menu().actions()
        for action, rate in zip(rates, RATES, strict=True):
            action.setText(_rate_text(rate))
        self._set_rate(self.player.rate)
        self._refresh_characters()
        self._show_status()
        self._show_auto_chip()
        self.view.update()

    def _build_shortcuts(self) -> None:
        for keys, action, repeat in (
            ("Space", self.player.toggle, False),
            (",", lambda: self.player.step(-1), True),
            (".", lambda: self.player.step(1), True),
            ("Left", lambda: self.player.skip(-SKIP_MS), True),
            ("Right", lambda: self.player.skip(SKIP_MS), True),
            ("[", lambda: self._change_rate(-1), False),
            ("]", lambda: self._change_rate(1), False),
            ("M", self._toggle_mute, False),
            ("Esc", self._stop_drawing, False),
            *((key, lambda key=key: self._capture_by_key(key), False) for key in HOTKEYS),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setAutoRepeat(repeat)
            shortcut.activated.connect(
                lambda keys=keys, action=action: self._run_shortcut(keys, action)
            )

    def _run_shortcut(self, keys: str, action: object) -> None:
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit | QAbstractSpinBox):
            return
        if keys == "Space" and isinstance(focused, QAbstractButton):
            focused.animateClick()
            return
        if self._project is not None:
            action()  # type: ignore[operator]

    def _connect(self) -> None:
        self.welcome.choose_requested.connect(self.choose_project)
        self.welcome.recent_chosen.connect(self.open_project)
        language.changed.connect(self._on_language_changed)
        self.footer.failed.connect(self._show_error)

        self.play_button.clicked.connect(self.player.toggle)
        self.back_button.clicked.connect(lambda: self.player.step(-1))
        self.forward_button.clicked.connect(lambda: self.player.step(1))
        self.mute_button.clicked.connect(self._toggle_mute)
        self.timeline.seek_requested.connect(self.player.seek)
        self.view.clicked.connect(self.player.toggle)
        self.view.region_edited.connect(self._on_region_edited)
        self.player.playing_changed.connect(self._on_playing_changed)
        self.player.position_changed.connect(self._show_position)
        self.player.duration_changed.connect(self._show_duration)
        self.player.failed.connect(self._show_error)
        self.reader.probed.connect(self._on_probed)
        self.reader.probe_failed.connect(self._on_probe_failed)

        panel = self.panel
        panel.add_requested.connect(self._add_character)
        panel.rename_requested.connect(self._rename_character)
        panel.hotkey_requested.connect(self._set_hotkey)
        panel.remove_requested.connect(self._remove_character)
        panel.capture_requested.connect(self.capture)
        panel.capturing_changed.connect(self._on_capturing_changed)
        panel.undo_requested.connect(self._undo)
        panel.mode_chosen.connect(self._set_mode)
        panel.format_chosen.connect(self._set_format)
        panel.offset_changed.connect(self._set_offset)
        panel.region_requested.connect(self._toggle_drawing)
        panel.region_removed.connect(self._remove_own_region)
        panel.auto_chosen.connect(self._set_takes_part)
        panel.auto_mode_chosen.connect(self._set_auto_mode)
        panel.auto_interval_changed.connect(self._set_auto_interval)
        self.auto.active_changed.connect(self._on_auto_active_changed)

        self.queue.saved.connect(self._on_saved)
        self.queue.skipped.connect(self._on_duplicate)
        self.queue.failed.connect(self._on_capture_failed)
        self.queue.undone.connect(self._on_undone)
        self.queue.undo_failed.connect(self._show_error)
        self.queue.run_failed.connect(self._on_run_failed)
        self.queue.run_undone.connect(self._on_run_undone)
        self.queue.run_reached.connect(self._show_status)
        self.queue.pending_changed.connect(self._on_pending_changed)

    # --- project ------------------------------------------------------------

    @Slot()
    def choose_project(self) -> None:
        start = str(self._project.root.parent if self._project else Path.home())
        folder = QFileDialog.getExistingDirectory(self, tr("welcome.choose"), start)
        if folder:
            self.open_project(Path(folder))

    @Slot(object)
    def open_project(self, root: Path) -> None:
        self._save()
        try:
            project = Project.open(root)
        except CastSnapError as error:
            self._show_error(str(error))
            return
        except OSError as error:
            self._show_error(tr("error.project_open", reason=error.strerror))
            return
        self.player.close()
        self.queue.forget_history()
        self._recent_results.clear()
        self._project = project
        self._drawing = None
        self._save_failed = False
        self._remember_project(project.root)
        self.panel.set_capturing(False)
        self.panel.set_settings(project.capture)
        self._show_auto_chip()
        self.panel.status.set_full_text("")
        self.project_button.setText(project.root.name.replace("&", "&&"))
        self.setWindowTitle(f"{project.root.name} – CastSnap")
        self._video_action.setEnabled(True)
        self._reveal_action.setEnabled(True)
        self.pages.setCurrentIndex(1)
        self.toast.set_anchor(self.stage_area)
        self._position_timer.start()

        video = project.video_path()
        if video is None:
            self._show_empty("video.none", "video.none_text", "video.open")
        elif not video.is_file():
            self._show_empty("video.missing", "video.missing_text", "video.locate", path=video)
        else:
            self._load_video(video)
        self._refresh_characters()
        self._update_undo()

    def _remember_project(self, root: Path) -> None:
        folders = [root, *(item for item in self._recent_folders() if item != root)]
        self._settings.setValue("recent", [str(item) for item in folders[:MAX_RECENT]])

    def _recent_folders(self) -> list[Path]:
        stored = self._settings.value("recent", [])
        # Qt stores a list with a single item as a plain string.
        items = [stored] if isinstance(stored, str) else list(stored or [])
        return [Path(item) for item in items if item and Path(item).is_dir()]

    @Slot()
    def _reveal_project(self) -> None:
        if self._project is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._project.root)))

    def _changed(self) -> None:
        self._save_timer.start()

    @Slot()
    def _save(self) -> None:
        self._save_timer.stop()
        project = self._project
        if project is None:
            return
        shown = self.view.shown_us
        if self.player.path is not None and shown is not None:
            project.video.last_position_ms = shown // 1000
        try:
            project.save()
        except ProjectError as error:
            # The position is saved regularly: report a lasting problem only once.
            if not self._save_failed:
                self._show_error(str(error))
            self._save_failed = True
        else:
            self._save_failed = False

    # --- video --------------------------------------------------------------

    @Slot()
    def choose_video(self) -> None:
        if self._project is None:
            return
        current = self._project.video_path()
        start = current.parent if current and current.parent.is_dir() else self._project.root
        every_file = tr("video.filter")
        videos = f"{VIDEO_FILTER};;{every_file} (*)"
        name, _ = QFileDialog.getOpenFileName(self, tr("video.open"), str(start), videos)
        if name:
            self.open_video(Path(name))

    def open_video(self, path: Path) -> None:
        if self._project is None:
            return
        self._save()
        self._project.set_video(path)
        self._load_video(path)
        self._refresh_characters()
        self._changed()

    def _load_video(self, path: Path) -> None:
        assert self._project is not None
        self._video_size = None
        self._region = None
        self._drawing = None
        self.view.set_areas(None)
        self.stage.setCurrentIndex(1)
        self.video_label.set_full_text(path.name)
        self.player.open(path, self._project.video.last_position_ms)
        self.view.set_video_size(None)
        self.reader.probe(path)
        self.panel.set_has_video(True)
        self._set_transport_enabled(True)

    def _show_empty(self, title: str, text: str, button: str, /, **values: object) -> None:
        self.player.close()
        self._video_size = None
        show_text(self.empty_title, title)
        show_text(self.empty_text, text, **values)
        show_text(self.empty_button, button)
        self.stage.setCurrentIndex(0)
        self.video_label.set_full_text("")
        self.panel.set_capturing(False)
        self.panel.set_has_video(False)
        self._set_transport_enabled(False)
        self._show_position(0)
        self._show_duration(0)

    def _set_transport_enabled(self, enabled: bool) -> None:
        for button in (self.play_button, self.back_button, self.forward_button):
            button.setEnabled(enabled)

    @Slot(object)
    def _on_probed(self, info: VideoInfo) -> None:
        if self._project is None or info.path != self.player.path:
            return
        self._video_size = info.size
        self.view.set_video_size(info.size)
        width, height = info.size
        self.video_label.set_full_text(f"{info.path.name}  ·  {width} × {height}")
        stored = self._project.capture.region
        self._region = clamp_region(stored, info.size) if stored else None
        self._show_areas()
        if stored and self._project.capture.mode == "region":
            if self._region is None:
                self.toast.show_message(tr("region.saved_outside", width=width, height=height))
            elif self._region != stored:
                self.toast.show_message(
                    tr(
                        "region.shrunk",
                        width=width,
                        height=height,
                        new_width=self._region.width,
                        new_height=self._region.height,
                    )
                )

    @Slot(object, str)
    def _on_probe_failed(self, path: Path, message: str) -> None:
        if path == self.player.path:
            self._show_empty("video.failed", "text", "video.other", text=message)

    @Slot(bool)
    def _on_playing_changed(self, playing: bool) -> None:
        self.play_button.setIcon(icon("pause" if playing else "play"))
        name_button(self.play_button, "player.pause" if playing else "player.play", "Space")
        if playing:
            self._auto_count = 0
        else:
            self._changed()

    @Slot(object)
    def _show_position(self, position_us: int) -> None:
        self.time_label.setText(format_timestamp(position_us, ":", "."))
        self.timeline.set_position(position_us)

    @Slot(int)
    def _show_duration(self, duration_ms: int) -> None:
        self.duration_label.setText("/ " + format_timestamp(duration_ms * 1000, ":", "."))
        self.timeline.set_duration(duration_ms)

    def _set_rate(self, rate: float) -> None:
        self.player.set_rate(rate)
        self.rate_button.setText(_rate_text(rate))
        self.rate_button.setAccessibleName(tr("player.rate_value", rate=_rate_text(rate)))

    def _change_rate(self, direction: int) -> None:
        index = RATES.index(self.player.rate) + direction
        self._set_rate(RATES[min(len(RATES) - 1, max(0, index))])

    @Slot()
    def _toggle_mute(self) -> None:
        muted = not self.player.is_muted
        self.player.set_muted(muted)
        self.mute_button.setIcon(icon("muted" if muted else "volume"))
        name_button(self.mute_button, "player.unmute" if muted else "player.mute", "M")

    # --- capture settings ---------------------------------------------------

    def _own_region(self, character: Character) -> Region | None:
        """Return the part of a character's own area that lies inside this video."""
        if character.region is None or self._video_size is None:
            return character.region
        return clamp_region(character.region, self._video_size)

    def _show_areas(self) -> None:
        project = self._project
        if project is None or self._video_size is None:
            self.view.set_areas(None)
            return
        areas = {
            character.folder: Area(
                self._own_region(character),
                character.name,
                theme.character_colour(character).name(),
            )
            for character in project.characters
            if character.region is not None or character is self._drawing
        }
        edited = None
        if self._drawing is not None:
            edited = areas.pop(self._drawing.folder)
        elif project.capture.mode == "region" and (
            # Nobody uses the common area once every character has one.
            not project.characters or any(item.region is None for item in project.characters)
        ):
            edited = Area(self._region)
        self.view.set_areas(edited, list(areas.values()))

    def _settings_changed(self) -> None:
        """Apply a changed setting everywhere, also to automatic capture under way."""
        assert self._project is not None
        self.panel.set_settings(self._project.capture)
        self.panel.update_characters(self._drawing)
        self._show_areas()
        self.auto.refresh()
        self._show_auto_chip()
        self._changed()

    @Slot(object)
    def _toggle_drawing(self, character: Character) -> None:
        self._drawing = None if self._drawing is character else character
        self._settings_changed()
        self.view.setFocus()

    @Slot()
    def _stop_drawing(self) -> None:
        if self._drawing is not None:
            self._drawing = None
            self._settings_changed()

    @Slot(object)
    def _remove_own_region(self, character: Character) -> None:
        character.region = None
        self._drawing = None
        self._settings_changed()

    @Slot(object, bool)
    def _set_takes_part(self, character: Character, takes_part: bool) -> None:
        character.auto = takes_part
        self._settings_changed()

    @Slot(str)
    def _set_auto_mode(self, mode: str) -> None:
        if self._project is not None:
            self._project.capture.auto = mode
            self._settings_changed()

    @Slot(int)
    def _set_auto_interval(self, interval_ms: int) -> None:
        if self._project is not None:
            self._project.capture.auto_interval_ms = interval_ms
            self._settings_changed()

    @Slot(str)
    def _set_mode(self, mode: str) -> None:
        if self._project is not None:
            self._project.capture.mode = mode
            self._settings_changed()

    @Slot(str)
    def _set_format(self, image_format: str) -> None:
        if self._project is not None:
            self._project.capture.format = image_format
            self._settings_changed()

    @Slot(int)
    def _set_offset(self, offset_ms: int) -> None:
        if self._project is not None:
            self._project.capture.offset_ms = offset_ms
            self._changed()

    @Slot(object)
    def _on_region_edited(self, region: Region) -> None:
        if self._project is None:
            return
        if self._drawing is not None:
            self._drawing.region = region
        else:
            self._region = self._project.capture.region = region
        self._settings_changed()

    # --- characters ---------------------------------------------------------

    @Slot(str)
    def _add_character(self, name: str) -> None:
        if self._project is None:
            return
        try:
            self._project.add_character(name)
        except ProjectError as error:
            self._show_error(str(error))
            return
        self.panel.new_name.clear()
        self._characters_changed()

    @Slot(object, str)
    def _rename_character(self, character: Character, name: str) -> None:
        if self._project is None:
            return
        # Images on disk, or on their way there, must keep belonging to the character.
        keep = self._project.folder_path(character).exists() or self.queue.pending > 0
        try:
            self._project.rename_character(character, name, keep_folder=keep)
        except ProjectError as error:
            self._show_error(str(error))
            return
        if keep:
            self.toast.show_message(
                tr("characters.renamed", name=character.name, folder=character.folder)
            )
        self._characters_changed()

    @Slot(object, str)
    def _set_hotkey(self, character: Character, hotkey: str) -> None:
        if self._project is not None:
            self._project.set_hotkey(character, hotkey)
            self._characters_changed()

    @Slot(object)
    def _remove_character(self, character: Character) -> None:
        if self._project is None:
            return
        self._project.remove_character(character)
        if self._drawing is character:
            self._drawing = None
        if self._project.folder_path(character).exists():
            self.toast.show_message(
                tr("characters.removed", name=character.name, folder=character.folder)
            )
        self._characters_changed()

    def _characters_changed(self) -> None:
        self._refresh_characters()
        self._settings_changed()

    def _refresh_characters(self) -> None:
        """Rebuild buttons, counts and timeline marks from the images on disk."""
        project = self._project
        if project is None:
            return
        self.panel.set_characters(project.characters)
        self._lanes = {}
        video = project.video_path()
        for character in project.characters:
            try:
                names = project.image_names(character)
            except ProjectError as error:
                self._show_error(str(error))
                names = []
            times = [parse_capture_time(name, video) for name in names] if video else []
            self._lanes[character.folder] = Lane(
                theme.character_colour(character), [time for time in times if time is not None]
            )
            button = self.panel.button(character.folder)
            assert button is not None
            button.set_count(len(names))
            self._show_thumbnail(character.folder)
        self.timeline.set_lanes(list(self._lanes.values()))

    # --- capture ------------------------------------------------------------

    @Slot(bool)
    def _on_capturing_changed(self, capturing: bool) -> None:
        # Otherwise Qt moves the focus to the next text field, which blocks the shortcuts.
        if capturing:
            self._stop_drawing()
            self.view.setFocus()
        else:
            self.panel.new_name.setFocus()

    def _capture_by_key(self, key: str) -> None:
        # Read the time before anything else; finding the button costs a moment.
        shown_us = self.view.shown_us
        if self._project is None or not self.panel.is_capturing:
            return
        for character in self._project.characters:
            if character.hotkey == key:
                button = self.panel.button(character.folder)
                if button is not None:
                    button.flash()
                self._capture_at(character, shown_us)

    @Slot(object)
    def capture(self, character: Character) -> None:
        self._capture_at(character, self.view.shown_us)

    def _capture_at(self, character: Character, shown_us: int | None) -> None:
        project, video = self._project, self.player.path
        if project is None or video is None or shown_us is None:
            self._show_error(tr("video.not_ready"))
            return
        # The offset makes up for reaction time. A paused frame was chosen deliberately.
        offset_ms = project.capture.offset_ms if self.player.is_playing else 0
        try:
            region = self._region_for(character)
        except CaptureError as error:
            self._show_error(str(error))
            return
        self.queue.submit(
            video,
            capture_time(shown_us, offset_ms),
            region,
            project.capture.format,
            project.folder_path(character),
        )

    def _region_for(self, character: Character) -> Region | None:
        """Return what to cut out for a character; ``None`` is the whole picture."""
        assert self._project is not None
        if character.region is not None:
            region = self._own_region(character)
            if region is None:
                raise CaptureError(tr("region.own_outside", name=character.name))
            return region
        if self._project.capture.mode == "region":
            if self._region is None:
                raise CaptureError(tr("region.missing"))
            return self._region
        return None

    # --- automatic capture --------------------------------------------------

    def _auto_plan(self) -> AutoPlan | None:
        """Say what to capture during playback; ``None`` when nothing should be."""
        project, video = self._project, self.player.path
        if project is None or video is None or project.capture.auto == "off":
            return None
        if self._drawing is not None or not project.characters:
            return None
        members = [character for character in project.characters if character.auto]
        if not members:
            self.toast.show_message(tr("auto.nobody"))
            return None
        targets = []
        for character in members:
            try:
                region = self._region_for(character)
            except CaptureError as error:
                self._show_error(str(error))
            else:
                targets.append(Target(project.folder_path(character), region))
        if not targets:
            return None
        interval_us = None
        if project.capture.auto == "interval":
            interval_us = project.capture.auto_interval_ms * 1000
        return AutoPlan(video, interval_us, project.capture.format, tuple(targets))

    @Slot(bool)
    def _on_auto_active_changed(self, active: bool) -> None:
        if active:
            # The counts and the undo button are on this page.
            self.panel.set_capturing(True)
        self._show_auto_chip()
        self._show_status()

    def _show_auto_chip(self) -> None:
        """Say in the top bar what automatic capture is doing."""
        capture = self._project.capture if self._project else None
        self.auto_chip.setVisible(capture is not None and capture.auto != "off")
        if capture is None:
            return
        active = self.auto.run is not None
        if active:
            show_text(self.auto_chip, "auto.running", wrap="●  {}")
        elif self._drawing is not None:
            show_text(self.auto_chip, "auto.drawing")
        elif capture.auto == "frame":
            show_text(self.auto_chip, "auto.ready_frame")
        else:
            show_text(self.auto_chip, "auto.ready_interval", time=f"{capture.auto_interval_ms} ms")
        self.auto_chip.setProperty("active", active)
        # A style sheet looks at properties only when it is applied again.
        self.auto_chip.style().unpolish(self.auto_chip)
        self.auto_chip.style().polish(self.auto_chip)

    @Slot(int, str)
    def _on_run_failed(self, run_id: int, message: str) -> None:
        if run_id == self.auto.run:
            self.player.pause()
        self._show_error(tr("auto.failed", message=message))

    @Slot(object, int)
    def _on_run_undone(self, results: list[CaptureResult], stuck: int) -> None:
        gone: dict[str, set[int]] = {}
        for result in results:
            folder = self._folder_in_project(result.job.folder)
            if folder is not None:
                gone.setdefault(folder, set()).add(result.time_us // 1000)
                button = self.panel.button(folder)
                if button is not None:
                    button.set_count(max(0, button.count - 1))
        run_ids = {result.job.id for result in results}
        self._recent_results = [item for item in self._recent_results if item.job.id not in run_ids]
        for folder, times_ms in gone.items():
            if self._is_current_video(results[0]):
                lane = self._lanes[folder]
                lane.times_us = [time for time in lane.times_us if time // 1000 not in times_ms]
            self._show_thumbnail(folder)
        self.timeline.redraw_marks()
        if stuck:
            self._show_error(tr("auto.undo_partly", count=stuck))
        elif results:
            self.toast.show_message(tr("auto.undone", count=len(results)))

    @Slot()
    def _undo(self) -> None:
        if self.auto.run is not None and self.queue.next_undo == self.auto.run:
            # Removing images while more arrive makes no sense.
            self.player.pause()
        self.queue.undo()

    def _folder_in_project(self, folder: Path) -> str | None:
        """Return the character folder, unless the image belongs to a closed project."""
        if self._project is None or folder.parent != self._project.root:
            return None
        return folder.name if folder.name in self._lanes else None

    @Slot(object)
    def _on_saved(self, result: CaptureResult) -> None:
        folder = self._folder_in_project(result.job.folder)
        if folder is None:
            return
        self._recent_results = [*self._recent_results, result][-MAX_THUMBNAILS:]
        if result.job.id == self.auto.run:
            self._auto_count += 1
        button = self.panel.button(folder)
        if button is not None:
            button.set_count(button.count + 1)
        if self._is_current_video(result):
            self.timeline.add_mark(self._lanes[folder], result.time_us)
        self._show_thumbnail(folder)

    @Slot(object)
    def _on_undone(self, result: CaptureResult) -> None:
        folder = self._folder_in_project(result.job.folder)
        self._recent_results = [
            item for item in self._recent_results if item.job.id != result.job.id
        ]
        if folder is None:
            return
        button = self.panel.button(folder)
        if button is not None:
            button.set_count(max(0, button.count - 1))
        times = self._lanes[folder].times_us
        # Marks read from file names are rounded to milliseconds.
        match = next((t for t in times if t // 1000 == result.time_us // 1000), None)
        if self._is_current_video(result) and match is not None:
            times.remove(match)
            self.timeline.redraw_marks()
        self._show_thumbnail(folder)
        self.toast.show_message(tr("capture.undone", name=result.path.name))

    def _is_current_video(self, result: CaptureResult) -> bool:
        return result.job.video == self.player.path

    def _show_thumbnail(self, folder: str) -> None:
        button = self.panel.button(folder)
        if button is not None:
            images = (
                item.thumbnail
                for item in reversed(self._recent_results)
                if item.job.folder.name == folder
            )
            button.set_thumbnail(next(images, QImage()))

    @Slot(object, object)
    def _on_duplicate(self, job: CaptureJob, path: Path) -> None:
        self.toast.show_message(tr("capture.duplicate", name=job.folder.name, file=path.name))

    @Slot(object, str)
    def _on_capture_failed(self, job: CaptureJob, message: str) -> None:
        self._show_error(tr("capture.failed", name=job.folder.name, message=message))

    @Slot(int)
    def _on_pending_changed(self, pending: int) -> None:
        self._update_undo()
        self._show_status()
        if self._closing and not pending:
            self.close()

    @Slot()
    def _show_status(self) -> None:
        singles = self.queue.pending - self.queue.unfinished_runs
        behind = self.queue.behind_us // 1_000_000
        if behind >= SHOW_BEHIND_S:
            self.panel.status.set_full_text(tr("auto.behind", seconds=behind))
        elif self.auto.run is not None:
            self.panel.status.set_full_text(tr("auto.count", count=self._auto_count))
        elif singles > 0:
            self.panel.status.set_full_text(tr("capture.saving", count=singles))
        elif self._recent_results:
            time = format_timestamp(self._recent_results[-1].time_us, ":", ".")
            self.panel.status.set_full_text(tr("capture.saved", time=time))
        else:
            self.panel.status.set_full_text("")

    def _update_undo(self) -> None:
        self.panel.undo_button.setEnabled(self.queue.can_undo)
        self._undo_action.setEnabled(self.queue.can_undo)

    # --- window -------------------------------------------------------------

    @Slot(str)
    def _show_error(self, message: str) -> None:
        self.toast.show_message(message, error=True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if not paths:
            return
        event.acceptProposedAction()
        if paths[0].is_dir():
            self.open_project(paths[0])
        elif self._project is not None:
            self.open_video(paths[0])
        else:
            self._show_error(tr("project.first"))

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.queue.pending:
            # Close once every requested image is on disk.
            if self._closing:
                self.queue.cancel_runs()
            self._closing = True
            self.player.pause()
            if self.queue.unfinished_runs:
                self.toast.show_message(tr("auto.closing"))
            else:
                self.toast.show_message(tr("capture.closing", count=self.queue.pending))
            event.ignore()
            return
        self._save()
        self._settings.setValue("geometry", self.saveGeometry())
        self._position_timer.stop()
        self.player.close()
        self._project = None
        self.queue.shut_down()
        self.reader.shut_down()
        event.accept()


def _rate_text(rate: float) -> str:
    return f"{format_decimal(rate)}×"
