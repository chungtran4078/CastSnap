"""Line icons drawn from SVG paths, crisp at every screen scale."""

from __future__ import annotations

from functools import cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from castsnap.ui import theme

_FILLED = {
    "play": '<path d="M7 4.6v14.8a.9.9 0 0 0 1.4.75l11.2-7.4a.9.9 0 0 0 0-1.5L8.4 3.85A.9.9 0 0 0 7 4.6z"/>',  # noqa: E501
    "pause": '<rect x="6" y="4" width="4.2" height="16" rx="1.2"/><rect x="13.8" y="4" width="4.2" height="16" rx="1.2"/>',  # noqa: E501
}
_STROKED = {
    "step-back": '<path d="M15 6l-6 6 6 6"/><path d="M19 6v12" opacity=".55"/>',
    "step-forward": '<path d="M9 6l6 6-6 6"/><path d="M5 6v12" opacity=".55"/>',
    "volume": '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4.2 4.2 0 0 1 0 6"/><path d="M18 6.5a7.8 7.8 0 0 1 0 11"/>',  # noqa: E501
    "muted": '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>',
    "folder": '<path d="M3.5 6.5a1.5 1.5 0 0 1 1.5-1.5h4l2 2.5h8a1.5 1.5 0 0 1 1.5 1.5v8.500a1.500 1.500 0 0 1-1.500 1.500H5a1.500 1.500 0 0 1-1.500-1.500z"/>',  # noqa: E501
    "film": '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M8 5v14M16 5v14M3.500 9.700H8M3.500 14.300H8M16 9.700h4.500M16 14.300h4.500"/>',  # noqa: E501
    "plus": '<path d="M12 5.500v13M5.500 12h13"/>',
    "minus": '<path d="M6 12h12"/>',
    "remove": '<path d="M7 7l10 10M17 7L7 17"/>',
    "undo": '<path d="M8.500 5L4.500 9l4 4"/><path d="M5 9h9a5 5 0 0 1 0 10h-3"/>',
    "edit": '<path d="M5 19l.8-3.800L15.500 5.500a1.700 1.700 0 0 1 2.400 0l.6.6a1.700 1.700 0 0 1 0 2.400L8.800 18.200z"/>',  # noqa: E501
}


@cache
def icon(name: str, colour: str = theme.TEXT, size: int = 20) -> QIcon:
    if name in _FILLED:
        body = f'<g fill="{colour}">{_FILLED[name]}</g>'
    else:
        body = (
            f'<g fill="none" stroke="{colour}" stroke-width="1.8" stroke-linecap="round" '
            f'stroke-linejoin="round">{_STROKED[name]}</g>'
        )
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    result = QIcon()
    for scale in (1, 2, 3):
        pixmap = QPixmap(size * scale, size * scale)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(pixmap.rect()))
        painter.end()
        pixmap.setDevicePixelRatio(scale)
        result.addPixmap(pixmap)
    return result
