import re
import string
from pathlib import Path

import pytest

import castsnap
from castsnap import i18n
from castsnap.i18n import LANGUAGES, catalog, match_language, tr, use_language

SOURCES = [path.read_text("utf-8") for path in Path(castsnap.__file__).parent.rglob("*.py")]


def forms(text: str | dict[str, str]) -> list[str]:
    return list(text.values()) if isinstance(text, dict) else [text]


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


@pytest.mark.parametrize("code", LANGUAGES)
def test_every_language_is_complete(code: str) -> None:
    reference = catalog("en")
    assert list(catalog(code)) == list(reference)
    for key, text in catalog(code).items():
        expected = fields(forms(reference[key])[0])
        for form in forms(text):
            assert form.strip() or key == "or"
            assert fields(form) == expected, key


def test_every_text_exists_and_is_used() -> None:
    known = set(catalog("en"))
    quoted = {
        match for source in SOURCES for match in re.findall(r'"([a-z_]+(?:\.[a-z_]+)*)"', source)
    }
    called = {
        match
        for source in SOURCES
        for match in re.findall(r'(?:\btr|show_text)\(\s*(?:[\w.]+,\s*)?"([\w.]+)"', source)
    }
    assert called - known == set()
    assert known - quoted == set()


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (1, "1 кадр"),
        (3, "3 кадра"),
        (5, "5 кадров"),
        (11, "11 кадров"),
        (21, "21 кадр"),
        (112, "112 кадров"),
    ],
)
def test_russian_plurals(count: int, expected: str) -> None:
    use_language("ru")
    assert tr("capture.count", count=count) == expected


def test_english_plurals() -> None:
    use_language("en")
    assert [tr("capture.count", count=count) for count in (1, 2)] == ["1 image", "2 images"]


@pytest.mark.parametrize(
    ("preferred", "expected"),
    [(["ja-JP", "en-US"], "ja"), (["fr-FR", "zh_Hans_CN"], "zh"), (["fr-FR"], "en"), ([], "en")],
)
def test_system_language(preferred: list[str], expected: str) -> None:
    assert match_language(preferred) == expected


def test_unknown_language_is_refused() -> None:
    with pytest.raises(ValueError, match="xx"):
        use_language("xx")
    assert i18n.current_language() == "vi"
