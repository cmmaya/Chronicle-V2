"""Chat home agenda cards (BU265) and the five-minute reminder banner (BU247).

Widgets only read the calendar cache and SQLite; fetching happens in the
calendar cache's background thread, so nothing here blocks the UI.
"""
from ..theme import PALETTE as _C
from datetime import datetime, timedelta
from typing import List, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QTransform
from PySide6.QtWidgets import QGraphicsDropShadowEffect
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from .. import theme

from ...calendar_sync import agenda as model
from ..session import Session
from .calendar_session import CalendarOccurrence, CalendarSessionActions


def occurrence_for(item: model.AgendaItem) -> CalendarOccurrence:
    return CalendarOccurrence(item.provider, item.account, item.occurrence_id,
                              item.event.title, _description(item))


def _description(item: model.AgendaItem) -> str:
    if not item.event.attendees:
        return ''
    return 'Attendees: ' + ', '.join(item.event.attendees)


def _clock(moment: datetime, zone) -> str:
    return moment.astimezone(zone).strftime('%H:%M')


# Up next cards take these colours in display order: blue, green, magenta, red.
# (light fill, dark-theme fill, accent used for the shadow)
CARD_COLORS = (
    (_C.SKY_100, _C.SKY_750, _C.SKY_550),
    (_C.GREEN_150_A, _C.GREEN_800, _C.GREEN_650),
    (_C.PURPLE_100, _C.PURPLE_800, _C.PURPLE_550),
    (_C.RED_100, _C.RED_750, _C.RED_500),
)


def card_color(index: int):
    light, dark, accent = CARD_COLORS[index % len(CARD_COLORS)]
    is_dark = QColor(theme.semantic('canvas')).lightness() < 128
    return (dark if is_dark else light), accent


def _when(item: model.AgendaItem, zone, today) -> str:
    """Card line: "Today 14:00", "Wed 08:00", "All day · Wed 16"."""
    start = item.event.start.astimezone(zone)
    day = start.date()
    if item.all_day:
        if day <= today:
            return 'All day · Today'
        return f"All day · {start:%a} {day.day}"
    if day <= today:
        label = 'Today'
    elif day == today + timedelta(days=1):
        label = 'Tomorrow'
    else:
        label = f"{start:%a}"
    return f"{label} {_clock(item.event.start, zone)}"


def _span(item: model.AgendaItem, zone) -> str:
    """List line: "14:00–15:00" or "All day"."""
    if item.all_day:
        return 'All day'
    return f"{_clock(item.event.start, zone)}–{_clock(item.event.end, zone)}"


class ElidedLabel(QLabel):
    """One line cut with "…"; the full text lives in the tooltip."""

    def __init__(self, text='', parent=None, lines: int = 1):
        super().__init__(parent)
        self._full = text
        self._lines = lines
        self.setTextFormat(Qt.PlainText)
        self.setMinimumWidth(10)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setToolTip(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event):  # noqa: N802 - Qt signature
        super().resizeEvent(event)
        self._elide()

    def sizeHint(self):  # noqa: N802 - Qt signature
        metrics = self.fontMetrics()
        return QSize(metrics.horizontalAdvance(' '.join(self._full.split())) + 4,
                     metrics.lineSpacing() * self._lines + 2)

    def minimumSizeHint(self):  # noqa: N802 - Qt signature
        return QSize(10, self.sizeHint().height())

    def changeEvent(self, event):  # noqa: N802 - Qt signature
        super().changeEvent(event)
        if event.type() == event.Type.FontChange:
            self.updateGeometry()
            self._elide()

    def _elide(self):
        metrics, width = self.fontMetrics(), max(10, self.width())
        text = ' '.join(self._full.split())
        if self._lines > 1 and metrics.horizontalAdvance(text) > width:
            # Fill the first line word by word; the rest is cut on the second.
            words, first = text.split(' '), ''
            while words and metrics.horizontalAdvance((first + ' ' + words[0]).strip()) <= width:
                first = (first + ' ' + words.pop(0)).strip()
            if first and words:
                rest = metrics.elidedText(' '.join(words), Qt.ElideRight, width)
                super().setText(first + '\n' + rest)
                return
        super().setText(metrics.elidedText(text, Qt.ElideRight, width))


