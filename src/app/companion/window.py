"""The companion window shell (BU223).

A narrow window that sits beside a call: Start/Stop and Home on top, the
view switcher at the top left of the panel, the session name large, small
chips, one view at a time in the body, and an "Ask anything" box at the
bottom (1-5 lines, with the answer-type arrow). Layout comes
from the owner's reference; colours, type and icons are Chronicle's pixel
style, through the theme's classic palette (see theme.py).

The shell knows nothing about recording: it talks to a CompanionBridge.
Views are found by name (views.VIEW_NAMES) and reached through
:meth:`CompanionWindow.view` / :meth:`CompanionWindow.show_view`.
"""
from __future__ import annotations

from ..theme import PALETTE as _C

import logging
from datetime import datetime
from typing import Dict, Optional

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QMessageBox, QPushButton, QSizePolicy, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

from .. import theme
from ..ui_kit import companion_qss, SemanticToolbar, IconButton
from ..pixel_theme import app_qss
from ..pixel_widgets import (PixelPanel, PixelResizeFrame, PixelTitleBar, enable_native_snap,
                             snap_overhang)
from .views import DEFAULT_VIEW, VIEW_NAMES, CompanionView, companion_icon, load_view_class

logger = logging.getLogger(__name__)

GEOMETRY_PREF = "companion_geometry"
ON_TOP_PREF = "companion_on_top"
STARTUP_WINDOW_PREF = "startup_window"
SESSION_START_WINDOW_PREF = "session_start_window"
IDLE_TITLE = "New session"
IDLE_HINT = "Press Start to record this meeting."
IDLE_DETAIL = "Notes, the transcript and chat about the session appear here while you record."

