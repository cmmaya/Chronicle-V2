"""BU234: switch template and regenerate inside the summary window."""

from datetime import datetime
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QMessageBox, QPushButton, QWidget

from src.app import templates_dialog
from src.app.pixel_widgets import PixelDueDateCard
from src.app.templates_dialog import TemplateSessionManager
from src.app.window import MainWindow
from src.storage.database import Database
from src.summarization.generator import SummaryError, SummaryGenerator

DEADLINES = """1. Notes
Exam talk.

2. Deadlines
Title: Submit essay
Due date: next Friday (2026-10-09)
Calendar date: 2026-10-09
Description: Essay on gravity.
"""


@pytest.fixture
def app(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError(f"message box: {args[1:]}")
    for name in ("critical", "information", "warning"):
        monkeypatch.setattr(QMessageBox, name, fail)
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture
def session(db):
    session_id = db.create_session("Physics", datetime(2026, 10, 2))
    db.add_transcript(session_id, datetime(2026, 10, 2), "Essay due next Friday", "microphone")
    db.add_summary(session_id, "full", "1. Overview\nOriginal summary.", "fake")
    db.update_session(session_id, summary_status="summarized")
    return session_id


@pytest.fixture
def standup(db):
    return db.save_template({"name": "Standup", "sections": [
        {"title": "Notes", "instruction": "Short notes."},
        {"title": "Deadlines", "kind": "due_dates"},
    ]})


@pytest.fixture
def manager(db, monkeypatch):
    monkeypatch.setattr(templates_dialog, "index_session_content", lambda *_: None)
    manager = object.__new__(TemplateSessionManager)
    manager.db = db
    return manager


def fake_generate(content):
    def generate(self, transcript, template, context):
        return {"content": content, "model_used": "fake"}
    return generate


def test_regenerate_replaces_content_and_records_template(db, session, standup, manager, monkeypatch):
    monkeypatch.setattr(SummaryGenerator, "generate", fake_generate(DEADLINES))
    manager.summarize_with_template(session, standup)
    shown = db.current_summary(session)
    assert shown["content"] == DEADLINES and shown["summary_type"] == f"template:{standup}"
    assert shown["template_name"] == "Standup"
    assert "due_dates" in shown["template_sections"]
    assert db.get_previous_summary(session)["content"] == "1. Overview\nOriginal summary."
    assert [row["id"] for row in db.get_summaries(session)] == [shown["id"]]


def test_failure_keeps_the_old_summary(db, session, standup, manager, monkeypatch):
    def fail(self, transcript, template, context):
        raise SummaryError("API request failed: HTTP 500")
    monkeypatch.setattr(SummaryGenerator, "generate", fail)
    with pytest.raises(SummaryError):
        manager.summarize_with_template(session, standup)
    assert db.current_summary(session)["content"] == "1. Overview\nOriginal summary."
    assert db.get_previous_summary(session) is None


def test_previous_version_swaps_and_second_regenerate_replaces_it(db, session, standup, manager, monkeypatch):
    monkeypatch.setattr(SummaryGenerator, "generate", fake_generate("1. Notes\nFirst"))
    manager.summarize_with_template(session, standup)
    assert db.swap_previous_summary(session)
    assert db.current_summary(session)["content"] == "1. Overview\nOriginal summary."
    assert db.current_summary(session)["summary_type"] == "full"
    assert db.swap_previous_summary(session)
    assert db.current_summary(session)["content"] == "1. Notes\nFirst"
    monkeypatch.setattr(SummaryGenerator, "generate", fake_generate("1. Notes\nSecond"))
    manager.summarize_with_template(session, standup)
    assert db.current_summary(session)["content"] == "1. Notes\nSecond"
    assert db.get_previous_summary(session)["content"] == "1. Notes\nFirst"
    contents = [row[0] for row in db.connection.execute(
        "SELECT content FROM summaries WHERE session_id = ?", (session,))]
    assert "1. Overview\nOriginal summary." not in contents
    assert not db.swap_previous_summary(db.create_session("Empty", datetime(2026, 10, 3)))


class SummaryHost(QWidget):
    """Just the summary-window parts of MainWindow, on a real QWidget parent."""
    SUMMARY_SCALES = MainWindow.SUMMARY_SCALES
    _open_summary_window = MainWindow._open_summary_window
    _add_summary_template_controls = MainWindow._add_summary_template_controls
    _summary_view_data = staticmethod(MainWindow._summary_view_data)


def open_window(db, jobs):
    window = SummaryHost()
    window.session_manager = SimpleNamespace(
        db=db, submit_job=lambda label, job, done: jobs.append((label, job, done)),
        summarize_with_template=lambda session_id, template_id:
            TemplateSessionManager.summarize_with_template(window._manager, session_id, template_id),
    )
    window._summary_windows = {}
    window._post_to_ui = lambda callback: callback()
    window._present_window = lambda dialog: dialog.show()
    return window


def test_window_regenerates_in_place_and_shows_due_cards(app, db, session, standup, manager, monkeypatch):
    monkeypatch.setattr(SummaryGenerator, "generate", fake_generate(DEADLINES))
    jobs = []
    window = open_window(db, jobs)
    window._manager = manager
    assert window._open_summary_window(session, "Physics")
    dialog = window._summary_windows[session]
    combo = dialog.findChild(QComboBox)
    assert combo.currentData() == db.list_templates()[0]["id"]  # legacy "full" -> Chronicle default
    previous = [label for label in dialog.findChildren(QLabel) if "Previous version" in label.text()][0]
    assert not previous.isVisibleTo(dialog)
    assert not dialog.findChildren(PixelDueDateCard)

    combo.setCurrentIndex(combo.findData(standup))
    regenerate = [b for b in dialog.findChildren(QPushButton) if b.text() == "Regenerate"][0]
    regenerate.click()
    label, job, done = jobs.pop()
    done(job(), None)
    app.processEvents()
    assert window._summary_windows[session] is dialog and dialog.isVisible()  # no close/reopen
    assert len([c for c in dialog.findChildren(PixelDueDateCard) if c.isVisibleTo(dialog)]) == 1
    assert any("Made with: Standup" in label.text() for label in dialog.findChildren(QLabel))
    assert previous.isVisibleTo(dialog)

    previous.linkActivated.emit("#previous")
    jobs.clear()
    app.processEvents()
    assert combo.currentData() == db.list_templates()[0]["id"]
    assert any("Made with: Chronicle default" in label.text() for label in dialog.findChildren(QLabel))
    dialog.close()
    app.processEvents()


def test_window_failure_keeps_summary_and_explains(app, db, session, standup, manager, monkeypatch):
    jobs = []
    window = open_window(db, jobs)
    window._manager = manager
    window._open_summary_window(session, "Physics")
    dialog = window._summary_windows[session]
    regenerate = [b for b in dialog.findChildren(QPushButton) if b.text() == "Regenerate"][0]
    regenerate.click()
    _, _, done = jobs.pop()
    done(None, SummaryError("API request failed: HTTP 500"))
    texts = [label.text() for label in dialog.findChildren(QLabel) if label.isVisibleTo(dialog)]
    assert any("The summary below is unchanged. Check Settings → AI" in text for text in texts)
    assert regenerate.isEnabled()
    assert db.current_summary(session)["content"] == "1. Overview\nOriginal summary."
    dialog.close()
    app.processEvents()


def test_deleted_template_keeps_name_and_due_cards(app, db, session, standup, manager, monkeypatch):
    monkeypatch.setattr(SummaryGenerator, "generate", fake_generate(DEADLINES))
    manager.summarize_with_template(session, standup)
    db.delete_template(standup)
    name, template, data = MainWindow._summary_view_data(db, db.current_summary(session))
    assert name == "Standup (deleted)" and template is None
    assert [(title, kind) for title, _, kind in data] == [("Notes", "text"), ("Deadlines", "due_dates")]
