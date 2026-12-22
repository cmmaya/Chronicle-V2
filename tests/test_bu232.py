"""BU232: the template editor made of section rows."""

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication

from src.app.templates_dialog import TemplateEditor
from src.storage.database import Database
from src.summarization.templates import MAX_SECTIONS


@pytest.fixture
def app(monkeypatch):
    def fail(parent, error):
        raise AssertionError(f"error dialog: {error}")
    monkeypatch.setattr("src.app.templates_dialog.show_template_error", fail)
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


def editor_for(db, record=None):
    window = SimpleNamespace(session_manager=SimpleNamespace(db=db))
    return TemplateEditor(window, record or {}, None)


def reuse(editor, label_start):
    editor._fill_reuse_menu()
    for action in editor.reuse_menu.actions():
        if action.text().startswith(label_start):
            action.trigger()
            return
        if action.menu():
            for inner in action.menu().actions():
                if inner.text().startswith(label_start):
                    inner.trigger()
                    return
    raise AssertionError(label_start)


def test_add_row_and_reuse_chronicle_section(app, db):
    editor = editor_for(db)
    assert len(editor.rows) == 1
    editor.add_button.click()
    assert len(editor.rows) == 2
    reuse(editor, "Due Dates")
    row = editor.rows[-1]
    assert row.kind == "due_dates" and row.instruction is None
    row.title.setText("Deadlines")
    editor.name.setText("Weekly standup")
    editor.rows[0].title.setText("Summary")
    editor.rows[0].instruction.setText("Provide a short summary")
    # the empty second row is ignored on save
    assert [(s.title, s.kind) for s in editor.sections()] == [("Summary", "text"), ("Deadlines", "due_dates")]
    assert editor.save_button.isEnabled()
    editor.save()
    saved = db.get_template(editor.saved_id)
    assert [s["kind"] for s in saved["sections"]] == ["text", "due_dates"]
    assert saved["sections"][1]["title"] == "Deadlines"


def test_enter_in_last_instruction_adds_row(app, db):
    editor = editor_for(db)
    editor.rows[0].instruction.returnPressed.emit()
    assert len(editor.rows) == 2


def test_reorder_and_remove_change_saved_order(app, db):
    editor = editor_for(db)
    editor.name.setText("Lecture")
    for title in ("B", "C"):
        editor.add_row()
    for row, title in zip(editor.rows, "ABC"):
        row.title.setText(title)
    editor.move_row(editor.rows[2], -1)   # A C B
    editor.rows[0].down.click()           # C A B
    editor.rows[1].remove.click()         # C B
    assert [s.title for s in editor.sections()] == ["C", "B"]
    assert not editor.rows[0].up.isEnabled() and not editor.rows[-1].down.isEnabled()
    editor.save()
    assert [s["title"] for s in db.get_template(editor.saved_id)["sections"]] == ["C", "B"]


def test_limits_disable_save_with_message(app, db):
    editor = editor_for(db)
    editor.name.setText("Standup")
    row = editor.rows[0]
    row.title.setText("Notes")
    row.instruction.setText("word " * 51)
    assert not editor.save_button.isEnabled()
    assert editor.problem.text() == "Shorten the instruction of section 1 to 50 words or fewer."
    assert "51/50 words" in row.counter.text() and "#E06C6C" in row.counter.text()
    row.instruction.setText("x" * 400)
    assert len(row.instruction.text()) == 300  # stops accepting text past the limit
    row.instruction.setText("Short.")
    assert editor.save_button.isEnabled()
    editor.name.setText("One two three four five")
    assert editor.problem.text() == "Shorten the template name to 4 words or fewer."
    assert not editor.save_button.isEnabled()
    editor.name.setText("Standup")
    for _ in range(MAX_SECTIONS + 2):
        editor.add_row()
    assert len(editor.rows) == MAX_SECTIONS and not editor.add_button.isEnabled()


def test_long_migrated_text_is_shown_whole_and_must_be_shortened(app, db):
    long = "Explain every concept in detail. " * 30
    editor = editor_for(db, {"id": 7, "name": "Old", "icon": "", "instructions": long, "builtin": None,
                             "sections": [{"title": "Notes", "instruction": "", "kind": "text"}]})
    assert editor.guidance.toPlainText() == long
    assert "Shorten this to save" in editor.guidance_counter.text()
    assert not editor.save_button.isEnabled()


def test_builtin_is_read_only_until_duplicated(app, db):
    builtin = db.list_templates()[0]
    editor = editor_for(db, builtin)
    assert editor.name.isReadOnly()
    assert not editor.save_button.isVisibleTo(editor) and editor.duplicate_button.isVisibleTo(editor)
    assert not editor.add_button.isEnabled()
    assert all(row.title.isReadOnly() for row in editor.rows)
    editor.duplicate()
    assert not editor.name.isReadOnly() and editor.save_button.isVisibleTo(editor)
    assert editor.name.text() == "Chronicle default copy"
    editor.save()
    copy = db.get_template(editor.saved_id)
    assert copy["builtin"] is None and copy["sections"] == builtin["sections"]
    with pytest.raises(ValueError):
        db.save_template(copy, builtin["id"])


def test_reuse_from_other_template_and_round_trip(app, db):
    other = db.save_template({"name": "Standup", "sections": [{"title": "Blockers", "instruction": "List them."}]})
    editor = editor_for(db)
    editor.name.setText("Retro")
    editor.rows[0].title.setText("Wins")
    reuse(editor, "Blockers")
    assert editor.rows[-1].instruction.text() == "List them."
    editor.save()
    saved = db.get_template(editor.saved_id)
    reopened = editor_for(db, saved)
    assert reopened.values()["sections"] == saved["sections"]
    assert other != editor.saved_id
