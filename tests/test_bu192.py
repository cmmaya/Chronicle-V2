"""BU192 Enhance My Notes helpers that BU236 (one-click polish) kept.

The review/accept flow and its settings were replaced in BU236; see test_bu236.py."""

from datetime import datetime
import json
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.summarization import enhance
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


def test_transcript_lines_label_times_and_skip_empty(db):
    session_id = make_session(db)
    db.add_transcript(session_id, datetime.fromtimestamp(BASE + 200), "   ", "mic")
    lines, times = enhance.transcript_lines(rows(db, session_id))
    assert lines[0] == "[10:00:00] Today we cover sorting."
    assert len(lines) == 3 and times["10:02:10"] == BASE + 130


def test_default_call_goes_through_summary_provider(monkeypatch):
    from src.summarization import generator

    monkeypatch.setattr(generator.SummaryGenerator, "_call_api",
                        lambda self, messages: ("[]", "model"))
    assert enhance.default_call([{"role": "user", "content": "x"}]) == "[]"
