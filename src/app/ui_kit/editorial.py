"""Scoped controls for the editorial workspace."""
from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QBoxLayout

from .. import theme

_PATHS = {
    "expand": "M3 8V3h5M3 3l6 6m7-6h5v5m0-5-6 6M3 16v5h5m-5 0 6-6m7 6h5v-5m0 5-6-6",
    "back": "M20 12H4m0 0 6-6m-6 6 6 6",
    "document": "M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6m-6 4h6",
    "more": "M5 12h1m5.5 0h1m5.5 0h1",
    "sessions": "M4 5h16v14H4z M4 10h16m-11 0v9",
    "edit": "m4 15 11-11 5 5L9 20H4z M13 6l5 5",
    "sparkle": "M12 3c1.5 5 3 6.5 9 9-6 2.5-7.5 4-9 9-1.5-5-3-6.5-9-9 6-2.5 7.5-4 9-9z",
    "chat": "M4 5h16v12H9l-5 3z",
    "mic": "M9 4a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 11a7 7 0 0 0 14 0 M12 18v3",
}


def outline_icon(name, size=14, role="text"):
    source = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{_PATHS[name]}" fill="none" stroke="{theme.semantic(role)}" '
        'stroke-width="2.15" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    renderer = QSvgRenderer(source.encode())
    icon = QIcon()
    for ratio in (1, 2, 3):
        pixmap = QPixmap(size * ratio, size * ratio)
        pixmap.fill(Qt.transparent)
        with QPainter(pixmap) as painter:
            renderer.render(painter)
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap)
    return icon


def editorial_font(widget, scale=1.0):
    family = theme.font_family()
    points = widget.font().pointSizeF()
    if points <= 0:
        points = widget.font().pixelSize() * 72 / widget.logicalDpiY()
    selector = "QLabel" + (f"#{widget.objectName()}" if widget.objectName() else "")
    widget.setStyleSheet(widget.styleSheet() + (
        f'{selector} {{ font-family: "{family}"; font-size: {points * scale:.2f}pt;'
        ' font-weight: 700; }'
    ))


def editorial_action(button, glyph=None, *, segment=False, size=14):
    if glyph:
        button.setIcon(outline_icon(glyph, size))
        button.setIconSize(QSize(size, size))
    button.setMinimumSize(32, 34)
    token = theme.semantic
    button.setStyleSheet(f"""
        QPushButton {{
            background: transparent; color: {token('text')};
            border: 1px solid transparent; border-radius: 11px; padding: 3px 8px; font-size: 11pt;
        }}
        QPushButton:hover {{ background: {token('hover')}; }}
        QPushButton:pressed {{ background: {token('pressed')}; }}
        QPushButton:focus {{ border-color: {token('focus')}; }}
        QPushButton:disabled {{ color: {token('disabled_text')}; }}
        {f"QPushButton:checked {{ background: {token('canvas')}; font-weight: 600; }}" if segment else ""}
    """)


def quiet_action_qss(*selectors, primary=False):
    """Rounded workspace actions with a quiet idle state and a visible focus ring."""
    t = theme.semantic
    fill = t("workspace_primary") if primary else "transparent"
    text = t("workspace_on_primary") if primary else t("text")
    return theme.NATIVE_QSS + "".join(f"""
        {selector} {{ background: {fill}; color: {text}; border: 1px solid transparent;
            border-radius: 16px; padding: 4px 12px; min-height: 24px; font-size: 14px; }}
        {selector}:hover {{ background: {t('hover')}; color: {t('text')}; }}
        {selector}:pressed, {selector}:on {{ background: {t('pressed')}; color: {t('text')}; }}
        {selector}:checked {{ background: {t('workspace_chat_strip')};
            color: {t('workspace_accent')}; font-weight: 600; }}
        {selector}:focus {{ border-color: {t('focus')}; }}
        {selector}:disabled {{ background: transparent; color: {t('disabled_text')}; }}
    """ for selector in selectors)


class ResponsiveActionRow(QObject):
    """Put actions on separate lines when their actual labels need more room."""
    def __init__(self, owner, layout, actions):
        super().__init__(owner)
        self.layout = layout
        self.actions = actions
        owner.installEventFilter(self)

    def eventFilter(self, owner, event):
        if event.type() in (QEvent.Show, QEvent.Resize, QEvent.LayoutRequest):
            margins = self.layout.contentsMargins()
            widths = [max(action.minimumWidth(), action.sizeHint().width()) for action in self.actions if not action.isHidden()]
            needed = sum(widths) + max(0, len(widths) - 1) * self.layout.spacing()
            available = owner.width() - margins.left() - margins.right()
            direction = QBoxLayout.TopToBottom if needed > available else QBoxLayout.LeftToRight
            if self.layout.direction() != direction:
                self.layout.setDirection(direction)
        return False