# Everything below uses the classic palette; theme.remap() repaints it for the
# active theme, so no colour here is theme-specific.
_QSS = f"""
QWidget#CompanionBackdrop {{ background: {_C.BLUE_750_A}; }}

QPushButton#CompanionStart {{
    color: {_C.AMBER_150_C};
    background: {_C.BLUE_600_A};
    border: 2px solid {_C.BLUE_500_A};
    border-radius: 7px;
    padding: 0px 12px 0px 8px;
    font-family: "Courier New";
    font-size: 14px;
    font-weight: 700;
}}
QPushButton#CompanionStart:hover {{ background: {_C.BLUE_550}; border-color: {_C.BLUE_450}; }}
QPushButton#CompanionStart:pressed {{ background: {_C.BLUE_700_B}; }}
QPushButton#CompanionStart[live="true"] {{
    color: {_C.RED_100_A};
    background: {_C.PURPLE_850};
    border: 2px solid {_C.RED_300};
}}
QPushButton#CompanionStart[live="true"]:hover {{ background: {_C.RED_650}; }}

QToolButton#CompanionTopButton {{
    background: transparent;
    border: 2px solid transparent;
    border-radius: 7px;
    padding: 3px;
}}
QToolButton#CompanionTopButton:hover {{ background: {_C.BLUE_600_A}; border-color: {_C.BLUE_500_A}; }}
QToolButton#CompanionTopButton:checked {{ background: {_C.BLUE_600_A}; border-color: {_C.AMBER_150_B}; }}

QLabel#CompanionDate {{
    color: {_C.BLUE_300};
    background: transparent;
    border: none;
    font-family: "Courier New";
    font-size: 13px;
    font-weight: 700;
}}
QLabel#CompanionTitle {{
    color: {_C.AMBER_150_C};
    background: transparent;
    border: none;
    font-family: "Courier New";
    font-size: 22px;
    font-weight: 700;
}}
QLineEdit#CompanionTitleEdit {{
    color: {_C.AMBER_150_C};
    background: {_C.BLUE_850_C};
    border: 2px solid {_C.BLUE_450};
    border-radius: 5px;
    padding: 1px 6px;
    font-family: "Courier New";
    font-size: 22px;
    font-weight: 700;
}}

QFrame#CompanionChip {{
    background: {_C.BLUE_850_C};
    border: 1px solid {_C.BLUE_600};
    border-radius: 5px;
}}
QLabel#CompanionChipText {{
    color: {_C.BLUE_150};
    background: transparent;
    border: none;
    font-family: "Courier New";
    font-size: 12px;
    font-weight: 700;
}}

QLabel#CompanionIdleHint {{
    color: {_C.AMBER_150_B};
    background: transparent;
    border: none;
    font-family: "Courier New";
    font-size: 16px;
    font-weight: 700;
}}
QLabel#CompanionIdleDetail {{
    color: {_C.BLUE_300};
    background: transparent;
    border: none;
    font-family: "Courier New";
    font-size: 13px;
}}

QFrame#CompanionSwitcher {{
    background: {_C.BLUE_850_C};
    border: 2px solid {_C.BLUE_600};
    border-radius: 9px;
}}
QToolButton#CompanionViewButton {{
    background: transparent;
    border: 2px solid transparent;
    border-radius: 6px;
    padding: 2px;
}}
QToolButton#CompanionViewButton:hover {{ background: {_C.BLUE_600_A}; }}
QToolButton#CompanionViewButton:checked {{ background: {_C.BLUE_600_A}; border-color: {_C.AMBER_150_B}; }}
QToolButton#CompanionViewButton:disabled {{ background: transparent; border-color: transparent; }}
QLabel#CompanionBadge {{
    color: {_C.BLUE_850_A};
    background: {_C.AMBER_150_B};
    border: none;
    border-radius: 6px;
    font-family: "Courier New";
    font-size: 10px;
    font-weight: 700;
    padding: 0px 3px;
}}

QFrame#CompanionAskBar {{
    background: {_C.AMBER_200};
    border: 2px solid {_C.BLUE_600};
    border-radius: 9px;
}}
QFrame#CompanionAskBar[idle="true"] {{
    background: {_C.BLUE_750_E};
    border-color: {_C.BLUE_650};
}}
QPlainTextEdit#CompanionAsk {{
    color: {_C.BLUE_850_A};
    background: transparent;
    border: none;
    padding: 0px 2px;
    font-family: "Courier New";
    font-size: 15px;
    font-weight: 700;
}}
QPlainTextEdit#CompanionAsk:disabled {{ color: {_C.BLUE_400}; }}
QToolButton#CompanionAnswerType {{
    color: {_C.BLUE_600_A};
    background: transparent;
    border: none;
    border-radius: 5px;
    font-size: 18px;
    font-weight: 700;
    padding: 0px;
}}
QToolButton#CompanionAnswerType:hover {{ background: {_C.AMBER_150_B}; }}
QToolButton#CompanionAnswerType:disabled {{ color: {_C.BLUE_550_A}; }}
QToolButton#CompanionAnswerType::menu-indicator {{ width: 0px; image: none; }}
"""


def format_session_date(started) -> str:
    """The date line under the title, e.g. "Sun 7 Dec 2026 · 13:55"."""
    started = started or datetime.now()
    return (f"{started.strftime('%a')} {started.day} {started.strftime('%b %Y')}"
            f" · {started.strftime('%H:%M')}")


def format_elapsed(seconds: float) -> str:
    """12:34 under an hour, 1:02:03 from then on."""
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _restyle(widget: QWidget, name: str, value) -> None:
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class _Chip(QFrame):
    """A small read-only meta chip: pixel icon + text."""

    def __init__(self, icon: str, parent=None):
        super().__init__(parent)
        self.setObjectName("CompanionChip")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(theme.px('sm', 6), theme.px('xs', 2), 8, theme.px('xs', 2))
        layout.setSpacing(theme.px('xs', 5))
        self.icon = QLabel()
        self.icon.setPixmap(companion_icon(icon).pixmap(14, 14))
        self.icon.setStyleSheet("background: transparent; border: none;")
        self.text = QLabel()
        self.text.setObjectName("CompanionChipText")
        layout.addWidget(self.icon)
        layout.addWidget(self.text)
        self.setFixedHeight(24)

    def set_text(self, text: str) -> None:
        self.text.setText(text)


