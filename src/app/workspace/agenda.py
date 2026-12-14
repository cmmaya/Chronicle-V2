"""Chat home agenda cards (BU265) and the five-minute reminder banner (BU247).

Widgets only read the calendar cache and SQLite; fetching happens in the
calendar cache's background thread, so nothing here blocks the UI.
"""
from datetime import datetime, timedelta
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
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

    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self._full = text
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

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, max(10, self.width())))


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

    def __init__(self, host, item: model.AgendaItem, zone, today, *, card: bool, parent=None):
        super().__init__(parent)
        self.host = host
        self.item = item
        self.card = card
        self.occurrence = occurrence_for(item)
        self.db = host.session_manager.db
        self.setObjectName('AgendaCard' if card else 'AgendaRow')
        self.setAttribute(Qt.WA_Hover, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        title_text = item.event.title.strip() or 'Calendar event'
        self.setToolTip(title_text)
        self.when_label = QLabel(_when(item, zone, today) if card else _span(item, zone))
        self.title_label = ElidedLabel(title_text)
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
        layout.setContentsMargins(12, 9, 10, 9)
        layout.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.when_label)
        top.addStretch()
        top.addWidget(self.mark_label)
        layout.addLayout(top)
        layout.addWidget(self.title_label)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 2, 0, 0)
        bottom.addWidget(self.start_button)
        bottom.addWidget(self.recording_label)
        bottom.addStretch()
        layout.addLayout(bottom)
        layout.addStretch()
        self.setMinimumHeight(78)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def _row_layout(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 8, 5)
        layout.setSpacing(10)
        self.when_label.setFixedWidth(96)
        layout.addWidget(self.when_label)
        layout.addWidget(self.title_label, 1)
        layout.addWidget(self.recording_label)
        layout.addWidget(self.start_button)
        layout.addWidget(self.mark_label)

    def _style(self):
        tok = theme.semantic
        name = self.objectName()
        radius = 12 if self.card else 8
        border = tok('border') if self.card else 'transparent'
        muted = tok('secondary')
        self.setStyleSheet(theme.NATIVE_QSS + f"""
            QFrame#{name} {{ background: {tok('surface') if self.card else 'transparent'};
                border: 1px solid {border}; border-radius: {radius}px; }}
            QFrame#{name}:hover {{ background: {tok('hover')}; }}
            QFrame#{name}:focus {{ border: 1px solid {tok('focus')}; }}
            QLabel {{ background: transparent; border: none; color: {tok('text')}; }}
            QLabel#AgendaWhen {{ color: {muted}; font-size: 11px; }}
            QLabel#AgendaMark {{ color: {muted}; font-size: 11px; }}
            QLabel#AgendaMarkNow {{ color: {tok('success')}; font-size: 11px; font-weight: 600; }}
            QLabel#AgendaMuted {{ color: {muted}; font-size: 11px; }}
            QPushButton#AgendaStart {{ background: {tok('action')}; color: {tok('on_action')};
                border: none; border-radius: 10px; padding: 2px 10px; font-size: 11px; }}
        """)
        self.when_label.setObjectName('AgendaWhen')
        self.recording_label.setObjectName('AgendaMuted')
        if self.card:
            font = self.title_label.font()
            font.setWeight(QFont.DemiBold)
            self.title_label.setFont(font)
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
        self.mark_label.setObjectName('AgendaMarkNow' if mark == 'Now' else 'AgendaMark')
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
    def __init__(self, host, item, zone, today, parent=None):
        super().__init__(host, item, zone, today, card=True, parent=parent)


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
        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 6, 12, 4)
        outer.addStretch()
        self.body = QWidget()
        self.body.setMaximumWidth(getattr(host, '_center_control_max_width', 760))
        outer.addWidget(self.body, 100)
        outer.addStretch()
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.caption = QLabel('UP NEXT')
        layout.addWidget(self.caption)
        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self.cards = QHBoxLayout()
        self.cards.setSpacing(10)
        cards_row.addLayout(self.cards, 1)
        self.toggle_button = QToolButton()
        self.toggle_button.setObjectName('AgendaArrow')
        self.toggle_button.setFixedSize(32, 32)
        self.toggle_button.setCursor(Qt.PointingHandCursor)
        self.toggle_button.setToolTip('Show all upcoming events')
        self.toggle_button.clicked.connect(self._toggle)
        cards_row.addWidget(self.toggle_button, 0, Qt.AlignVCenter)
        layout.addLayout(cards_row)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        self.list_box = QWidget()
        self.rows = QVBoxLayout(self.list_box)
        self.rows.setContentsMargins(0, 4, 0, 0)
        self.rows.setSpacing(1)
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
                border: 1px solid {tok('border')}; border-radius: 16px; font-size: 14px; }}
            QToolButton#AgendaArrow:hover {{ background: {tok('hover')}; }}
            QToolButton#AgendaArrow:focus {{ border: 1px solid {tok('focus')}; }}
        """)
        self.toggle_button.setText('▴' if self.expanded else '▾')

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
        for item in upcoming:
            card = AgendaCard(self.host, item, zone, today)
            card.activated.connect(self._refresh_marks)
            self.cards.addWidget(card, 1)
        if not upcoming:
            messages.append('Nothing on your calendar this week.')
        for day in agenda.days:
            if not day.items:
                continue  # no empty day headers
            header = QLabel(day.label)
            header.setStyleSheet(theme.NATIVE_QSS + f'color: {theme.semantic("text")}; font-weight: 600;'
                                 ' background: transparent; padding-top: 6px;')
            self.rows.addWidget(header)
            for item in day.items:
                row = AgendaRow(self.host, item, zone, today)
                row.activated.connect(self._refresh_marks)
                self.rows.addWidget(row)
        self.status_label.setText(' '.join(messages))
        self.status_label.setVisible(bool(messages))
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
        self.setStyleSheet('QFrame#CalendarReminder { border: 1px solid #c9a227; border-radius: 8px; }')
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        row.addWidget(self.message, 1)
        self.open_button = QPushButton('Prepare')
        self.open_button.clicked.connect(self._open)
        row.addWidget(self.open_button)
        # BU201: jump to the most recent related session from the brief.
        self.last_button = QPushButton('Open last session')
        self.last_button.setToolTip('Open what happened last time with these people or in this folder.')
        self.last_button.clicked.connect(self._open_last)
        self.last_button.hide()
        row.addWidget(self.last_button)
        self.brief = None
        self.dismiss_button = QPushButton('Dismiss')
        self.dismiss_button.clicked.connect(self.dismiss)
        row.addWidget(self.dismiss_button)
        self.hide()

    def show_items(self, items: List[model.AgendaItem], now: datetime, brief=None):
        if not items:
            return
        self.item = items[0]
        self.brief = brief
        minutes = max(1, round((self.item.event.start - now).total_seconds() / 60))
        text = (f"“{self.item.event.title}” starts in {minutes} min "
                f"({_clock(self.item.event.start, now.tzinfo)}).")
        if len(items) > 1:
            text += f" {len(items) - 1} more event(s) start soon."
        if brief is not None:
            text += '\nLast time:\n' + '\n'.join(brief.lines())
        self.message.setText(text)
        self.last_button.setVisible(brief is not None)
        self.show()

    def _open(self):
        if self.item is None:
            return
        occurrence = occurrence_for(self.item)
        try:
            session_id = self.host.session_manager.db.prepare_calendar_session(
                *occurrence.identity, occurrence.name, occurrence.description)
            self.host._open_session_overview(session_id)
        except Exception as error:  # noqa: BLE001
            self.host._on_status_update(f'Could not open the calendar session: {error}', is_error=True)
        self.dismiss()

    def _open_last(self):
        if self.brief is not None:
            self.host._open_session_overview(self.brief.last_session_id)
        self.dismiss()

    def dismiss(self):
        self.item = None
        self.brief = None
        self.hide()
        self.dismissed.emit()
