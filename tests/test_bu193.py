"""BU193 migration, template management, and summarization behavior."""

from datetime import datetime
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QPushButton, QVBoxLayout

from src.app import templates_dialog
from src.app.templates_dialog import TemplateSessionManager, TemplatesPage
from src.storage.database import SCHEMA_VERSION, Database
from src.summarization.generator import SummaryGenerator
from src.summarization.templates import (
    TemplateRegistry, export_template, generate_template_summary, import_template, parse_custom_summary,
    validate_template,
)


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


def draft(**changes):
    return {
        "name": "Lecture", "icon": "📚", "instructions": "Explain each concept briefly.",
        "sections": ["Key Points", "Review Questions"], "example_output": "Concept: Gravity",
        **changes,
    }


def test_migrate_from_v8(db, tmp_path):
    folder = db.create_folder("Calculus II")
    session = db.create_session("Derivatives", datetime(2026, 10, 1))
    db.set_session_folder(session, folder)
    with db.connection as conn:
        conn.execute(
            "INSERT INTO session_speakers (session_id, label, name) VALUES (?, ?, ?)",
            (session, 1, "Ada"),
        )
    db.connection.executescript("""
        ALTER TABLE folders DROP COLUMN default_template_id;
        DROP TABLE template_defaults;
        DROP TABLE templates;
        PRAGMA user_version = 8;
    """)
    db.disconnect()
    migrated = Database(db.db_path)
    migrated.connect()
    try:
        assert migrated.connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert migrated.get_session(session)["folder_id"] == folder
        assert migrated.get_folder(folder)["default_template_id"] is None
        assert migrated.connection.execute("SELECT name FROM session_speakers").fetchone()[0] == "Ada"
        assert {record["builtin"] for record in migrated.list_templates()} == {
            "full", "key_points", "action_items", "decisions",
        }
        assert len(list(tmp_path.glob("chronicle.db.bak-v8-*"))) == 1
    finally:
        migrated.disconnect()


def test_crud_and_builtin_protection(db):
    builtin = db.list_templates()[0]
    with pytest.raises(ValueError):
        db.save_template(draft(), builtin["id"])
    with pytest.raises(ValueError):
        db.delete_template(builtin["id"])
    assert db.get_template(builtin["id"]) == builtin

    template_id = db.save_template(draft())
    edited = draft(name="Study notes", sections=["Concepts"])
    db.save_template(edited, template_id)
    assert db.get_template(template_id) == {**validate_template(edited), "id": template_id, "builtin": None}
    db.delete_template(template_id)
    assert db.get_template(template_id) is None


def test_folder_default_applied_by_generation_and_cleared_on_delete(db, monkeypatch):
    session_id = db.create_session("Derivatives", datetime(2026, 10, 1))
    db.add_transcript(session_id, datetime(2026, 10, 1), "Slope at a point", "microphone")
    folder_id = db.create_folder("Calculus II")
    db.set_session_folder(session_id, folder_id)
    global_id = db.save_template(draft(name="General notes", instructions="Cover general points."))
    folder_template_id = db.save_template(draft())
    db.set_default_template(global_id)
    db.set_default_template(folder_template_id, folder_id)

    calls = []

    def generate(self, transcript, template, context):
        calls.append((transcript, template, context))
        return {"content": "Slope", "model_used": "fake"}

    monkeypatch.setattr(SummaryGenerator, "generate", generate)
    monkeypatch.setattr(templates_dialog, "index_session_content", lambda *_: None)
    manager = object.__new__(TemplateSessionManager)
    manager.db = db

    preview = generate_template_summary(db, session_id, db.get_template(folder_template_id))
    assert preview["content"] == "Slope"
    assert db.get_summaries(session_id) == []
    manager._summarize(session_id)
    transcript, template, context = calls[-1]
    assert transcript == "Slope at a point"
    assert "Explain each concept briefly." in template.user_template
    assert "Review Questions" in template.user_template
    assert "Concept: Gravity" in template.user_template
    assert context["Recording date"] == "2026-10-01 (Thursday)"
    stored = db.get_summaries(session_id)
    assert stored[0]["summary_type"] == f"template:{folder_template_id}"
    assert db.get_session(session_id)["summary_status"] == "summarized"

    manager.summarize_with_template(session_id, global_id)
    assert "Cover general points." in calls[-1][1].user_template
    assert len(db.get_summaries(session_id)) == 1 and db.get_previous_summary(session_id)  # BU234

    db.delete_template(folder_template_id)
    assert db.get_folder(folder_id)["default_template_id"] is None
    assert db.resolve_summary_template(session_id)["id"] == global_id
    db.delete_template(global_id)
    assert db.get_default_template_id() is None
    assert db.resolve_summary_template(session_id)["builtin"] == "full"
    assert len(db.get_summaries(session_id)) == 1 and db.get_previous_summary(session_id)  # BU234


