"""Scoped controls for the editorial workspace."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .. import theme

_PATHS = {
    "expand": "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",
    "sessions": "M4 5h16v14H4z M4 10h16m-11 0v9",
    "edit": "m4 15 11-11 5 5L9 20H4z M13 6l5 5",
    "chat": "M4 5h16v12H9l-5 3z",
}


def outline_icon(name):
    source = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{_PATHS[name]}" fill="none" stroke="{theme.semantic("text")}" '
        'stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    renderer = QSvgRenderer(source.encode())
    icon = QIcon()
    for ratio in (1, 2, 3):
        pixmap = QPixmap(14 * ratio, 14 * ratio)
        pixmap.fill(Qt.transparent)
        with QPainter(pixmap) as painter:
            renderer.render(painter)
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap)
    return icon


def editorial_font(widget, scale=1.0):
    families = QFontDatabase.families()
    family = next((name for name in ("Georgia", "Liberation Serif", "DejaVu Serif")
                   if name in families), "serif")
    points = widget.font().pointSizeF()
    if points <= 0:
        points = widget.font().pixelSize() * 72 / widget.logicalDpiY()
    selector = "QLabel" + (f"#{widget.objectName()}" if widget.objectName() else "")
    widget.setStyleSheet(widget.styleSheet() + (
        f'{selector} {{ font-family: "{family}"; font-size: {points * scale:.2f}pt;'
        ' font-weight: 700; }'
    ))


def editorial_action(button, glyph=None, *, segment=False):
    if glyph:
        button.setIcon(outline_icon(glyph))
        button.setIconSize(QSize(14, 14))
    button.setMinimumSize(32, 34)
    token = theme.semantic
    button.setStyleSheet(f"""
        QPushButton {{
            background: transparent; color: {token('text')};
            border: 1px solid transparent; border-radius: 11px; padding: 3px 8px;
        }}
        QPushButton:hover {{ background: {token('hover')}; }}
        QPushButton:pressed {{ background: {token('pressed')}; }}
        QPushButton:focus {{ border-color: {token('focus')}; }}
        QPushButton:disabled {{ color: {token('disabled_text')}; }}
        {f"QPushButton:checked {{ background: {token('canvas')}; font-weight: 600; }}" if segment else ""}
    """)
