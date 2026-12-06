"""BU192 Enhance My Notes: verbatim user blocks, timestamped AI blocks, accept/undo."""

from datetime import datetime
import json
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.app import notepad as notepad_module
from src.app.notepad import EnhanceReviewDialog, SessionNotepad
from src.summarization import enhance
from src.summarization.templates import template_outline
from src.storage.database import Database

BASE = int(datetime(2026, 3, 2, 10, 0, 0).timestamp())


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def wait_until(condition, timeout_ms=3000):
    deadline = time.monotonic() + timeout_ms / 1000
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert condition()


def make_session(db):
    session_id = db.create_session("Lecture", datetime.fromtimestamp(BASE))
    for offset, text in ((0, "Today we cover sorting."), (65, "Quicksort is O(n log n) on average."),
                         (130, "The assignment is due next Friday.")):
        db.add_transcript(session_id, datetime.fromtimestamp(BASE + offset), text, "mic")
    return session_id


NOTES = [
    {"block_id": "a", "text": "# Sorting  **messy** typo teh", "timestamp": BASE + 5},
    {"block_id": "b", "text": "- quicksort fast?", "timestamp": BASE + 70},
]


def reply(items):
    return "```json\n" + json.dumps(items) + "\n```"


def rows(db, session_id):
    return db.get_transcripts(session_id)


def test_user_blocks_preserved_verbatim_even_if_model_rewrites_or_drops(db):
    session_id = make_session(db)
    text = reply([
        {"type": "user", "note": 1, "text": "Sorting (fixed typo)"},
        {"type": "ai", "text": "Quicksort runs in O(n log n) on average.", "time": "10:01:05"},
        # note 2 left out by the model
    ])
    blocks = enhance.parse_reply(text, NOTES, rows(db, session_id))
    user = [b for b in blocks if b["kind"] == "user"]
    assert [b["text"] for b in user] == [n["text"] for n in NOTES]
    assert [b["block_id"] for b in user] == ["a", "b"]


def test_ai_blocks_carry_transcript_timestamps(db):
    session_id = make_session(db)
    text = reply([
        {"type": "ai", "text": "Topic: sorting.", "time": "10:00:00"},
        {"type": "user", "note": 1},
        {"type": "user", "note": 2},
        {"type": "ai", "text": "Assignment due next Friday.\nStart early.", "time": "10:02:11"},
    ])
    blocks = enhance.parse_reply(text, NOTES, rows(db, session_id))
    ai = [b for b in blocks if b["kind"] == "ai"]
    assert ai[0]["timestamp"] == BASE and ai[0]["after"] is None
    # nearest transcript line to 10:02:11 is 10:02:10; multi-line split into paragraphs
    assert [b["timestamp"] for b in ai[1:]] == [BASE + 130, BASE + 130]
    assert all(b["after"] == "b" for b in ai[1:])
    assert all(b["time"] == "10:02:10" for b in ai[1:])


def test_ai_block_without_valid_time_is_dropped_and_garbage_reply_errors(db):
    session_id = make_session(db)
    with pytest.raises(enhance.EnhanceError):
        enhance.parse_reply(reply([{"type": "ai", "text": "no time"}]), NOTES, rows(db, session_id))
    with pytest.raises(enhance.EnhanceError):
        enhance.parse_reply("Sorry, I can't.", NOTES, rows(db, session_id))


def test_prompt_uses_notes_as_outline_and_falls_back_without_notes(db):
    session_id = make_session(db)
    with_notes = enhance.build_messages(NOTES, rows(db, session_id), "detailed", "", "Spanish")
    assert "1. # Sorting" in with_notes[1]["content"]
    assert "[10:01:05] Quicksort" in with_notes[1]["content"]
    assert "Spanish" in with_notes[0]["content"]
    without = enhance.build_messages([], rows(db, session_id))
    assert "took no notes" in without[1]["content"]
    blocks = enhance.parse_reply(
        reply([{"type": "ai", "text": "Sorting lecture.", "time": "10:00:00"}]), [],
        rows(db, session_id))
    assert [b["kind"] for b in blocks] == ["ai"]
    with pytest.raises(enhance.EnhanceError):
        enhance.build_messages(NOTES, [])


def test_enhance_notes_uses_template_and_mocked_call(db):
    session_id = make_session(db)
    db.save_session_notes(session_id, NOTES)
    seen = {}

    def call(messages):
        seen["messages"] = messages
        return reply([{"type": "user", "note": 1},
                      {"type": "ai", "text": "Extra.", "time": "10:01:05"}])

    blocks = enhance.enhance_notes(db, session_id, call=call)
    assert "Overview" in seen["messages"][0]["content"]  # Full template sections
    assert [b["text"] for b in blocks if b["kind"] == "user"] == [n["text"] for n in NOTES]
    assert template_outline(None) == ""