class AgendaEvent(QFrame):
    """One clickable event (card or list row). Clicking anywhere, Enter or
    Space prepares a new event, or opens a prepared or recorded one. A
    running event that isn't recorded shows a small Start control, or
    "Already recording" while another capture runs."""

    activated = Signal()

    # Session logic shared with BU246's calendar rows.
    _linked_session = CalendarSessionActions._linked_session
    _prepare = CalendarSessionActions._prepare
    _open_or_prepare = CalendarSessionActions._open_or_prepare
    _start = CalendarSessionActions._start

    @property
    def db(self):
        # Looked up on use: cards are built before the session manager exists at startup.
        return self.host.session_manager.db

    def __init__(self, host, item: model.AgendaItem, zone, today, *, card: bool, parent=None,
                 index: int = 0):
        super().__init__(parent)
        self.index = index
        self.host = host
        self.item = item
        self.card = card
        self.occurrence = occurrence_for(item)
        self.setObjectName('AgendaCard' if card else 'AgendaRow')
        self.setAttribute(Qt.WA_Hover, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        title_text = item.event.title.strip() or 'Calendar event'
        self.setToolTip(title_text)
        self.when_label = ElidedLabel(_when(item, zone, today)) if card else QLabel(_span(item, zone))
        self.title_label = ElidedLabel(title_text, lines=2 if card else 1)
        self.mark_label = QLabel()
        self.start_button = QPushButton('Start')
        self.start_button.setObjectName('AgendaStart')
        self.start_button.setCursor(Qt.PointingHandCursor)
        self.start_button.setToolTip(f'Start recording “{title_text}”')
        self.start_button.clicked.connect(self._start)
        self.recording_label = QLabel('Already recording')
        for label in (self.when_label, self.title_label, self.mark_label, self.recording_label):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        if card:
            self._card_layout()
        else:
            self._row_layout()
        self._style()
        self.refresh()

    def _card_layout(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px('md', 18), theme.px('md', 14), 16, theme.px('md', 14))
        layout.setSpacing(theme.px('sm', 6))
        # Time on its own line, title on up to two, state and Start at the bottom.
        layout.addWidget(self.when_label)
        layout.addWidget(self.title_label)
        layout.addStretch()
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, theme.px('xs', 2), 0, 0)
        bottom.setSpacing(8)
        bottom.addWidget(self.mark_label)
        bottom.addWidget(self.start_button)
        bottom.addWidget(self.recording_label)
        bottom.addStretch()
        layout.addLayout(bottom)
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def _row_layout(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(theme.px('sm', 10), theme.px('sm', 6), 8, theme.px('sm', 6))
        layout.setSpacing(theme.px('sm', 10))
        self.setMinimumHeight(max(34, self.title_label.fontMetrics().lineSpacing() + 14))
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.when_label.setFixedWidth(96)
        # The title takes only its own width, so "Prepared" sits right after it.
        self.title_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        layout.addWidget(self.when_label)
        layout.addWidget(self.title_label)
        layout.addWidget(self.mark_label)
        layout.addWidget(self.recording_label)
        layout.addWidget(self.start_button)
        layout.addStretch(1)

    def _style(self):
        tok = theme.semantic
        name = self.objectName()
        radius = theme.RADIUS['sheet'] if self.card else theme.RADIUS['button']
        muted = tok('secondary')
        if self.card:
            fill, accent = card_color(self.index)
            shade = QColor(fill)
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(28)
            shadow.setOffset(0, 8)
            glow = QColor(accent)
            glow.setAlpha(70)
            shadow.setColor(glow)
            self.setGraphicsEffect(shadow)
            hover = (shade.lighter(118) if shade.lightness() < 128 else shade.darker(106)).name()
        else:
            fill, hover = 'transparent', tok('hover')
        self.setStyleSheet(theme.NATIVE_QSS + f"""
            QFrame#{name} {{ background: {fill};
                border: 1px solid transparent; border-radius: {radius}px; }}
            QFrame#{name}:hover {{ background: {hover}; }}
            QFrame#{name}:focus {{ border: 1px solid {tok('focus')}; }}
            QLabel {{ background: transparent; border: none; color: {tok('text')};
                font-size: 14px; letter-spacing: 0px; }}
            QLabel#AgendaWhen {{ color: {muted}; font-size: 12px; }}
            QLabel#AgendaMark {{ color: {muted}; font-size: 11px; }}
            QLabel#AgendaMarkNow, QLabel#AgendaMarkPrepared {{ color: {tok('success')}; font-size: 11px; font-weight: 600; }}
            QLabel#AgendaMuted {{ color: {muted}; font-size: 11px; }}
            QPushButton#AgendaStart {{ background: {tok('action')}; color: {tok('on_action')};
                border: none; border-radius: 10px; padding: 2px 10px; font-size: 11px; }}
        """)
        self.when_label.setObjectName('AgendaWhen')
        self.recording_label.setObjectName('AgendaMuted')
        if self.card:
            font = self.title_label.font()
            font.setWeight(QFont.DemiBold)
            font.setPointSizeF(font.pointSizeF() * 1.2)
            self.title_label.setFont(font)
            when = self.when_label.font()
            when.setPointSizeF(when.pointSizeF() * 1.1)
            self.when_label.setFont(when)
        elif self.item.state == model.PAST:
            self.title_label.setStyleSheet(f'color: {muted};')

    def state_mark(self) -> str:
        return self.mark_label.text()

    def refresh(self):
        linked = self._linked_session()
        recorded = linked is not None and linked['status'] != Session.STATUS_PREPARED
        running = self.item.state == model.NOW and not self.item.all_day and not recorded
        live = self.host._live_session_state()
        if recorded:
            mark = 'Recorded'
        elif running:
            mark = 'Now'
        elif linked is not None:
            mark = 'Prepared'
        else:
            mark = ''
        self.mark_label.setText(mark)
        self.mark_label.setObjectName({'Now': 'AgendaMarkNow', 'Prepared': 'AgendaMarkPrepared'}.get(mark, 'AgendaMark'))
        self.mark_label.style().unpolish(self.mark_label)
        self.mark_label.style().polish(self.mark_label)
        self.start_button.setVisible(running and live is None)
        self.recording_label.setVisible(running and live is not None)

    def activate(self):
        """Prepare (no duplicates, BU246) or open the event's session."""
        self._open_or_prepare()
        self.activated.emit()

    def mouseReleaseEvent(self, event):  # noqa: N802 - Qt signature
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activate()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802 - Qt signature
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.activate()
            event.accept()
            return
        super().keyPressEvent(event)


class AgendaCard(AgendaEvent):
    def __init__(self, host, item, zone, today, parent=None, index: int = 0):
        super().__init__(host, item, zone, today, card=True, parent=parent, index=index)


class AgendaRow(AgendaEvent):
    def __init__(self, host, item, zone, today, parent=None):
        super().__init__(host, item, zone, today, card=False, parent=parent)


def visible_card_count(width: int) -> int:
    """Responsive 4/3/2: drop cards instead of shrinking text."""
    if width >= 740:
        return 4
    if width >= 560:
        return 3
    return 2


class AgendaPanel(QWidget):
    """BU265: "UP NEXT" cards under the composer; a round arrow opens the
    full list of the next seven days. Uses the composer's width."""

    MAX_CARDS = 4

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host
        self.expanded = False
        self.agenda: Optional[model.Agenda] = None
        # Always as tall as its content: the open list must never be squeezed.
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(theme.px('md', 12), theme.px('sm', 6), theme.px('md', 12), 4)
        outer.addStretch()
        self.body = QWidget()
        # Wider than the composer so the cards have room to breathe.
        self.body.setMaximumWidth(max(1040, getattr(host, '_center_control_max_width', 760)))
        outer.addWidget(self.body, 100)
        outer.addStretch()
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.px('sm', 6))
        self.caption = QLabel('UP NEXT')
        layout.addWidget(self.caption)
        cards_row = QHBoxLayout()
        cards_row.setSpacing(16)
        self.cards = QHBoxLayout()
        self.cards.setContentsMargins(4, theme.px('sm', 6), 4, theme.px('md', 18))  # room for the shadows
        self.cards.setSpacing(16)
        cards_row.addLayout(self.cards, 1)
        self.toggle_button = QToolButton()
        self.toggle_button.setObjectName('AgendaArrow')
        self.toggle_button.setFixedSize(40, 40)
        self.toggle_button.setAccessibleName('Show all upcoming events')
        self.toggle_button.setCursor(Qt.PointingHandCursor)
        self.toggle_button.setToolTip('Show all upcoming events')
        self.toggle_button.clicked.connect(self._toggle)
        cards_row.addWidget(self.toggle_button, 0, Qt.AlignVCenter)
        layout.addLayout(cards_row)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.list_box = QWidget()
        self.list_box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.rows = QVBoxLayout(self.list_box)
        self.rows.setContentsMargins(0, 4, 0, 0)
        self.rows.setSpacing(theme.px('none', 1))
        layout.addWidget(self.list_box)
        self.list_box.hide()
        self._restyle()

    def _restyle(self):
        tok = theme.semantic
        self.caption.setStyleSheet(theme.NATIVE_QSS +
                                   f'color: {tok("secondary")}; font-size: 11px; font-weight: 600;'
                                   ' letter-spacing: 1px; background: transparent;')
        self.status_label.setStyleSheet(theme.NATIVE_QSS + f'color: {tok("secondary")}; background: transparent;')
        self.toggle_button.setStyleSheet(theme.NATIVE_QSS + f"""
            QToolButton#AgendaArrow {{ background: {tok('surface')}; color: {tok('text')};
                border: none; border-radius: 20px; padding: 0px; }}
            QToolButton#AgendaArrow:hover {{ background: {tok('hover')}; }}
            QToolButton#AgendaArrow:pressed {{ background: {tok('border')}; }}
            QToolButton#AgendaArrow:focus {{ border: 2px solid {tok('focus')}; }}
        """)
        # A soft round button with a thin chevron, like the cards' shadow.
        if self.toggle_button.graphicsEffect() is None:
            shadow = QGraphicsDropShadowEffect(self.toggle_button)
            shadow.setBlurRadius(18)
            shadow.setOffset(0, 4)
            shadow.setColor(QColor(0, 0, 0, 40))
            self.toggle_button.setGraphicsEffect(shadow)
        from . import semantic_icon
        icon = semantic_icon('icon_chevron_down_light.svg', 'text')
        if icon is None:
            self.toggle_button.setText('▴' if self.expanded else '▾')
        else:
            if self.expanded:
                icon = QIcon(icon.pixmap(48, 48).transformed(QTransform().rotate(180)))
            self.toggle_button.setIcon(icon)
            self.toggle_button.setIconSize(QSize(18, 18))
        tip = 'Hide the upcoming events list' if self.expanded else 'Show all upcoming events'
        self.toggle_button.setToolTip(tip)
        self.toggle_button.setAccessibleName(tip)

    def _toggle(self):
        self.expanded = not self.expanded
        self.host._refresh_chat_agenda(fetch=False)

    def days(self) -> int:
        return model.WEEK_DAYS

    def card_widgets(self) -> List[AgendaCard]:
        return [self.cards.itemAt(i).widget() for i in range(self.cards.count())
                if isinstance(self.cards.itemAt(i).widget(), AgendaCard)]

    def visible_cards(self) -> List[AgendaCard]:
        return [c for c in self.card_widgets() if not c.isHidden()]

    def row_widgets(self) -> List[AgendaRow]:
        return [self.rows.itemAt(i).widget() for i in range(self.rows.count())
                if isinstance(self.rows.itemAt(i).widget(), AgendaRow)]

    def day_headers(self) -> List[str]:
        return [self.rows.itemAt(i).widget().text() for i in range(self.rows.count())
                if type(self.rows.itemAt(i).widget()) is QLabel]

    @staticmethod
    def _clear(layout):
        while layout.count():
            widget = layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def set_agenda(self, agenda: model.Agenda, now: datetime):
        self.agenda = agenda
        self._clear(self.cards)
        self._clear(self.rows)
        self._restyle()
        connected = agenda.state == model.STATE_CONNECTED
        self.caption.setVisible(connected)
        self.toggle_button.setVisible(connected and not agenda.empty)
        self.list_box.setVisible(connected and self.expanded and not agenda.empty)
        if agenda.state == model.STATE_OFF:
            self.status_label.setText('')
            return
        if agenda.state == model.STATE_DISCONNECTED:
            self.status_label.setText(
                'Connect Google Calendar in Settings → Calendar to see your agenda here.')
            return
        zone, today = now.tzinfo, now.date()
        messages = []
        if agenda.error:
            messages.append('Showing saved events: ' + agenda.error)
        upcoming = model.next_items(agenda, self.MAX_CARDS)
        for index, item in enumerate(upcoming):
            card = AgendaCard(self.host, item, zone, today, index=index)
            card.activated.connect(self._refresh_marks)
            self.cards.addWidget(card, 1)
        if not upcoming:
            messages.append('Nothing on your calendar this week.')
        for day in agenda.days:
            if not day.items:
                continue  # no empty day headers
            header = QLabel(day.label)
            header.setStyleSheet(theme.NATIVE_QSS + f'color: {theme.semantic("text")}; font-weight: 600;'
                                 ' font-size: 14px; letter-spacing: 0px;'
                                 ' background: transparent;')
            header.setContentsMargins(0, theme.px('md', 12), 0, theme.px('xs', 2))
            header.ensurePolished()  # measure with the styled font
            # A firm height: without it a tight parent squeezes the headers into the rows.
            header.setFixedHeight(header.fontMetrics().lineSpacing() + 18)
            self.rows.addWidget(header)
            for item in day.items:
                row = AgendaRow(self.host, item, zone, today)
                row.activated.connect(self._refresh_marks)
                self.rows.addWidget(row)
        self.status_label.setText(' '.join(messages))
        self.status_label.setVisible(bool(messages))
        self.list_box.adjustSize()
        self.updateGeometry()
        self._fit_cards()

    def _refresh_marks(self):
        for widget in self.card_widgets() + self.row_widgets():
            widget.refresh()

    def _fit_cards(self):
        shown = visible_card_count(min(self.width() - 24, self.body.maximumWidth()))
        for index, card in enumerate(self.card_widgets()):
            card.setVisible(index < shown)

    def resizeEvent(self, event):  # noqa: N802 - Qt signature
        super().resizeEvent(event)
        self._fit_cards()


