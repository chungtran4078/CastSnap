"""The footer: what it says and where its links go."""

from pathlib import Path

import pytest
from PySide6.QtGui import QDesktopServices

from castsnap import __version__
from castsnap.ui.footer import DONATE_URL, GITHUB_URL
from castsnap.ui.language import change_language
from castsnap.ui.main_window import MainWindow


@pytest.fixture
def opened(monkeypatch) -> list[str]:
    """Collect the links instead of starting a browser."""
    urls: list[str] = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", lambda url: urls.append(url.toString()) or True
    )
    return urls


def test_footer_is_on_every_page(window: MainWindow, root: Path) -> None:
    assert window.footer.about.text() == f"© chungtran4078  ·  {__version__}"
    assert window.footer.isVisible()
    window.open_project(root)
    assert window.footer.isVisible()


def test_links_open_in_the_browser(window: MainWindow, opened: list[str]) -> None:
    window.footer.github_button.click()
    window.footer.donate_button.click()
    assert opened == [GITHUB_URL, DONATE_URL]


def test_a_link_that_does_not_open_is_reported(window: MainWindow, monkeypatch) -> None:
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: False)
    window.footer.donate_button.click()
    assert window.toast.isVisible()
    assert DONATE_URL in window.toast.text()


def test_footer_follows_the_language(window: MainWindow) -> None:
    change_language("en")
    assert window.footer.donate_button.text() == "Buy me a coffee"
