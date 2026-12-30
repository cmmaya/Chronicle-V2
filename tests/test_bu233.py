"""BU233: Settings → Summary page."""

from types import SimpleNamespace
from unittest import mock

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from src.app import settings_dialog as sd
from src.app import templates_dialog
from src.app.templates_dialog import TemplatesPage
from src.storage.database import Database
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


def standup(db):
    return db.save_template({"name": "Standup", "icon": "🗓", "sections": [
        {"title": "Notes", "instruction": "Short."}, {"title": "Deadlines", "kind": "due_dates"}]})


def page_for(db):
    return TemplatesPage(SimpleNamespace(session_manager=SimpleNamespace(db=db)))


def test_page_lists_templates_and_create_adds_one(app, db, monkeypatch):
    template_id = standup(db)
    page = page_for(db)
    texts = [page.library.item(i).text() for i in range(page.library.count())]
    assert texts[0] == "Chronicle default   ·   5 sections   ·   Built-in"
    assert "🗓 Standup   ·   2 sections" in texts
    page.library.setCurrentRow(0)
    assert not page.delete_button.isEnabled()
    page.library.setCurrentRow(texts.index("🗓 Standup   ·   2 sections"))
    assert page.delete_button.isEnabled() and page.selected_id() == template_id

    def fake_exec(editor):
        editor.name.setText("Lecture")
        editor.rows[0].title.setText("Concepts")
        editor.save()
        return editor.result()
    monkeypatch.setattr(templates_dialog.TemplateEditor, "exec", fake_exec)
    page.buttons["Create template"].click()
    assert page.selected()["name"] == "Lecture"
    assert any("Lecture   ·   1 section" == page.library.item(i).text() for i in range(page.library.count()))


def test_defaults_saved_and_reset_when_template_deleted(app, db, monkeypatch):
    template_id = standup(db)
    folder_id = db.create_folder("Calculus II")
    page = page_for(db)
    assert page.global_default.currentData() == db.list_templates()[0]["id"]  # Chronicle default
    assert page.folder_default.currentText() == "Use default template"
    page.global_default.setCurrentIndex(page.global_default.findData(template_id))
    page.global_default.activated.emit(page.global_default.currentIndex())
    page.folder_default.setCurrentIndex(page.folder_default.findData(template_id))
    page.folder_default.activated.emit(page.folder_default.currentIndex())
    assert db.get_default_template_id() == template_id
    assert db.get_folder(folder_id)["default_template_id"] == template_id

    page.refresh(template_id)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    page.buttons["Delete"].click()
    assert db.get_template(template_id) is None
    assert db.get_default_template_id() is None and db.get_folder(folder_id)["default_template_id"] is None
    assert page.notice.text() == ("Standup was deleted. It was used by the default template and the "
                                  "Calculus II folder; those now use Chronicle default.")
    assert page.global_default.currentText() == "Chronicle default"


def test_delete_asks_first(app, db, monkeypatch):
    template_id = standup(db)
    page = page_for(db)
    page.refresh(template_id)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    page.buttons["Delete"].click()
    assert db.get_template(template_id) is not None


def test_auto_summary_switch_and_general_toggle_stay_in_sync(app, db):
    win = SettingsHarness()
    win.session_manager = SimpleNamespace(db=db)
    win.auto_summary_action.setChecked(True)
    with _no_key():
        dialog = sd.SettingsDialog(win)
    assert "Summary" in sd.SettingsDialog.PAGES and "Templates" not in sd.SettingsDialog.PAGES
    dialog.select_page("Summary")
    page = dialog.findChild(TemplatesPage)
    assert page.auto_summary.isChecked() and dialog.summary_toggle.isChecked()

    page.auto_summary.toggle()
    assert not win.auto_summary_action.isChecked()
    assert not dialog.summary_toggle.isChecked()
    dialog.summary_toggle.toggle()
    assert win.auto_summary_action.isChecked() and page.auto_summary.isChecked()
    dialog.close()
    dialog.deleteLater()
    app.processEvents()
