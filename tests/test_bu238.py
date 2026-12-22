"""BU238: each section chooses its context (transcripts, documents, notes, screenshots)."""

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox, QScrollArea

from src.app import settings_dialog as sd
from src.app.templates_dialog import TemplateEditor, TemplatesPage
from src.storage.database import Database
from src.summarization.generator import SummaryGenerator
from src.summarization.templates import (
    DOCUMENTS_HEADING, NOTES_HEADING, SCREENSHOTS_HEADING, Section, TemplateRegistry, build_prompt,
    build_template, default_sections, export_template, generate_template_summary, import_template,
    load_sections, validate_template,
)
from tests.test_bu128 import SettingsHarness, _no_key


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


def test_sources_stored_validated_and_carried_by_import_export(db, tmp_path):
    assert load_sections('[{"title": "Old"}]')[0].sources == ("transcripts",)
    assert load_sections([{"title": "A", "sources": ["screenshots", "notes", "bogus"]}])[0].sources == (
        "notes", "screenshots")
    with pytest.raises(ValueError, match="Tick at least one source for section 1."):
        validate_template({"name": "X", "sections": [{"title": "A", "sources": []}]})
    with pytest.raises(ValueError, match="Section 1 is not valid"):
        validate_template({"name": "X", "sections": [{"title": "A", "sources": "notes"}]})
    template_id = db.save_template({"name": "Lecture", "sections": [
        {"title": "Slides", "sources": ["screenshots"]},
        {"title": "Deadlines", "kind": "due_dates", "sources": ["transcripts", "documents"]}]})
    saved = db.get_template(template_id)
    assert [s["sources"] for s in saved["sections"]] == [["screenshots"], ["transcripts", "documents"]]
    path = tmp_path / "lecture.json"
    export_template(path, saved)
    assert json.loads(path.read_text())["sections"][0]["sources"] == ["screenshots"]
    assert import_template(path)["sections"] == saved["sections"]


def test_prompt_mentions_sources_only_when_not_transcripts():
    _, user = build_prompt([Section("Plain", "Short."), Section("Slides", "What was shown.", sources=("screenshots",)),
                            Section("Both", sources=("transcripts", "notes"))])
    assert "1. Plain\nShort.\nUse only information in the transcript." in user
    assert "2. Slides\nWhat was shown.\nUse only the screenshots. If there is nothing" in user
    assert "3. Both\nUse only the transcript and the session notes. If there is nothing" in user
    sections = default_sections()
    sections[1] = Section("Key Points", sections[1].instruction, "key_points", ("transcripts", "documents"))
    _, user = build_prompt(sections)
    assert "<key point>\nFor this section, use only the transcript and the session documents.\n\n3. Due Dates" in user
    assert build_template(sections).sources == ("documents",)
    assert TemplateRegistry.FULL.sources == ()


def test_only_requested_sources_reach_the_prompt(db, monkeypatch):
    calls = []
    monkeypatch.setattr(SummaryGenerator, "generate",
                        lambda self, transcript, template, context: calls.append(template) or {"content": "x"})
    start = datetime(2026, 10, 2, 9)
    session = db.create_session("Physics", start)
    db.add_transcript(session, start, "Talk", "microphone")
    template = db.get_template(db.save_template({"name": "Mixed", "sections": [
        {"title": "Reading", "sources": ["documents"]}, {"title": "Notes", "sources": ["notes"]},
        {"title": "Slides", "sources": ["screenshots"]}]}))

    generate_template_summary(db, session, template)  # nothing stored yet: no blocks, no error
    for heading in (DOCUMENTS_HEADING, NOTES_HEADING, SCREENSHOTS_HEADING):
        assert heading not in calls[-1].user_template

    db.add_session_document(session, "Syllabus.txt", "txt", 20, "Exam on chapter 4")
    db.save_session_notes(session, [{"block_id": "a", "text": "Ask about lab", "timestamp": 0}])
    with db.connection as conn:
        conn.execute("INSERT INTO screenshots (session_id, timestamp, filepath, ai_summary) VALUES (?, ?, ?, ?)",
                     (session, int(start.timestamp()) + 30, "s.png", "Slide: F = m·a"))
    generate_template_summary(db, session, template)
    user = calls[-1].user_template
    assert user.index(DOCUMENTS_HEADING) < user.index(NOTES_HEADING) < user.index(SCREENSHOTS_HEADING)
    assert "--- Syllabus.txt ---\nExam on chapter 4" in user and "Ask about lab" in user
    assert "[00:30] Slide: F = m·a" in user

    notes_only = db.get_template(db.save_template({"name": "Notes only", "sections": [
        {"title": "Notes", "sources": ["notes"]}]}))
    generate_template_summary(db, session, notes_only)
    assert NOTES_HEADING in calls[-1].user_template
    assert DOCUMENTS_HEADING not in calls[-1].user_template and SCREENSHOTS_HEADING not in calls[-1].user_template


def test_editor_checkboxes_and_names_only_reuse_menu(app, db):
    editor = TemplateEditor(SimpleNamespace(session_manager=SimpleNamespace(db=db)), {}, None)
    row = editor.rows[0]
    assert [box.isChecked() for box in row.sources.values()] == [True, False, False, False]
    editor.name.setText("Lecture")
    row.title.setText("Slides")
    row.sources["screenshots"].setChecked(True)
    row.sources["transcripts"].setChecked(False)
    assert editor.save_button.isEnabled()
    row.sources["screenshots"].setChecked(False)
    assert not editor.save_button.isEnabled()
    assert editor.problem.text() == "Tick at least one source for section 1."
    row.sources["notes"].setChecked(True)
    editor._fill_reuse_menu()
    titles = [action.text() for action in editor.reuse_menu.actions() if not action.isSeparator()]
    assert titles[:5] == ["Overview", "Key Points", "Due Dates", "Decisions", "Open Questions"]
    next(a for a in editor.reuse_menu.actions() if a.text() == "Due Dates").trigger()
    assert editor.rows[-1].section().sources == ("transcripts",)
    editor.save()
    assert [s["sources"] for s in db.get_template(editor.saved_id)["sections"]] == [["notes"], ["transcripts"]]


def test_describe_switch_at_top_of_summary_page_without_scrolling(app, db):
    win = SettingsHarness()
    win.session_manager = SimpleNamespace(db=db)
    prefs = {}
    win._get_preference = lambda key, default=None: prefs.get(key, default)
    win._set_preference = prefs.__setitem__
    with _no_key():
        dialog = sd.SettingsDialog(win)
    dialog.select_page("Summary")
    dialog.show()
    app.processEvents()
    page = dialog.findChild(TemplatesPage)
    toggle = page.describe_screenshots
    assert toggle is not None and toggle.isEnabled()
    scroll = next(w for w in dialog.findChildren(QScrollArea) if w.isVisible() and w.widget().isAncestorOf(page))
    corner = toggle.mapTo(scroll.viewport(), toggle.rect().bottomRight())
    assert 0 < corner.y() <= scroll.viewport().height()
    assert 0 < corner.x() <= scroll.viewport().width()  # not cut off on the right
    assert toggle.mapTo(page, toggle.rect().topLeft()).y() < page.library.mapTo(page, page.library.rect().topLeft()).y()
    toggle.toggle()
    assert prefs == {"describe_screenshots_before_summary": toggle.isChecked()}
    dialog.close()
    app.processEvents()