class ReminderBanner(QFrame):
    """Nonblocking strip at the top of the main window."""

    dismissed = Signal()

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host
        self.item: Optional[model.AgendaItem] = None
        self.setObjectName('CalendarReminder')
        self.setStyleSheet(f'QFrame#CalendarReminder {{ border: 1px solid {_C.AMBER_550}; border-radius: 8px; }}')
        row = QHBoxLayout(self)
        row.setContentsMargins(theme.px('sm', 10), 4, theme.px('sm', 6), 4)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        row.addWidget(self.message, 1)
        self.open_button = QPushButton('Prepare')
        self.open_button.clicked.connect(self._open)
        row.addWidget(self.open_button)
        self.undo_button = QPushButton('Undo')
        self.undo_button.clicked.connect(self._undo)
        self.undo_button.hide()
        row.addWidget(self.undo_button)
        self.dismiss_button = QPushButton('Dismiss')
        self.dismiss_button.clicked.connect(self.dismiss)
        row.addWidget(self.dismiss_button)
        self.hide()

    def show_items(self, items: List[model.AgendaItem], now: datetime, brief=None):
        if not items:
            return
        self.item = items[0]
        self.move = None
        self.open_button.show()
        self.undo_button.hide()
        self.suggestion = None
        minutes = max(1, round((self.item.event.start - now).total_seconds() / 60))
        text = (f"“{self.item.event.title}” starts in {minutes} min "
                f"({_clock(self.item.event.start, now.tzinfo)}).")
        if len(items) > 1:
            text += f" {len(items) - 1} more event(s) start soon."
        from .folder_suggest import suggest_calendar_folder

        db = self.host.session_manager.db
        if self.host._read_preferences().get(model.PREF_SUGGEST_FOLDER, True):
            self.suggestion = suggest_calendar_folder(db, occurrence_for(self.item), self.item.event.start)
        if self.suggestion is not None:
            text += f" Folder: {self.suggestion['name']} (suggested)"
        self.message.setText(text)
        if self._notify_desktop(text):
            self.hide()  # the OS notification is the reminder; a click runs Prepare
        else:
            self.show()

    def _notify_desktop(self, text: str) -> bool:
        """Show the reminder as an OS notification when Settings allow it and
        the system has a tray; otherwise the banner in the window is used."""
        notify = getattr(self.host, '_show_desktop_notification', None)
        if notify is None or not self.host._read_preferences().get(model.PREF_REMINDER_NOTIFY, True):
            return False
        return bool(notify('Upcoming event', f'{text}\nClick to prepare the session.',
                           on_click=self._open))

    def _open(self):
        if self.item is None:
            return
        from .calendar_session import prepare_occurrence

        occurrence = occurrence_for(self.item)
        folder = self.suggestion
        try:
            session_id, moved = prepare_occurrence(
                self.host.session_manager.db, occurrence, folder['id'] if folder else None,
            )
            self.host._open_session_overview(session_id)
        except Exception as error:  # noqa: BLE001
            self.host._on_status_update(f'Could not open the calendar session: {error}', is_error=True)
            return
        if moved:
            self.move = session_id, folder['id']
            self.message.setText(f"Moved to {folder['name']}")
            self.open_button.hide()
            self.undo_button.show()
            self.show()  # opened from a desktop notification, the banner was hidden
        else:
            self.dismiss()

    def _undo(self):
        if self.move is None:
            return
        session_id, folder_id = self.move
        try:
            undone = self.host.session_manager.db.undo_suggested_folder(session_id, folder_id)
        except Exception as error:  # noqa: BLE001
            self.host._on_status_update(f'Could not undo folder move: {error}', is_error=True)
            return
        if undone:
            self.host._open_session_overview(session_id)
        self.dismiss()

    def dismiss(self):
        self.item = None
        self.suggestion = None
        self.move = None
        self.hide()
        self.dismissed.emit()
