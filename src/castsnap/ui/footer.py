"""The line below every page: copyright, version and links."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from castsnap import __version__
from castsnap.i18n import tr
from castsnap.ui.widgets import label, push_button

COPYRIGHT = "© chungtran4078"
GITHUB_URL = "https://github.com/chungtran4078/CastSnap"
DONATE_URL = "https://chungtran4078.github.io/donate"


class Footer(QWidget):
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("footer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.about = label("", "muted")
        self.about.setText(f"{COPYRIGHT}  ·  {__version__}")
        self.github_button = self._link("", GITHUB_URL)
        self.github_button.setText("GitHub")
        self.donate_button = self._link("footer.donate", DONATE_URL)
        layout = QHBoxLayout(self)
        # The links have 8 px of padding, so both texts end 20 px from the window's edge.
        layout.setContentsMargins(20, 5, 12, 5)
        layout.setSpacing(4)
        layout.addWidget(self.about)
        layout.addStretch(1)
        layout.addWidget(self.github_button)
        layout.addWidget(self.donate_button)

    def _link(self, key: str, url: str) -> QPushButton:
        button = push_button(key, "link")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(url)
        button.clicked.connect(lambda: self._open(url))
        return button

    def _open(self, url: str) -> None:
        if not QDesktopServices.openUrl(QUrl(url)):
            self.failed.emit(tr("error.link_open", url=url))
