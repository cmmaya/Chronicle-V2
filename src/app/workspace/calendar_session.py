"""Provider-independent session actions for a calendar occurrence."""
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from ..session import Session


@dataclass(frozen=True)
class CalendarOccurrence:
    """Providers supply a stable ID for each occurrence, including recurring ones."""

    provider: str
    account: str
    occurrence_id: str
    name: str
    description: str = ''

    @property
    def identity(self):
        return self.provider, self.account, self.occurrence_id


def prepare_occurrence(db, occurrence, suggested_folder_id=None):
    """Prepare the calendar session and report whether it was newly filed."""
    session_id = db.prepare_calendar_session(
        *occurrence.identity, occurrence.name, occurrence.description,
    )
    moved = suggested_folder_id is not None and db.apply_suggested_folder(
        session_id, suggested_folder_id,
    )
    return session_id, moved


class CalendarSessionActions(QWidget):
    """Row for Chat agenda consumers. Rendering and refresh only read SQLite."""

    def __init__(self, host, event: CalendarOccurrence, *, can_start: bool, parent=None):
        super().__init__(parent)
        self.host = host
        self.occurrence = event
        self.can_start = can_start
        self.db = host.session_manager.db
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        title = QLabel(event.name.strip() or 'Calendar event')
        title.setTextFormat(Qt.PlainText)
        title.setWordWrap(True)
        row.addWidget(title, 1)
        self.prepare_button = QPushButton()
        self.prepare_button.clicked.connect(self._open_or_prepare)
        row.addWidget(self.prepare_button)
        self.start_button = QPushButton('Start recording')
        self.start_button.clicked.connect(self._start)
        row.addWidget(self.start_button)
        self.refresh()

    def _linked_session(self):
        return self.db.get_calendar_session(*self.occurrence.identity)

    def refresh(self):
        linked = self._linked_session()
        self.prepare_button.setText('Open session' if linked else 'Prepare session')
        self.start_button.setVisible(
            self.can_start and (linked is None or linked['status'] == Session.STATUS_PREPARED)
        )

    def _prepare(self):
        return self.db.prepare_calendar_session(
            *self.occurrence.identity, self.occurrence.name, self.occurrence.description
        )

    def _open_or_prepare(self):
        try:
            session_id = self._prepare()
            self.host._open_session_overview(session_id)
            self.refresh()
        except Exception as error:
            self.host._on_status_update(f'Could not open the calendar session: {error}', is_error=True)

    def _start(self):
        self.start_button.setEnabled(False)
        try:
            linked = self._linked_session()
            if linked is None and self.host._live_session_state():
                self.host._on_status_update('Stop the current session before starting another.', is_error=True)
                return
            session_id = linked['id'] if linked else self._prepare()
            if linked and linked['status'] != Session.STATUS_PREPARED:
                self.host._open_session_overview(session_id)
            else:
                self.host._start_calendar_recording(session_id)
        except Exception as error:
            self.host._on_status_update(f'Could not start the calendar session: {error}', is_error=True)
        finally:
            self.start_button.setEnabled(True)
            self.refresh()
