"""BU191 migration, autosave, timestamp anchors and assistant evidence."""

from datetime import datetime
import sqlite3
import subprocess
import sys
import time

import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.app.notepad import NotesAssistantService, SessionNotepad
from src.storage.database import Database, SCHEMA_VERSION


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def wait_until(condition, timeout_ms=1800):
    deadline = time.monotonic() + timeout_ms / 1000
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert condition()


def test_v9_migration_preserves_session(db):
    session_id = db.create_session("Existing call", datetime.now())
    db.disconnect()
    with sqlite3.connect(db.db_path) as conn:
        conn.execute("DROP TABLE session_notes")
        conn.execute("PRAGMA user_version = 9")
    migrated = Database(db.db_path)
    migrated.connect()
    try:
        assert migrated.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert migrated.get_session(session_id)["name"] == "Existing call"
        assert migrated.get_session_notes(session_id) == []
    finally:
        migrated.disconnect()


def test_autosave_preserves_paragraph_anchors_and_session_order(app, db, monkeypatch):
    first = db.create_session("Live", datetime.now())
    second = db.create_session("Other call", datetime.now())
    now = int(time.time())
    monkeypatch.setattr("src.app.notepad.time", lambda: now)
    notes = SessionNotepad(db)
    notes.set_session(first)
    wait_until(notes.editor.isEnabled)
    notes.editor.insertPlainText("# Follow-up")
    now += 10
    notes.editor.insertPlainText("\n- [ ] Email Ada")
    wait_until(lambda: len(db.get_session_notes(first)) == 2)
    saved = db.get_session_notes(first)
    assert [row["timestamp"] for row in saved] == [now - 10, now]

    now += 10
    notes.editor.moveCursor(QTextCursor.MoveOperation.End)
    notes.editor.insertPlainText(" tomorrow")
    notes.set_session(second)
    wait_until(notes.editor.isEnabled)
    assert notes.editor.toPlainText() == ""
    notes.set_session(first)
    wait_until(notes.editor.isEnabled)
    assert notes.editor.toPlainText() == "# Follow-up\n- [ ] Email Ada tomorrow"
    wait_until(lambda: db.get_session_notes(first)[-1]["text"].endswith(" tomorrow"))
    edited = db.get_session_notes(first)
    assert [row["block_id"] for row in edited] == [row["block_id"] for row in saved]
    assert [row["timestamp"] for row in edited] == [row["timestamp"] for row in saved]
    now += 10
    notes.editor.moveCursor(QTextCursor.MoveOperation.Start)
    notes.editor.insertPlainText("New paragraph\n")
    notes.flush()
    wait_until(lambda: len(db.get_session_notes(first)) == 3)
    inserted, *original = db.get_session_notes(first)
    assert inserted["timestamp"] == now
    assert original == edited
    wait_until(lambda: not notes._jobs)
    assert notes.prepare_close(lambda: None)


def test_specific_session_evidence_and_rag_index_include_notes(db):
    first = db.create_session("Review", datetime.now())
    second = db.create_session("Other", datetime.now())
    timestamp = int(datetime.now().timestamp())
    note = {"block_id": "one", "text": "**Approve the Zephyr roadmap**", "timestamp": timestamp}
    db.save_session_notes(first, [note])

    service = NotesAssistantService(db=db)
    _, evidence, _ = service._get_single_session_context(first, "What did we approve?")
    assert "[User note @" in evidence
    assert note["text"] in evidence
    assert "Zephyr" not in service._get_single_session_context(second, "What did we approve?")[1]

    hits = db.search_rag_fts("Zephyr", session_id=first, source_types=["user_note"])
    assert len(hits) == 1
    assert hits[0]["timestamp"] == timestamp
    assert hits[0]["content"] == "User note: " + note["text"]
    db.rebuild_rag_fts()
    assert db.search_rag_fts("Zephyr", session_id=first)
    db.save_session_notes(first, [dict(note, text="Approve the new plan")])
    assert db.search_rag_fts("Zephyr", session_id=first) == []
    db.purge_session(first)
    db.save_session_notes(first, [note])
    assert db.get_session_notes(first) == []
    assert db.get_rag_document("user_note", first) is None


def test_hover_context_is_scoped_to_nearby_transcript(db):
    start = datetime.now().replace(microsecond=0)
    session = db.create_session("Review", start)
    db.add_transcript(session, start, "Nearby speech", "mic")
    db.add_transcript(session, datetime.fromtimestamp(start.timestamp() + 60), "Later speech", "mic")
    assert db.get_transcript_near_note(session, int(start.timestamp())) == ["Nearby speech"]


def test_autosave_recovers_after_abrupt_exit(db):
    session_id = db.create_session("Recording", datetime.now())
    child = """
import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from src.app.notepad import SessionNotepad
from src.storage.database import Database

app = QApplication([])
db = Database(sys.argv[1])
db.connect()
editor = SessionNotepad(db)
editor.set_session(int(sys.argv[2]))

def write_when_ready():
    if not editor.editor.isEnabled():
        QTimer.singleShot(20, write_when_ready)
        return
    editor.editor.insertPlainText("Saved during recording")
    QTimer.singleShot(1700, lambda: os._exit(0))

write_when_ready()
app.exec()
"""
    subprocess.run([sys.executable, "-c", child, db.db_path, str(session_id)],
                   check=True, timeout=20)
    assert db.get_session_notes(session_id)[0]["text"] == "Saved during recording"