def test_merge_and_undo_keep_user_blocks(db):
    accepted = [{"text": "Intro", "timestamp": BASE, "after": None},
                {"text": "One", "timestamp": BASE + 65, "after": "a"},
                {"text": "Two", "timestamp": BASE + 65, "after": "a"},
                {"text": "Tail", "timestamp": BASE + 130, "after": "missing"}]
    merged, added = enhance.merge_accepted(NOTES, accepted)
    assert [b["text"] for b in merged] == ["Intro", NOTES[0]["text"], "One", "Two",
                                           NOTES[1]["text"], "Tail"]
    by_id = {b["block_id"]: b["text"] for b in merged if b["block_id"] in added}
    merged[2]["text"] = "One, edited by me"
    undone = enhance.remove_added(merged, by_id)
    assert [b["text"] for b in undone] == [NOTES[0]["text"], "One, edited by me", NOTES[1]["text"]]


def test_notepad_enhance_accept_and_undo(app, db, monkeypatch, tmp_path):
    session_id = make_session(db)
    db.save_session_notes(session_id, NOTES)
    monkeypatch.setattr(notepad_module, "_read_preferences", lambda: {"enhance_style": "detailed"})
    calls = []

    def fake_enhance(db_, sid, style, template_id, language, notes=None):
        calls.append((sid, style, [n["text"] for n in notes]))
        return enhance.parse_reply(reply([
            {"type": "user", "note": 1},
            {"type": "ai", "text": "Quicksort is O(n log n).", "time": "10:01:05"},
            {"type": "ai", "text": "Due next Friday.", "time": "10:02:10"},
        ]), [n for n in notes if n["text"].strip()], rows(db_, sid))

    monkeypatch.setattr(enhance, "enhance_notes", fake_enhance)
    notes = SessionNotepad(db)
    notes.set_session(session_id)
    wait_until(notes.editor.isEnabled)
    assert notes.enhance_button.isEnabled()
    notes.enhance_button.click()
    wait_until(lambda: notes._review_dialog is not None)
    assert calls == [(session_id, "detailed", [n["text"] for n in NOTES])]
    dialog = notes._review_dialog
    assert isinstance(dialog, EnhanceReviewDialog)
    assert len(dialog.checks) == 2
    dialog.checks[1][0].setChecked(False)  # accept per paragraph
    dialog._finish(False)
    expected = [NOTES[0]["text"], "Quicksort is O(n log n).", NOTES[1]["text"]]
    assert notes.editor.toPlainText().split("\n") == expected
    wait_until(lambda: [r["text"] for r in db.get_session_notes(session_id)] == expected)
    saved = db.get_session_notes(session_id)
    assert saved[1]["timestamp"] == BASE + 65
    assert [saved[0]["block_id"], saved[2]["block_id"]] == ["a", "b"]
    assert notes.undo_enhance_button.isVisibleTo(notes)

    notes.undo_enhance_button.click()
    assert notes.editor.toPlainText().split("\n") == [n["text"] for n in NOTES]
    wait_until(lambda: [r["text"] for r in db.get_session_notes(session_id)]
               == [n["text"] for n in NOTES])
    assert not notes.undo_enhance_button.isVisibleTo(notes)


def test_notepad_shows_plain_error_and_keeps_notes(app, db, monkeypatch):
    session_id = make_session(db)
    db.save_session_notes(session_id, NOTES)
    monkeypatch.setattr(notepad_module, "_read_preferences", lambda: {})

    def failing(*_args, **_kwargs):
        raise RuntimeError("Traceback: boom")

    monkeypatch.setattr(enhance, "enhance_notes", failing)
    notes = SessionNotepad(db)
    notes.set_session(session_id)
    wait_until(notes.editor.isEnabled)
    notes.enhance()
    wait_until(lambda: notes._enhance_job is None and "Settings" in notes.status.text())
    assert "Traceback" not in notes.status.text()
    assert notes.editor.toPlainText().split("\n") == [n["text"] for n in NOTES]
    assert notes._review_dialog is None


def test_enhance_other_session_saves_through_database(app, db, monkeypatch):
    session_id = make_session(db)
    db.save_session_notes(session_id, NOTES)
    notes = SessionNotepad(db)
    notes.apply_enhancement(session_id, [{"text": "Added", "timestamp": BASE, "after": "a"}])
    wait_until(lambda: len(db.get_session_notes(session_id)) == 3)
    assert [r["text"] for r in db.get_session_notes(session_id)] == [
        NOTES[0]["text"], "Added", NOTES[1]["text"]]


def test_default_call_goes_through_summary_provider(monkeypatch):
    from src.summarization import generator

    monkeypatch.setattr(generator.SummaryGenerator, "_call_api",
                        lambda self, messages: ("[]", "model"))
    assert enhance.default_call([{"role": "user", "content": "x"}]) == "[]"