class _Title(QStackedWidget):
    """The session name, large. A double-click while a session is live edits
    it in place; Enter saves, Esc or leaving the field cancels."""

    rename_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.label = QLabel(IDLE_TITLE)
        self.label.setObjectName("CompanionTitle")
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.NoTextInteraction)
        self.edit = QLineEdit()
        self.edit.setObjectName("CompanionTitleEdit")
        self.edit.setAccessibleName("Session name")
        self.edit.returnPressed.connect(self._commit)
        self.edit.installEventFilter(self)
        self.addWidget(self.label)
        self.addWidget(self.edit)
        self.editable = False
        self.label.installEventFilter(self)
        self.setFocusPolicy(Qt.StrongFocus)
        self.installEventFilter(self)
        self.setAccessibleName("Session title; press F2 to rename")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)

    def set_text(self, text: str, editable: bool) -> None:
        self.label.setText(text)
        self.editable = editable
        self.label.setToolTip("Double-click to rename this session" if editable else "")
        if not editable:
            self.cancel()

    def start_editing(self) -> None:
        if not self.editable:
            return
        self.edit.setText(self.label.text())
        self.setCurrentWidget(self.edit)
        self.edit.setFocus()
        self.edit.selectAll()

    def cancel(self) -> None:
        self.setCurrentWidget(self.label)

    def _commit(self):
        text = self.edit.text().strip()
        self.cancel()
        if text and text != self.label.text():
            self.rename_requested.emit(text)

    def eventFilter(self, obj, event):
        if obj is self and event.type() == QEvent.KeyPress and event.key() == Qt.Key_F2:
            self.start_editing()
            return True
        if obj is self.label and event.type() == QEvent.MouseButtonDblClick:
            self.start_editing()
            return True
        if obj is self.edit:
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self.cancel()
                return True
            if event.type() == QEvent.FocusOut and self.currentWidget() is self.edit:
                self.cancel()
        return False

    def sizeHint(self):  # noqa: N802 - Qt signature
        return self.currentWidget().sizeHint()

    def minimumSizeHint(self):  # noqa: N802
        return self.currentWidget().minimumSizeHint()


class _AskBox(QPlainTextEdit):
    """The "Ask anything" box: one line, growing with its text up to
    ``MAX_LINES`` and scrolling after that. Enter asks, Shift+Enter adds a line.
    Keeps QLineEdit's ``text``/``setText``/``returnPressed`` for the shell."""

    returnPressed = Signal()
    MAX_LINES = 5

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CompanionAsk")
        self.setTabChangesFocus(True)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(2)
        self.document().documentLayout().documentSizeChanged.connect(lambda _s: self._fit())
        self._fit()

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, text: str) -> None:  # noqa: N802 - QLineEdit's name
        self.setPlainText(text)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
            self.returnPressed.emit()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _line_height(self) -> int:
        return self.fontMetrics().lineSpacing()

    def visible_lines(self) -> int:
        """Lines the text takes when wrapped (the box shows at most MAX_LINES)."""
        lines, block = 0, self.document().begin()
        while block.isValid():
            layout = block.layout()
            lines += max(1, layout.lineCount() if layout is not None else 1)
            block = block.next()
        return max(1, lines)

    def _fit(self) -> None:
        lines = self.visible_lines()
        shown = min(lines, self.MAX_LINES)
        margins = self.contentsMargins()
        height = (shown * self._line_height() + 2 * int(self.document().documentMargin())
                  + margins.top() + margins.bottom() + 2)
        self.setFixedHeight(height)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded if lines > self.MAX_LINES else Qt.ScrollBarAlwaysOff)


