"""Change the language while the app is running.

Texts set with :func:`show_text` are remembered with their widget and set again after a
change. Anything that is painted or put together elsewhere listens to ``language.changed``.
"""

from __future__ import annotations

from dataclasses import dataclass
from weakref import WeakKeyDictionary

from PySide6.QtCore import QLocale, QObject, QSettings, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu
from shiboken6 import isValid

from castsnap.i18n import LANGUAGES, current_language, match_language, tr, use_language


class _Language(QObject):
    changed = Signal()


@dataclass(frozen=True, slots=True)
class _Text:
    key: str
    wrap: str
    values: dict[str, object]

    def __str__(self) -> str:
        return self.wrap.replace("{}", tr(self.key, **self.values))


language = _Language()
_shown: WeakKeyDictionary[QObject, dict[str, _Text]] = WeakKeyDictionary()


def show_text(
    owner: QObject, key: str, setter: str = "setText", wrap: str = "{}", **values: object
) -> None:
    """Call ``owner.setter`` with the text now and after every change of language."""
    text = _Text(key, wrap, values)
    _shown.setdefault(owner, {})[setter] = text
    getattr(owner, setter)(str(text))


def change_language(code: str) -> None:
    if code == current_language():
        return
    use_language(code)
    for owner, texts in list(_shown.items()):
        if isValid(owner):
            for setter, text in texts.items():
                getattr(owner, setter)(str(text))
    language.changed.emit()


def initial_language(settings: QSettings) -> str:
    stored = settings.value("language", "")
    if stored in LANGUAGES:
        return str(stored)
    # Earlier versions were Vietnamese only: do not switch their users to another language.
    if settings.contains("recent"):
        return "vi"
    return match_language(QLocale.system().uiLanguages())


class LanguageMenu(QObject):
    """One checkable entry per language, to be placed in any number of menus."""

    def __init__(self, settings: QSettings, parent: QObject) -> None:
        super().__init__(parent)
        self._settings = settings
        group = QActionGroup(self)
        self._actions: dict[str, QAction] = {}
        for code, name in LANGUAGES.items():
            action = QAction(name, self, checkable=True)
            action.setChecked(code == current_language())
            action.triggered.connect(lambda _=False, code=code: self._choose(code))
            group.addAction(action)
            self._actions[code] = action

    def fill(self, menu: QMenu) -> QMenu:
        menu.addActions(list(self._actions.values()))
        return menu

    def action(self, code: str) -> QAction:
        return self._actions[code]

    def _choose(self, code: str) -> None:
        self._settings.setValue("language", code)
        change_language(code)
