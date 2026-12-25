"""Texts in the language of the user. Free of Qt, so that ``core`` can use it too."""

from __future__ import annotations

import json
from collections.abc import Iterable
from functools import cache
from pathlib import Path

LOCALES = Path(__file__).parent / "locales"
# Every language is listed under its own name, so anyone can find theirs.
LANGUAGES = {
    "en": "English",
    "vi": "Tiếng Việt",
    "ru": "Русский",
    "ja": "日本語",
    "zh": "简体中文",
}
DEFAULT = "en"

_current = DEFAULT


def current_language() -> str:
    return _current


def use_language(code: str) -> None:
    global _current
    if code not in LANGUAGES:
        raise ValueError(f"Unknown language: {code}")
    _current = code


def match_language(preferred: Iterable[str]) -> str:
    """Return the first supported language in a list such as ``["ja-JP", "en-US"]``."""
    for tag in preferred:
        code = tag.replace("_", "-").split("-")[0].lower()
        if code in LANGUAGES:
            return code
    return DEFAULT


@cache
def catalog(code: str) -> dict[str, str | dict[str, str]]:
    return json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))


def tr(key: str, /, **values: object) -> str:
    """Return the text for ``key``; ``count`` selects the plural form."""
    text = catalog(_current)[key]
    if isinstance(text, dict):
        text = text[_plural(_current, int(str(values["count"])))]
    return text.format(**values)


def _plural(code: str, count: int) -> str:
    if code != "ru":
        return "one" if count == 1 else "other"
    if count % 10 == 1 and count % 100 != 11:
        return "one"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "few"
    return "many"


def format_decimal(value: float) -> str:
    return f"{value:g}".replace(".", tr("decimal"))
