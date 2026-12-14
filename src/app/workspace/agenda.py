"""Chat home agenda and the five-minute reminder banner (BU247).

Widgets only read the calendar cache and SQLite; fetching happens in the
calendar cache's background thread, so nothing here blocks the UI.
"""
from datetime import datetime
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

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


class AgendaRow(CalendarSessionActions):
    """One event: time, title and the action that fits it.

    Recorded → Open overview. Running → Start (or "Already recording" while
    another capture runs). Otherwise → Prepare."""

    def __init__(self, host, item: model.AgendaItem, zone, parent=None):
        self.item = item
        self.recording_label = QLabel('Already recording')
        super().__init__(host, occurrence_for(item), can_start=item.state == model.NOW, parent=parent)
        layout = self.layout()
        when = QLabel(f"{_clock(item.event.start, zone)}–{_clock(item.event.end, zone)}")
        when.setMinimumWidth(92)
        layout.insertWidget(0, when)
        self.recording_label.setStyleSheet('color: gray;')
        layout.addWidget(self.recording_label)
        self.start_button.setText('Start')
        self.start_button.setToolTip(f'Start recording “{item.event.title}”')
        if item.state == model.PAST:
            for label in (when, layout.itemAt(1).widget()):
                label.setStyleSheet('color: gray;')
        self.refresh()

    def refresh(self):
        if not hasattr(self, 'item'):
            return super().refresh()
        linked = self._linked_session()
        recorded = linked is not None and linked['status'] != Session.STATUS_PREPARED
        live = self.host._live_session_state()
        running = self.item.state == model.NOW and not recorded
        if recorded:
            self.prepare_button.setText('Open overview')
        else:
            self.prepare_button.setText('Open' if linked else 'Prepare')
        self.start_button.setVisible(running and live is None)
        self.recording_label.setVisible(running and live is not None)


class AgendaPanel(QWidget):
    """Compact today agenda with one "+ Next 7 days" toggle."""

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host
        self.expanded = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(2)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet('color: gray;')
        layout.addWidget(self.status_label)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(2)
        layout.addLayout(self.rows)
        self.toggle_button = QPushButton('+ Next 7 days')
        self.toggle_button.setFlat(True)
        self.toggle_button.clicked.connect(self._toggle)
        layout.addWidget(self.toggle_button, 0, Qt.AlignLeft)
        self.agenda: Optional[model.Agenda] = None

    def _toggle(self):
        self.expanded = not self.expanded
        self.host._refresh_chat_agenda(fetch=False)

    def days(self) -> int:
        return model.WEEK_DAYS if self.expanded else 1

    def row_widgets(self) -> List[AgendaRow]:
        found = []
        for i in range(self.rows.count()):
            widget = self.rows.itemAt(i).widget()
            if isinstance(widget, AgendaRow):
                found.append(widget)
        return found

    def set_agenda(self, agenda: model.Agenda, now: datetime):
        self.agenda = agenda
        while self.rows.count():
            widget = self.rows.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.toggle_button.setText('Show today only' if self.expanded else '+ Next 7 days')
        if agenda.state == model.STATE_OFF:
            self.status_label.setText('')
            self.toggle_button.hide()
            return
        if agenda.state == model.STATE_DISCONNECTED:
            self.status_label.setText(
                'Connect Google Calendar in Settings → Calendar to see your agenda here.')
            self.toggle_button.hide()
            return
        self.toggle_button.show()
        messages = []
        if agenda.error:
            messages.append('Showing saved events: ' + agenda.error)
        for day in agenda.days:
            if self.expanded or day.items:
                header = QLabel(day.label)
                header.setStyleSheet('font-weight: 600;')
                self.rows.addWidget(header)
            for item in day.items:
                self.rows.addWidget(AgendaRow(self.host, item, now.tzinfo))
        if agenda.empty:
            messages.append('No events in the next 7 days.' if self.expanded
                            else 'Nothing on your calendar today.')
        self.status_label.setText(' '.join(messages))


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
