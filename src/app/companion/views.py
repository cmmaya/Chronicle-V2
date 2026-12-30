"""Companion views: the base class, the registry and the icon set (BU223).

The companion body shows one view at a time. Each view lives in its own
module, ``<name>_view.py`` in this package, and exports ``VIEW_CLASS``. The
shell builds them in :data:`VIEW_NAMES` order, so BU225 (transcript), BU226
(notes) and BU227 (chat) each replace one module and never touch the shell.

Writing a view
--------------
Subclass :class:`CompanionView` and set ``name``, ``title`` and ``icon``::

    class NotesView(CompanionView):
        name = "notes"            # registry key, also the module prefix
        title = "Notes"           # switcher tooltip
        icon = "notes"            # key of companion_icon()

        def attach(self, bridge, shell):
            super().attach(bridge, shell)           # sets self.bridge / self.shell
            bridge.transcript_record.connect(...)   # wire what you need

        def set_session(self, session_id):
            super().set_session(session_id)         # sets self.session_id
            ...                                     # load this session

        def clear(self):
            super().clear()                         # back to idle
            ...

Lifecycle: ``__init__(parent)`` -> ``attach(bridge, shell)`` once ->
``set_session(id)`` whenever a session starts (or is already live when the
companion opens) -> ``clear()`` when it stops. ``activated()`` runs each
time the view is shown. Never block in any of them: database reads are fine,
AI calls and file work go to a thread.

Reaching the rest of the companion
----------------------------------
- ``self.bridge``: the :class:`~src.app.companion.bridge.CompanionBridge`
  (session, transcript records, ``assistant_service``, ``db``, prefs).
- ``self.shell.view("chat")``: another view by name (None if missing).
- ``self.shell.show_view("transcript")``: switch the body to a view.
- ``self.shell.current_view_name()``: what is on screen.
- ``self.unread_changed.emit(n)``: the shell shows ``n`` as a badge on the
  view's switcher button (0 hides it).

Chat API (BU227 implements it; ``chat_view.py`` stubs it now)::

    chat.ask(text)                              # the shell's "Ask anything"
    chat.explain(quote, context_records)        # transcript "Explain"
    entry = chat.post_auto_answer(question, time_label)
    entry.append(delta); entry.finish(response); entry.fail(message)
    chat.unread_changed -> int

Design rule (owner): the companion stays simple. No pickers, tuning or
granular controls in a view; those belong to the main window and Settings.
"""
from __future__ import annotations

from ..theme import PALETTE as _C
import importlib
from typing import Optional

from PySide6.QtCore import QByteArray, QRectF, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from .. import theme
from ..pixel_theme import asset_path

VIEW_NAMES = ("notes", "transcript", "chat")
DEFAULT_VIEW = "notes"


class CompanionView(QWidget):
    """One page of the companion body. See the module docstring."""

    name = ""
    title = ""
    icon = ""
    # Disabled in the switcher (and never shown) while no session is live.
    needs_session = True

    unread_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bridge = None
        self.shell = None
        self.session_id: Optional[int] = None

    def attach(self, bridge, shell) -> None:
        """Called once, right after the shell builds the view."""
        self.bridge = bridge
        self.shell = shell

    def set_session(self, session_id: int) -> None:
        """The companion now follows ``session_id`` (recording or paused)."""
        self.session_id = session_id

    def clear(self) -> None:
        """The session ended: drop its content and show the empty state."""
        self.session_id = None

    def activated(self) -> None:
        """The view just became the visible one."""


def load_view_class(name: str):
    """``VIEW_CLASS`` of module ``<name>_view`` in this package."""
    module = importlib.import_module(f"{__package__}.{name}_view")
    return module.VIEW_CLASS


# -- icons -----------------------------------------------------------------
# Pixel icons on the 32px grid of assets/pixel/, drawn in the icon gold
# PALETTE.AMBER_150_A so the theme recolours them like the shipped ones. Those that the
# app already ships are loaded from assets (with their theme overrides).

_FILE_ICONS = {
    "notes": "icon_document.svg",
    "play": "icon_play.svg",
    "stop": "icon_stop.svg",
}

_SVG_HEAD = ('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" '
             'viewBox="0 0 32 32" fill="none" shape-rendering="crispEdges">')