class CompanionWindow(QWidget):
    """The companion shell. ``CompanionWindow(bridge)``; see the module and
    views.py docstrings for how views plug in."""

    question_submitted = Signal(str)

    DEFAULT_SIZE = QSize(420, 760)
    MIN_SIZE = QSize(340, 480)
    SCREEN_MARGIN = 12  # gap kept to the screen edge when docking

    closed = Signal()

    def __init__(self, bridge, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        theme.set_reduced_motion(bridge.get_pref("reduced_motion", False))
        self.setPalette(theme.app_palette())
        self.views: Dict[str, CompanionView] = {}
        self._buttons: Dict[str, QToolButton] = {}
        self._badges: Dict[str, QLabel] = {}
        self._current = DEFAULT_VIEW
        self._placed = False
        self._quiet_close = False
        self._retaining_session = False

        self.setWindowTitle("Chronicle")
        self.setProperty("pixelChrome", False)  # builds its own title bar
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setMinimumSize(self.MIN_SIZE)
        self.resize(self.DEFAULT_SIZE)
        self._apply_flags(bool(bridge.get_pref(ON_TOP_PREF, False)))
        self.setStyleSheet(companion_qss())

        self._build()
        self.question_submitted.connect(self._route_question)
        bridge.recording_state.connect(self._on_recording_state)
        bridge.sync()
        bridge.session_started.connect(self._on_session_started)
        bridge.session_stopped.connect(self._on_session_stopped)
        bridge.session_renamed.connect(self._on_session_renamed)

        info = bridge.session_info() if bridge.is_live() else None
        if info is not None:
            self._on_session_started(info["id"], info["name"])
        else:
            bridge.clear_stopped_session()
            self._show_idle()

    # -- public API (for views and the host) -------------------------------

    def view(self, name: str) -> Optional[CompanionView]:
        return self.views.get(name)

    def current_view_name(self) -> str:
        return self._current

    def show_view(self, name: str) -> bool:
        """Switch the body to view ``name``. While idle a view that needs a
        session is only remembered (shown once a session starts): False."""
        view = self.views.get(name)
        if view is None:
            return False
        self._current = name
        for key, button in self._buttons.items():
            button.setChecked(key == name)
        if view.needs_session and view.session_id is None:
            return False
        _restyle(self.content_toolbar, "view", name)
        self.content_heading.setText(view.title)
        self.body.setCurrentWidget(view)
        view.activated()
        return True

    def set_on_top(self, on_top: bool) -> None:
        """Keep the window above others (Settings and the pin both use this)."""
        on_top = bool(on_top)
        self.pin_button.setChecked(on_top)
        self._sync_pin_tooltip()
        if bool(self.windowFlags() & Qt.WindowStaysOnTopHint) == on_top:
            return
        visible = self.isVisible()
        self._apply_flags(on_top)
        if visible:
            self.show()  # changing flags hides a shown window

    def close_quietly(self) -> None:
        """Close without the keep-recording question (the app is quitting)."""
        self._quiet_close = True
        self.close()

    # -- building ------------------------------------------------------------

    def _apply_flags(self, on_top: bool) -> None:
        flags = Qt.Window | Qt.FramelessWindowHint
        if on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.backdrop = PixelResizeFrame(self)
        self.backdrop.setObjectName("CompanionBackdrop")
        self.backdrop.setAttribute(Qt.WA_StyledBackground, True)
        outer.addWidget(self.backdrop)
        grip = PixelResizeFrame.GRIP
        self._backdrop_layout = QVBoxLayout(self.backdrop)
        self._backdrop_layout.setContentsMargins(grip, 0, grip, grip)
        self._backdrop_layout.setSpacing(theme.px('xs', 2))

        self._backdrop_layout.addWidget(self._build_top_bar())

        panel = QFrame()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(theme.px('md', 18), 16, theme.px('md', 18), 16)
        layout.setSpacing(0)
        self.body = QStackedWidget()
        self.body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.body.addWidget(self._build_idle_page())
        self._build_views()
        layout.addLayout(self._build_switcher())
        layout.addSpacing(theme.px('md', 14))
        self.title = _Title()
        self.title.rename_requested.connect(self.bridge.rename_session)
        layout.addWidget(self.title)
        layout.addSpacing(4)
        self.date_label = QLabel("")
        self.date_label.setObjectName("CompanionDate")
        self.date_label.setToolTip("When this session started")
        layout.addWidget(self.date_label)
        layout.addSpacing(theme.px('sm', 10))
        layout.addLayout(self._build_chips())
        layout.addSpacing(16)
        self.content_toolbar = SemanticToolbar("Notes")
        self.content_toolbar.setProperty("view", DEFAULT_VIEW)
        self.content_heading = self.content_toolbar.heading
        toolbar_layout = self.content_toolbar.layout()
        self.session_status = QLabel("Ready to record")
        self.session_status.setObjectName("CompanionStatus")
        self.session_status.setAccessibleName("Session status")
        toolbar_layout.addWidget(self.session_status, 1, Qt.AlignRight)
        layout.addWidget(self.content_toolbar)
        layout.addWidget(self.body, 1)
        layout.addSpacing(theme.px('md', 14))
        layout.addLayout(self._build_bottom_bar())
        self._backdrop_layout.addWidget(panel, 1)

    def _build_top_bar(self) -> QWidget:
        bar = PixelTitleBar(self, "")
        bar.title_label.hide()
        bar.setFixedHeight(44)
        self.title_bar = bar
        row = bar.layout()
        row.setContentsMargins(4, 0, 0, 0)

        self.start_button = QPushButton()
        self.start_button.setObjectName("CompanionStart")
        self.start_button.setCursor(Qt.PointingHandCursor)
        self.start_button.setFixedHeight(32)
        self.start_button.setIconSize(QSize(16, 16))
        self.start_button.clicked.connect(self._on_start_stop)

        self.home_button = self._top_button("home", "Open the main Chronicle window")
        self.home_button.clicked.connect(self.bridge.open_main_window)

        self.pin_button = self._top_button("pin", "")
        self.pin_button.setCheckable(True)
        self.pin_button.setChecked(bool(self.windowFlags() & Qt.WindowStaysOnTopHint))
        self.pin_button.toggled.connect(self._on_pin_toggled)
        self._sync_pin_tooltip()

        row.insertWidget(0, self.start_button, 0, Qt.AlignVCenter)
        row.insertSpacing(1, theme.px('sm', 6))
        row.insertWidget(2, self.home_button, 0, Qt.AlignVCenter)
        # [start, spacing, home, (hidden title), stretch, min, max, close]
        row.insertWidget(row.indexOf(bar.min_button), self.pin_button, 0, Qt.AlignVCenter)
        row.insertSpacing(row.indexOf(bar.min_button), 4)
        return bar

    def _top_button(self, icon: str, tooltip: str) -> QToolButton:
        button = IconButton(tooltip, companion_icon(icon))
        button.setObjectName("CompanionTopButton")
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.StrongFocus)
        button.setFixedSize(34, 34)
        button.setIcon(companion_icon(icon))
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        return button

    def _build_chips(self):
        row = QHBoxLayout()
        row.setSpacing(theme.px('sm', 6))
        self.folder_chip = _Chip("folder")
        self.folder_chip.setToolTip("Folder of this session (change it in All Sessions)")
        self.folder_chip.hide()
        row.addWidget(self.folder_chip)
        row.addStretch(1)
        return row

    def _build_idle_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px('sm', 10))
        hint = QLabel(IDLE_HINT)
        hint.setObjectName("CompanionIdleHint")
        hint.setWordWrap(True)
        detail = QLabel(IDLE_DETAIL)
        detail.setObjectName("CompanionIdleDetail")
        detail.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(detail)
        layout.addStretch(1)
        self.idle_page = page
        return page

    def _build_views(self):
        for name in VIEW_NAMES:
            try:
                view = load_view_class(name)()
            except Exception:  # noqa: BLE001 - one broken view never blanks the window
                logger.exception("Could not build the companion %s view", name)
                continue
            self.views[name] = view
            self.body.addWidget(view)
            view.attach(self.bridge, self)
            view.unread_changed.connect(lambda count, n=name: self._set_badge(n, count))

    def _build_switcher(self):
        """The view switcher (Transcript, Notes, Chat), top left of the panel."""
        row = QHBoxLayout()
        row.setSpacing(0)
        switcher = QFrame()
        switcher.setObjectName("CompanionSwitcher")
        switcher.setFixedSize(110, 38)
        buttons = QHBoxLayout(switcher)
        # 3 x 34 px buttons + 2 gaps = the fixed 110 px switch (BU241).
        buttons.setContentsMargins(theme.px('none', 2), theme.px('none', 2), theme.px('none', 2), theme.px('none', 2))
        buttons.setSpacing(theme.px('xs', 2))
        for name, view in self.views.items():
            button = QToolButton()
            button.setObjectName("CompanionViewButton")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.StrongFocus)
            button.installEventFilter(self)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(34, 34)
            button.setIcon(companion_icon(view.icon))
            button.setIconSize(QSize(16, 16))
            button.setToolTip(view.title)
            button.setAccessibleName(view.title)
            button.clicked.connect(lambda _checked=False, n=name: self.show_view(n))
            badge = QLabel(button)
            badge.setObjectName("CompanionBadge")
            badge.setAlignment(Qt.AlignCenter)
            badge.hide()
            self._buttons[name] = button
            self._badges[name] = badge
            buttons.addWidget(button)
        self.switcher = switcher
        row.addWidget(switcher, 0)
        row.addStretch(1)
        return row

    def _build_bottom_bar(self):
        row = QHBoxLayout()
        row.setSpacing(8)

        ask_bar = QFrame()
        ask_bar.setObjectName("CompanionAskBar")
        ask_bar.setMinimumHeight(56)
        ask_bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        ask_layout = QHBoxLayout(ask_bar)
        ask_layout.setContentsMargins(4, theme.px('sm', 6), 8, theme.px('sm', 6))
        ask_layout.setSpacing(theme.px('xs', 2))
        self.add_document_button = QToolButton()
        self.add_document_button.setText("+")
        self.add_document_button.setObjectName("CompanionAddDocument")
        self.add_document_button.setFixedSize(34, 34)
        self.add_document_button.setStyleSheet(
            "QToolButton#CompanionAddDocument { min-width: 0; min-height: 0; padding: 0; }"
        )
        self.add_document_button.setAccessibleName("Add documents to this session")
        self.add_document_button.setCursor(Qt.PointingHandCursor)
        self.add_document_button.clicked.connect(lambda: self.bridge.add_documents(self))
        ask_layout.addWidget(self.add_document_button, 0, Qt.AlignVCenter)
        chat = self.views.get("chat")
        self.answer_type_button = getattr(chat, "type_button", None)
        if self.answer_type_button is not None:
            self.answer_type_button.setFixedSize(24, 26)
            ask_layout.addWidget(self.answer_type_button, 0, Qt.AlignBottom)
        self.ask_input = _AskBox()
        self.ask_input.setAccessibleName("Ask anything")
        self.ask_input.setToolTip("Ask about this session; the answer appears in Chat")
        palette = self.ask_input.palette()
        palette.setColor(QPalette.PlaceholderText, theme.qcolor(_C.BLUE_550_A))
        self.ask_input.setPalette(palette)
        self.ask_input.returnPressed.connect(self._submit_question)
        ask_layout.addWidget(self.ask_input, 1, Qt.AlignVCenter)
        self.ask_bar = ask_bar
        row.addWidget(ask_bar, 1)
        return row

    # -- session state -------------------------------------------------------

    def _on_session_started(self, session_id: int, name: str):
        if self._retaining_session:
            self._retaining_session = False
            self._current = DEFAULT_VIEW
            self.ask_input.clear()
            for view in self.views.values():
                view.clear()
        self.title.set_text(name, editable=True)
        self.setWindowTitle(name)
        self._refresh_chips()
        for view in self.views.values():
            view.set_session(session_id)
        self._set_live_controls(True)
        self.show_view(self._current if self._current in self.views else DEFAULT_VIEW)

    def _on_session_stopped(self, _session_id: int):
        if self.isVisible():
            self._retaining_session = True
            self.title.set_text(self.title.label.text(), editable=False)
            self._set_live_controls(False, has_session=True)
        else:
            self._clear_session()

    def _clear_session(self):
        self._retaining_session = False
        self.bridge.clear_stopped_session()
        self.ask_input.clear()
        for view in self.views.values():
            view.clear()
        self._current = DEFAULT_VIEW
        self._show_idle()

    def _on_session_renamed(self, _session_id: int, name: str):
        self.title.set_text(name, editable=True)
        self.setWindowTitle(name)

    def _on_recording_state(self, recording: bool, elapsed: float):
        if not self.bridge.is_live():
            return
        self.start_button.setText(format_elapsed(elapsed))
        self.start_button.setToolTip(
            "Stop recording" if recording else "Stop this session (it is paused)")

    def _show_idle(self):
        self.title.set_text(IDLE_TITLE, editable=False)
        self.setWindowTitle("Chronicle")
        self._refresh_chips()
        self._set_live_controls(False)
        self.body.setCurrentWidget(self.idle_page)
        for key, button in self._buttons.items():
            button.setChecked(key == self._current)

    def _set_live_controls(self, live: bool, *, has_session: bool = False):
        self.session_status.setText("Recording" if live else "Session ended" if has_session else "Ready to record")
        button = self.start_button
        _restyle(button, "live", live)
        if live:
            button.setIcon(companion_icon("stop", color=_C.RED_300))
            button.setAccessibleName("Stop recording")
            button.setToolTip("Stop recording")
        else:
            # BU278: Start is the companion's one primary action (teal pill).
            button.setIcon(companion_icon("play") if theme.is_pixel() else
                           companion_icon("play", fill=theme.semantic("workspace_on_primary")))
            button.setText("Start")
            button.setAccessibleName("Start recording")
            button.setToolTip("Start recording this meeting now")
        for name, view_button in self._buttons.items():
            view_button.setEnabled(live or has_session or not self.views[name].needs_session)
            view_button.setToolTip(self.views[name].title if view_button.isEnabled()
                                   else "Start a session to open " + self.views[name].title)
        can_ask = live or has_session
        self.add_document_button.setEnabled(can_ask)
        self.add_document_button.setToolTip(
            "Add documents to this session" if can_ask else "Start a session to add documents")
        self.ask_input.setEnabled(can_ask)
        if self.answer_type_button is not None:
            self.answer_type_button.setEnabled(can_ask)
        self.ask_input.setPlaceholderText("Ask anything" if can_ask else "Start a session to ask")
        _restyle(self.ask_bar, "idle", not can_ask)

    def _refresh_chips(self):
        info = self.bridge.session_info()
        started = info.get("started_at") if info else None
        self.date_label.setText(format_session_date(started) if info else "")
        self.date_label.setVisible(bool(info))
        folder = info.get("folder") if info else None
        self.folder_chip.set_text(folder or "")
        self.folder_chip.hide()  # Approved compact header has no folder/course chip.

    def refresh_session_details(self):
        """Refresh the date and folder chips after the start path files the session."""
        self._refresh_chips()

    # -- actions ---------------------------------------------------------------

    def _on_start_stop(self):
        if self.bridge.is_live():
            self.bridge.stop_session()
        else:
            self.bridge.start_session()

    def _on_pin_toggled(self, on_top: bool):
        self.bridge.set_pref(ON_TOP_PREF, bool(on_top))
        self.set_on_top(on_top)

    def _sync_pin_tooltip(self):
        tip = ("Unpin: let other windows cover the companion" if self.pin_button.isChecked()
               else "Pin: keep the companion above other windows")
        self.pin_button.setToolTip(tip)
        self.pin_button.setAccessibleName(tip)

    def _submit_question(self):
        text = self.ask_input.text().strip()
        if not text or not self.ask_input.isEnabled():
            return
        self.ask_input.clear()
        self.question_submitted.emit(text)

    def _route_question(self, text: str):
        chat = self.views.get("chat")
        if chat is None:
            return
        self.show_view("chat")
        chat.ask(text)

    def _set_badge(self, name: str, count: int):
        badge, button = self._badges.get(name), self._buttons.get(name)
        if badge is None:
            return
        view = self.views[name]
        badge.setText(str(count) if count < 10 else "9+")
        badge.adjustSize()
        badge.setMinimumWidth(12)
        badge.move(button.width() - badge.width() - 1, 1)
        badge.setVisible(count > 0)
        tip = f"{view.title} · {count} new" if count > 0 else view.title
        button.setToolTip(tip)
        button.setAccessibleName(tip)

    def eventFilter(self, obj, event):
        if obj in self._buttons.values() and event.type() == QEvent.KeyPress:
            names = list(self._buttons)
            if event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
                enabled = [n for n in names if self._buttons[n].isEnabled()]
                if enabled:
                    current = next(n for n in names if self._buttons[n] is obj)
                    step = -1 if event.key() == Qt.Key_Left else 1
                    index = (enabled.index(current) + step) % len(enabled)
                    if event.key() in (Qt.Key_Home, Qt.Key_End):
                        index = 0 if event.key() == Qt.Key_Home else -1
                    self.show_view(enabled[index])
                    self._buttons[enabled[index]].setFocus()
                return True
        return super().eventFilter(obj, event)

    # -- closing and geometry --------------------------------------------------

    def close_prompt(self):
        """The question asked when closing while recording: (box, keep, stop).
        Keep recording is the default and what Esc picks."""
        box = QMessageBox(self)
        box.setWindowTitle("Keep recording?")
        box.setText("Keep recording in the background?")
        box.setInformativeText(
            "The session keeps recording. Reopen the companion from Chronicle.")
        keep = box.addButton("Keep recording", QMessageBox.AcceptRole)
        stop = box.addButton("Stop and close", QMessageBox.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        return box, keep, stop

    def closeEvent(self, event):  # noqa: N802 - Qt signature
        if not self._quiet_close and self.bridge.is_live():
            box, _keep, stop = self.close_prompt()
            box.exec()
            if box.clickedButton() is stop:
                self.bridge.stop_session()
        quiet = self._quiet_close
        self._quiet_close = False
        self._save_geometry()
        super().closeEvent(event)
        if not quiet and event.isAccepted():
            if not self.bridge.is_live():
                self._clear_session()
            self.closed.emit()

    def showEvent(self, event):  # noqa: N802
        if not self._placed:
            self._placed = True
            self._place()
        super().showEvent(event)
        enable_native_snap(self)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._pad_snap_overhang()
        button = self._buttons.get("chat")
        if button is not None and self._badges["chat"].isVisible():
            badge = self._badges["chat"]
            badge.move(button.width() - badge.width() - 1, 1)

    def _pad_snap_overhang(self):
        o = snap_overhang(self)
        grip = PixelResizeFrame.GRIP
        self._backdrop_layout.setContentsMargins(
            grip + o.left(), o.top(), grip + o.right(), grip + o.bottom())

    def _place(self):
        """Last geometry if it still fits a screen, else docked right."""
        saved = self.bridge.get_pref(GEOMETRY_PREF)
        if isinstance(saved, (list, tuple)) and len(saved) == 4:
            try:
                rect = QRect(*(int(v) for v in saved))
            except (TypeError, ValueError):
                rect = QRect()
            if rect.width() >= self.MIN_SIZE.width() and any(
                    screen.availableGeometry().intersects(rect)
                    for screen in QApplication.screens()):
                self.setGeometry(rect)
                return
        self.setGeometry(self.docked_geometry())

    def docked_geometry(self) -> QRect:
        """~420x760 against the right edge of the screen, vertically centred."""
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return QRect(QPoint(0, 0), self.DEFAULT_SIZE)
        avail = screen.availableGeometry()
        width = min(self.DEFAULT_SIZE.width(), avail.width())
        height = min(self.DEFAULT_SIZE.height(), avail.height())
        x = avail.right() - width - self.SCREEN_MARGIN + 1
        y = avail.top() + max(0, (avail.height() - height) // 2)
        return QRect(max(avail.left(), x), y, width, height)

    def _save_geometry(self):
        if self.isMaximized() or self.isMinimized():
            return
        g = self.geometry()
        self.bridge.set_pref(GEOMETRY_PREF, [g.x(), g.y(), g.width(), g.height()])
