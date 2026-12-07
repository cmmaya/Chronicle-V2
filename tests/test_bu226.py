"""BU226 Companion notes, inline Enhance and single-editor handover."""
from datetime import datetime
from threading import Event

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMainWindow, QPushButton, QSplitter, QTabWidget

from src.app.companion import CompanionWindow
from src.app.notepad import SessionNotepad
from src.app.window import MainWindow
from src.summarization import enhance

from test_bu192 import wait_until
from test_bu223 import app, bridge, db, manager  # noqa: F401 - shared fixtures


@pytest.fixture
def companion(bridge):
    window = CompanionWindow(bridge)
    window.show()
    yield window
    view = window.view("notes")
    if view._notepad is not None:
        view._notepad.flush()
        wait_until(lambda: not view._notepad._jobs)
    window.close_quietly()
    window.deleteLater()


def test_companion_autosaves_timestamps_and_stays_editable_after_stop(companion, bridge, db):
    assert bridge.start_session()
    session_id = bridge.active_session_id()
    view = companion.view("notes")
    notes = view._notepad
    wait_until(notes.editor.isEnabled)
    QTest.keyClicks(notes.editor, "Discuss release")
    QTest.keyClick(notes.editor, Qt.Key_Return)
    QTest.keyClicks(notes.editor, "Confirm date")
    wait_until(lambda: len(db.get_session_notes(session_id)) == 2, timeout_ms=2000)
    saved = db.get_session_notes(session_id)
    assert [row["text"] for row in saved] == ["Discuss release", "Confirm date"]
    assert all(abs(row["timestamp"] - datetime.now().timestamp()) < 5 for row in saved)

    assert bridge.stop_session()
    wait_until(lambda: companion.body.currentWidget() is view)
    assert notes.editor.isVisible() and notes.editor.isEnabled()
    assert notes.session_id == session_id
    assert companion.windowTitle() == db.get_session(session_id)["name"]
    assert not notes.enhance_button.isEnabled()
    db.add_transcript(session_id, datetime.now(), "Confirm the date on Monday.", "mic")
    QTest.keyClicks(notes.editor, " Monday")
    wait_until(lambda: db.get_session_notes(session_id)[-1]["text"] == "Confirm date Monday")
    wait_until(notes.enhance_button.isEnabled)


@pytest.mark.parametrize("accept", ["Accept all", "Accept selected"])
def test_enhance_reviews_inline_and_undo_keeps_user_edits(companion, bridge, db, monkeypatch, accept):
    assert bridge.start_session()
    session_id = bridge.active_session_id()
    notes = companion.view("notes")._notepad
    wait_until(notes.editor.isEnabled)
    assert not notes.enhance_button.isEnabled()
    now = datetime.now()
    db.add_transcript(session_id, now, "The release is Friday.", "mic")
    bridge.feed_live_result({"text": "The release is Friday.", "session_id": session_id})
    wait_until(notes.enhance_button.isEnabled)

    release = Event()
    entered = Event()

    def fake_call(_messages):
        entered.set()
        assert release.wait(3)
        return ('[{"type":"ai", "text":"The release is Friday.", "time":"'
                + now.strftime("%H:%M:%S")
                + '"},{"type":"ai", "text":"Prepare the release.", "time":"'
                + now.strftime("%H:%M:%S") + '"}]')

    monkeypatch.setattr(enhance, "default_call", fake_call)
    QTest.keyClicks(notes.editor, "our replase")
    notes.enhance_button.click()
    try:
        wait_until(entered.is_set)
        assert notes.enhance_button.text() == "Enhancing…"
        assert notes.editor.isEnabled()
        QTest.keyClicks(notes.editor, " note")
    finally:
        release.set()
    wait_until(lambda: notes._inline_review is not None)
    review = notes._inline_review
    assert review.window() is companion
    if accept == "Accept selected":
        review.checks[1][0].setChecked(False)
    next(b for b in review.findChildren(QPushButton) if b.text() == accept).click()
    assert notes._inline_review is None
    assert "our replase note" in notes.editor.toPlainText()
    assert "The release is Friday." in notes.editor.toPlainText()
    assert ("Prepare the release." in notes.editor.toPlainText()) == (accept == "Accept all")
    notes.undo_enhance_button.click()
    assert notes.editor.toPlainText() == "our replase note"
    wait_until(lambda: [r["text"] for r in db.get_session_notes(session_id)] == ["our replase note"])


def test_enhance_error_leaves_editor_editable_with_retry(companion, bridge, db, monkeypatch):
    assert bridge.start_session()
    session_id = bridge.active_session_id()
    notes = companion.view("notes")._notepad
    db.add_transcript(session_id, datetime.now(), "Release Friday.", "mic")
    bridge.feed_live_result({"text": "Release Friday.", "session_id": session_id})
    wait_until(notes.enhance_button.isEnabled)

    def fail(_messages):
        raise enhance.EnhanceError("Provider unavailable")

    monkeypatch.setattr(enhance, "default_call", fail)
    notes.enhance_button.click()
    wait_until(lambda: notes.enhance_button.text() == "Retry")
    assert notes.enhance_button.isEnabled() and notes.editor.isEnabled()
    assert notes.status.isVisible()
    assert notes.status.text() == "Could not enhance notes."


def test_main_and_companion_share_drafts_through_immediate_handover(bridge, db):
    class Host(MainWindow):
        def __init__(self):
            QMainWindow.__init__(self)
            self._companion_bridge = bridge
            self._notepad = SessionNotepad(db, self)
            self._notes_button = QPushButton(self)
            self._notes_dialog = self._detached_notes_tabs = None
            splitter = QSplitter(self)
            self.setCentralWidget(splitter)
            self._notes_tabs = QTabWidget(splitter)
            self.selected_session = None
            self._dock_notepad()

        def _get_preference(self, key, default=None):
            return default

        def _current_display_session_id(self):
            return self.selected_session

    host = Host()
    host.show()
    assert bridge.start_session()
    session_id = host.selected_session = bridge.active_session_id()
    host._sync_notepad_session()
    notes = host._notepad
    wait_until(notes.editor.isEnabled)
    QTest.keyClicks(notes.editor, "main")
    window = host._open_companion()
    try:
        assert host._companion_notes_host() is window.view("notes")
        assert host._notes_tabs.indexOf(notes) == -1
        assert notes.editor.toPlainText() == "main"
        assert window.show_view("transcript")
        host._focus_live_notes()
        assert window.current_view_name() == "notes"
        QTest.keyClicks(notes.editor, " companion")
        other = db.create_session("Another", datetime.now())
        host.selected_session = other
        host._sync_notepad_session()
        assert notes.session_id == session_id
        window.close_quietly()
        assert host._notes_tabs.indexOf(notes) >= 0
        assert notes.session_id == other
        wait_until(notes.editor.isEnabled)
        QTest.keyClicks(notes.editor, "separate")
        window = host._open_companion()
        wait_until(notes.editor.isEnabled)
        assert notes.session_id == session_id
        assert notes.editor.toPlainText() == "main companion"
        notes.editor.moveCursor(QTextCursor.End)
        QTest.keyClicks(notes.editor, " reopened")
        window.close_quietly()
        wait_until(lambda: [r["text"] for r in db.get_session_notes(session_id)]
                   == ["main companion reopened"])
        assert [r["text"] for r in db.get_session_notes(other)] == ["separate"]
    finally:
        window.close_quietly()
        wait_until(lambda: not notes._jobs)
        host.deleteLater()
        window.deleteLater()