_INLINE_ICONS = {
    "home": f'<path fill="{_C.AMBER_150_A}" fill-rule="evenodd" d="M14 5h4v2h2v2h2v2h2v2h2v4h-2v10H8V17H6v-4h2'
            'v-2h2V9h2V7h2V5zm0 14v8h4v-8h-4z"/>',
    "transcript": f'<rect x="5" y="7" width="4" height="3" fill="{_C.AMBER_150_A}"/>'
                  f'<rect x="11" y="7" width="16" height="3" fill="{_C.AMBER_150_A}"/>'
                  f'<rect x="5" y="14" width="4" height="3" fill="{_C.AMBER_150_A}"/>'
                  f'<rect x="11" y="14" width="12" height="3" fill="{_C.AMBER_150_A}"/>'
                  f'<rect x="5" y="21" width="4" height="3" fill="{_C.AMBER_150_A}"/>'
                  f'<rect x="11" y="21" width="15" height="3" fill="{_C.AMBER_150_A}"/>',
    "chat": f'<path fill="{_C.AMBER_150_A}" fill-rule="evenodd" d="M6 7h20v14H14v2h-2v2h-2v2H8v-6H6V7z'
            'm4 6v3h3v-3h-3zm5 0v3h3v-3h-3zm5 0v3h3v-3h-3z"/>',
    "pin": f'<path fill="{_C.AMBER_150_A}" d="M11 4h10v3h-2v7h2v2h2v3h-6v8h-2v-8H9v-3h2v-2h2V7h-2V4z"/>',
    "calendar": f'<path fill="{_C.AMBER_150_A}" fill-rule="evenodd" d="M6 8h20v18H6V8zm2 6v10h16V14H8z'
                'm2 2h4v4h-4v-4z"/>'
                f'<rect x="10" y="5" width="2" height="4" fill="{_C.AMBER_150_A}"/>'
                f'<rect x="20" y="5" width="2" height="4" fill="{_C.AMBER_150_A}"/>',
    "folder": f'<path fill="{_C.AMBER_150_A}" fill-rule="evenodd" d="M5 8h8v2h14v15H5V8zm2 6v9h18v-9H7z"/>',
}

_SOLID_ICONS = {
    "home": '<path d="M4 15 16 4l12 11v2h-4v11h-6v-9h-4v9H8V17H4z"/>',
    "pin": '<path d="M11 4h10v3h-2v7l5 5v2h-7v8h-2v-8H8v-2l5-5V7h-2z"/>',
    "notes": '<path d="M8 3h12l6 6v20H8z"/><path d="M12 13h10M12 18h10M12 23h7" fill="none" stroke="BACKGROUND" stroke-width="2"/>',
    "transcript": '<path d="M5 7h4v4H5zm7 0h15v4H12zM5 15h4v4H5zm7 0h15v4H12zM5 23h4v4H5zm7 0h15v4H12z"/>',
    "chat": '<path d="M4 5h24v18H14l-7 6v-6H4z"/>',
    "play": '<path d="m9 5 19 11L9 27z"/>',
    "stop": '<rect x="7" y="7" width="18" height="18" rx="2"/>',
}

_ICON_CACHE = {}


def _svg_pixmap(svg: str, filename: str) -> QPixmap:
    from PySide6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(QByteArray(theme.recolor_svg(filename, svg).encode("utf-8")))
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, 64, 64))
    painter.end()
    return pixmap


def _with_disabled(pixmap: QPixmap) -> QIcon:
    """An icon whose disabled state is the same drawing, faded."""
    faded = QPixmap(pixmap.size())
    faded.fill(Qt.transparent)
    painter = QPainter(faded)
    painter.setOpacity(1.0 if not theme.is_pixel() else 0.35)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    icon = QIcon(pixmap)
    icon.addPixmap(faded, QIcon.Disabled)
    return icon


def companion_icon(name: str, color: Optional[str] = None, *, fill: Optional[str] = None) -> QIcon:
    """The companion's icon ``name`` in the active theme.

    ``color`` (a classic palette colour such as ``"PALETTE.RED_300"``) repaints the
    icon gold. Unknown names give an empty icon.
    """
    key = (name, color, fill, theme.active())
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    if name in _SOLID_ICONS and not theme.is_pixel():
        body = _SOLID_ICONS[name].replace("BACKGROUND", theme.semantic("canvas"))
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" fill="'
               + (fill or (theme.hex(color) if color else theme.semantic("text"))) + '">' + body + '</svg>')
        pixmap = _svg_pixmap(svg, f"solid_{name}.svg")
    elif name in _FILE_ICONS and color is None:
        pixmap = QIcon(asset_path(_FILE_ICONS[name])).pixmap(64, 64)
    elif name in _FILE_ICONS:
        from ... import paths

        svg = paths.asset_path("pixel", _FILE_ICONS[name]).read_text(encoding="utf-8")
        pixmap = _svg_pixmap(svg.replace(_C.AMBER_150_A, color), _FILE_ICONS[name])
    elif name in _INLINE_ICONS:
        body = _INLINE_ICONS[name]
        if color is not None:
            body = body.replace(_C.AMBER_150_A, color)
        pixmap = _svg_pixmap(_SVG_HEAD + body + "</svg>", f"companion_{name}.svg")
    else:
        return QIcon()
    icon = _ICON_CACHE[key] = _with_disabled(pixmap)
    return icon


def placeholder_label(text: str):
    """A muted, wrapping line of text for a view's empty state."""
    from PySide6.QtWidgets import QLabel

    label = QLabel(text)
    label.setWordWrap(True)
    label.setObjectName("CompanionPlaceholder")
    label.setStyleSheet(
        f"QLabel#CompanionPlaceholder {{ color: {_C.BLUE_300}; background: transparent; border: none;"
        " font-family: 'Courier New'; font-size: 14px; }")
    return label
