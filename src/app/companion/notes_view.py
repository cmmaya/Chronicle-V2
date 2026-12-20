"""Timestamped session notes in the companion."""
from ..theme import PALETTE as _C
from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QDialog, QVBoxLayout

from .. import theme
from ..notepad import SessionNotepad
from ..ui_kit import view_qss
from .views import CompanionView

_QSS = f"""
QTextEdit#CompanionNotesEditor {{
    background: transparent; border: none; padding: 8px 0;
    color: {_C.AMBER_150_C}; font-family: 'Courier New';
    selection-background-color: {_C.BLUE_600};
}}
QPushButton#CompanionNotesAction {{
    background: {_C.BLUE_600_A}; color: {_C.AMBER_150_C};
    border: 1px solid {_C.BLUE_500_A}; border-radius: 5px;
    padding: 5px 6px; font-family: 'Courier New'; font-size: 12px; font-weight: 700;
}}
QPushButton#CompanionNotesAction:hover, QPushButton#CompanionNotesAction:focus {{
    background: {_C.BLUE_550}; border-color: {_C.BLUE_450};
}}
QPushButton#CompanionNotesAction:disabled {{
    background: {_C.BLUE_850_C}; color: {_C.BLUE_300}; border-color: {_C.BLUE_600};
}}
QLabel#CompanionNotesStatus {{
    color: {_C.BLUE_150}; background: transparent; border: none;
    font-family: 'Courier New'; font-size: 12px;
}}
"""


def _sparkle_icon():
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    color = theme.qcolor(_C.AMBER_150_A)
    for rect in ((7, 2, 2, 12), (5, 5, 6, 6), (2, 7, 12, 2), (12, 2, 2, 2)):
        painter.fillRect(*rect, color)
    painter.end()
    return QIcon(pixmap)


class NotesView(CompanionView):
    name = "notes"
    title = "Notes"
    icon = "notes"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._notepad = None
        self._return_notepad = None
        self._retained_session = None
        self._stopped_title = ""
        self._has_transcript = False
        self._checking_session = None
        self._check_transcript = QTimer(self, interval=1500)
        self._check_transcript.timeout.connect(self._check_stored_transcript)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setObjectName("CompanionReading")
        self.setStyleSheet(view_qss("notes"))

    def attach(self, bridge, shell):
        super().attach(bridge, shell)
        shell.installEventFilter(self)
        bridge.transcript_record.connect(self._on_transcript)
        # The shell first resets its controls to Start and clears the live views.
        bridge.session_stopped.connect(self._show_stopped_notes, Qt.QueuedConnection)

    def share_notepad(self, notepad, return_notepad):
        """Use the host's editor and its save queue for both windows."""
        self._notepad = notepad
        self._return_notepad = return_notepad
        if self.shell.isVisible():
            self._mount()

    def set_session(self, session_id):
        super().set_session(session_id)
        if session_id == self._retained_session:
            return
        self._check_transcript.stop()
        self._retained_session = session_id
        self._has_transcript = bool(self.bridge.transcript_records())
        if self.shell.isVisible():
            self._mount()

    def clear(self):
        self._stopped_title = self.shell.windowTitle()
        super().clear()
        if self._owns_notepad():
            self._notepad.flush()

    def _show_stopped_notes(self, session_id):
        if session_id == self._retained_session and not self.bridge.is_live():
            # The visible shell retains the selected view and session title.
            # Its stopped handler does not clear(), so _stopped_title may be
            # empty (or from a previous session); never replace retained data.
            if not self.shell._retaining_session:
                self.shell.title.set_text(self._stopped_title, editable=False)
                self.shell.setWindowTitle(self._stopped_title)
                self.shell.body.setCurrentWidget(self)
            if self.shell.isVisible() and not self._has_transcript:
                self._check_transcript.start()
                self._check_stored_transcript()

    def _owns_notepad(self):
        return self._notepad is not None and self._notepad.parentWidget() is self

    def _mount(self):
        if self._retained_session is None or self.bridge.db is None:
            return
        if self._notepad is None:
            self._notepad = SessionNotepad(self.bridge.db, self)
            self._notepad.font_size_requested.connect(
                lambda size: self.bridge.set_pref("notepad_font_size", size))
        notes = self._notepad
        if self.layout().indexOf(notes) < 0:
            notes.flush()
            previous = notes.parentWidget()
            self.layout().addWidget(notes)
            if isinstance(previous, QDialog):
                previous.hide()
            notes.set_compact(True)
            notes.enhance_button.setIcon(_sparkle_icon())
            notes.enhance_button.setIconSize(QSize(16, 16))
            notes.show()
        self.apply_preferences()
        notes.set_transcript_available(self._has_transcript)
        notes.set_session(self._retained_session)
        if not self.bridge.is_live():
            self._show_stopped_notes(self._retained_session)

    def apply_preferences(self):
        if self._owns_notepad():
            self._notepad.set_font_size(self.bridge.get_pref("notepad_font_size", 12))
            self._notepad.timestamps = self.bridge.get_pref("notepad_timestamps", True)

    def focus_notes(self):
        if not self._owns_notepad():
            return False
        self.shell.show_view(self.name)
        if self.shell.isMinimized():
            self.shell.showNormal()
        self.shell.raise_()
        self.shell.activateWindow()
        self._notepad.focus_editor()
        return True

    def eventFilter(self, watched, event):
        if watched is self.shell:
            if event.type() == QEvent.Show:
                self._mount()
            elif event.type() == QEvent.Hide and not event.spontaneous():
                self._check_transcript.stop()
                if self._owns_notepad():
                    notes = self._notepad
                    notes.flush()
                    if self._return_notepad is not None:
                        notes.enhance_button.setIcon(QIcon())
                        notes.set_compact(False)
                        self._return_notepad()
        return super().eventFilter(watched, event)

    def _on_transcript(self, record, _index):
        if record.text.strip():
            self._mark_transcript_available()

    def _mark_transcript_available(self):
        self._has_transcript = True
        self._check_transcript.stop()
        if self._owns_notepad():
            self._notepad.set_transcript_available(True)

    def _check_stored_transcript(self):
        session_id = self._retained_session
        if not self._owns_notepad() or self._checking_session == session_id:
            return

        db = self.bridge.db

        def has_text():
            return any((row.get("text") or "").strip() for row in db.get_transcripts(session_id))

        def checked(available, error):
            if self._checking_session == session_id:
                self._checking_session = None
            if not error and available and session_id == self._retained_session:
                self._mark_transcript_available()

        self._checking_session = session_id
        self._notepad._submit(has_text, (), checked)


VIEW_CLASS = NotesView