def test_default_full_uses_existing_generation_path(db, monkeypatch):
    session_id = db.create_session("Session", datetime(2026, 10, 1))
    db.add_transcript(session_id, datetime(2026, 10, 1), "Original transcript", "microphone")
    calls = []

    def generate(self, transcript, template, context):
        calls.append(template)
        return {"content": "Summary", "model_used": "fake"}

    monkeypatch.setattr(SummaryGenerator, "generate", generate)
    monkeypatch.setattr("src.app.session_manager.index_session_content", lambda *_: None)
    manager = object.__new__(TemplateSessionManager)
    manager.db = db
    manager._summarize(session_id)
    assert calls == [TemplateRegistry.FULL]
    assert db.get_summaries(session_id)[0]["summary_type"] == "full"


def test_json_round_trip(db, tmp_path):
    path = tmp_path / "lecture.json"
    template_id = db.save_template(draft())
    export_template(path, db.get_template(template_id))
    assert import_template(path) == validate_template(draft())
    imported_id = db.save_template(import_template(path))
    assert imported_id != template_id
    assert db.get_template(imported_id)["example_output"] == draft()["example_output"]
    path.write_text('{"name": "Malformed", "instructions": "Summarize", "sections": "one"}')
    with pytest.raises(ValueError, match="sections"):
        import_template(path)


def test_settings_controls_write_defaults(db):
    app = QApplication.instance() or QApplication([])
    folder_id = db.create_folder("Calculus II")
    template_id = db.save_template(draft())
    page = TemplatesPage(SimpleNamespace(session_manager=SimpleNamespace(db=db)))
    assert page.folder.currentData() == folder_id
    page.folder_default.setCurrentIndex(page.folder_default.findData(template_id))
    page.folder_default.activated.emit(page.folder_default.currentIndex())
    assert db.get_folder(folder_id)["default_template_id"] == template_id
    page.global_default.setCurrentIndex(page.global_default.findData(template_id))
    page.global_default.activated.emit(page.global_default.currentIndex())
    assert db.get_default_template_id() == template_id
    page.deleteLater()
    app.processEvents()



def test_custom_sections_keep_intro_and_custom_headings():
    assert parse_custom_summary("Intro\n\n## Key Points\nFirst\n## Review Questions\nWhy?") == [
        ("Summary", "Intro"), ("Key Points", "First"), ("Review Questions", "Why?"),
    ]


def test_regenerate_uses_selection_and_reopens_summary(db):
    from src.app.window import MainWindow

    app = QApplication.instance() or QApplication([])
    session_id = db.create_session("Derivatives", datetime(2026, 10, 1))
    template_id = db.save_template(draft())
    db.set_default_template(template_id)
    jobs = []
    actions = []
    manager = SimpleNamespace(
        db=db,
        submit_job=lambda label, job, done: jobs.append((job, done)),
        summarize_with_template=lambda *args: actions.append(args),
    )
    window = SimpleNamespace(
        session_manager=manager, _post_to_ui=lambda callback: callback(),
        _open_summary_window=lambda *args: actions.append(args),
    )
    dialog = QDialog()
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    layout = QVBoxLayout(dialog)
    MainWindow._add_summary_template_controls(window, layout, dialog, session_id, "Derivatives", None)
    dialog.show()

    combo = dialog.findChild(QComboBox)
    assert combo.currentData() == template_id
    full_id = db.list_templates()[0]["id"]
    combo.setCurrentIndex(combo.findData(full_id))
    button = dialog.findChild(QPushButton)
    button.click()
    assert not button.isEnabled()
    assert not actions
    job, done = jobs.pop()
    job()
    assert actions == [(session_id, full_id)]
    done({}, None)
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    assert actions[-1] == (session_id, "Derivatives")
