"""BU248 settings drafts and workspace modal interactions."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMessageBox, QPushButton, QToolButton

from src import config
from src.app.settings_dialog import SettingsDialog, _BackgroundWorkCard, _TranscriptionCard
from src.app.templates_dialog import TemplateEditor, TemplatesPage
from src.app.window import SpeakerSettingsDialog
from src.storage.database import Database
from src.summarization.templates import Section
from tests.test_bu128 import SettingsHarness, _no_key


@pytest.fixture
def setup(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("CHRONICLE_DATA_DIR", str(tmp_path))
    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    owner = SettingsHarness()
    owner.session_manager = SimpleNamespace(db=db)
    owner.resize(1100, 750)
    trigger = QPushButton("Settings", owner)
    owner.setCentralWidget(trigger)
    owner.show()
    owner.activateWindow()
    trigger.setFocus()
    app.processEvents()
    monkeypatch.setattr(SettingsDialog, "_start_ai_test", Mock())
    with _no_key():
        editor = SpeakerSettingsDialog(owner)
    editor.open()
    app.processEvents()
    yield app, owner, editor, trigger, db
    owner.hide()
    owner.deleteLater()
    app.processEvents()
    db.disconnect()


def dismiss(editor, path):
    if path == "Close":
        editor.close_button.click()
    elif path == "Escape":
        QTest.keyClick(editor.focusWidget(), Qt.Key_Escape)
    else:
        QTest.mouseClick(editor, Qt.LeftButton, pos=QPoint(2, 2))
    QApplication.processEvents()


def choose(editor, text):
    prompt = editor._dismiss_prompt
    assert prompt is not None
    next(button for button in prompt.buttons() if button.text() == text).click()
    QApplication.processEvents()


def named_line(editor, name):
    return next(line for line in editor.findChildren(QLineEdit) if line.accessibleName() == name)


@pytest.mark.parametrize("path", ["Close", "Escape", "Outside"])
def test_clean_dismissal_restores_focus(setup, path):
    _, owner, editor, trigger, _ = setup
    assert editor.geometry().topLeft() == owner.mapToGlobal(QPoint())
    assert editor.size() == owner.size()
    assert editor.windowFlags() & Qt.FramelessWindowHint
    assert not editor.windowFlags() & Qt.WindowMinimizeButtonHint
    assert not editor.has_unsaved_changes()
    dismiss(editor, path)
    assert not editor.isVisible()
    assert QApplication.focusWidget() is trigger


@pytest.mark.parametrize("path", ["Close", "Escape", "Outside"])
def test_dirty_keep_and_discard(setup, path):
    _, owner, editor, _, _ = setup
    ai_before = config.get_ai_provider()
    editor.ai_service_combo.setCurrentIndex(editor.ai_service_combo.findData("ollama"))
    editor.findChild(_TranscriptionCard).cloud.setChecked(True)
    editor.findChild(_BackgroundWorkCard).priority.toggle()
    editor.findChild(TemplatesPage).describe_screenshots.toggle()
    editor.threshold_slider.setValue(51)
    editor.live_toggle.toggle()
    named_line(editor, "Chat home name").setText("Ari")
    editor.ai_instructions_input.setPlainText("Keep answers concise.")
    assert owner._read_preferences() == {}
    assert config.get_ai_provider() == ai_before
    assert owner.live_transcription_action.isChecked()
    assert owner._vad_threshold == 30
    dismiss(editor, path)
    choose(editor, "Keep editing")
    assert editor.isVisible() and editor.has_unsaved_changes()
    dismiss(editor, path)
    choose(editor, "Discard")
    assert not editor.isVisible()
    assert owner._read_preferences() == {}


@pytest.mark.parametrize("via_prompt", [False, True])
def test_save_merges_draft_and_applies_runtime(setup, via_prompt):
    _, owner, editor, trigger, _ = setup
    owner.session_manager.vad_threshold = 0.3
    owner._refresh_home_greeting = Mock()
    editor.live_toggle.toggle()
    editor.threshold_slider.setValue(57)
    named_line(editor, "Chat home name").setText("  Ari  ")
    owner._write_preferences({"other": "keep"})
    if via_prompt:
        dismiss(editor, "Outside")
        choose(editor, "Save")
    else:
        editor.done_button.click()
        QApplication.processEvents()
    assert not editor.isVisible()
    assert not owner.live_transcription_action.isChecked()
    assert owner.session_manager.vad_threshold == 0.57
    assert owner._read_preferences() == {"other": "keep", "enable_live_transcription": False,
                                         "vad_threshold": 57, "home_display_name": "Ari"}
    owner._refresh_home_greeting.assert_called_once()
    assert QApplication.focusWidget() is trigger
    reopened = SettingsDialog(owner)
    assert reopened.threshold_slider.value() == 57
    assert not reopened.live_toggle.isChecked()
    assert named_line(reopened, "Chat home name").text() == "Ari"


def test_validation_and_write_failure_keep_draft_open(setup, monkeypatch):
    _, owner, editor, _, _ = setup
    pattern = named_line(editor, "Filename pattern")
    pattern.setText("{unknown}")
    dismiss(editor, "Escape")
    choose(editor, "Save")
    assert editor.isVisible()
    assert editor.current_page() == "Library"
    assert editor.focusWidget() is pattern
    assert editor.save_error.isVisible()
    assert owner._read_preferences() == {}
    pattern.setText("{title}")
    with monkeypatch.context() as patch:
        patch.setattr(owner, "_write_preferences", lambda _prefs: False)
        editor.done_button.click()
        assert editor.isVisible() and editor.has_unsaved_changes()
        assert "Could not save" in editor.save_error.text()
    editor.done_button.click()
    assert owner._read_preferences()["export_pattern"] == "{title}"


def test_keyboard_help_and_task_navigation(setup):
    app, _, editor, _, _ = setup
    titles = {editor.PAGE_LABELS.get(page, page) for page in editor.PAGES}
    assert {button.accessibleName() for button in editor.nav_buttons} == titles
    for page in editor.PAGES:
        editor.select_page(page)
        assert editor.current_page() == page
    editor.select_page("General")
    button = next(w for w in editor.findChildren(QToolButton)
                  if w.accessibleName() == "Help for Chat home name")
    button.setFocus()
    app.processEvents()
    assert editor.focusWidget() is button
    assert button.toolTip() and button.accessibleDescription() == button.toolTip()
    QTest.keyClick(button, Qt.Key_Space)
    assert button.isChecked()


def test_template_dirty_escape_validation_and_save(setup, monkeypatch):
    _, owner, editor, _, db = setup
    page = editor.findChild(TemplatesPage)
    editor.select_page("Summary")
    origin = page.library
    origin.setFocus()
    with monkeypatch.context() as patch:
        patch.setattr("src.app.templates_dialog.show_template_error", lambda *_args: None)
        template = TemplateEditor(owner, {}, page)
        template.open()
        QTest.keyClicks(template.name, "New template")
        QTest.keyClick(template.name, Qt.Key_Escape)
        choose(template, "Save")
        assert template.isVisible()
        assert template.saved_id is None
        template.add_row(Section("Highlights", instruction="List the highlights.",
                                 sources=("transcripts",)))
        QTest.mouseClick(template, Qt.LeftButton, pos=QPoint(2, 2))
        choose(template, "Save")
        assert not template.isVisible()
        assert db.get_template(template.saved_id)["name"] == "New template"
        assert QApplication.focusWidget() is origin


def test_retention_confirmation_stages_policy_until_save(setup, monkeypatch):
    _, owner, editor, _, _ = setup
    jobs = []
    owner.session_manager.submit_job = lambda label, work, done: jobs.append(done)
    owner.session_manager.queue_audio_retention = Mock()
    owner._post_to_ui = lambda action: action()
    monkeypatch.setattr(QMessageBox, "question", Mock(return_value=QMessageBox.Yes))
    editor.retention_combo.setCurrentIndex(editor.retention_combo.findData("7_days"))
    assert jobs and not editor.save()
    jobs.pop()(1024, None)
    assert editor.has_unsaved_changes() and owner._read_preferences() == {}
    owner.session_manager.queue_audio_retention.assert_not_called()
    assert editor.save()
    assert owner._read_preferences()["audio_retention"] == "7_days"
    owner.session_manager.queue_audio_retention.assert_called_once_with()


def test_switching_answer_modes_keeps_edits_in_settings_draft(setup):
    _, owner, editor, _, _ = setup
    card = editor.answer_modes_card
    mode_id = card.current().id
    card.name_input.setText("My revised assistant")
    card.list.setCurrentRow(1)
    assert card.current().id != mode_id
    assert owner._read_preferences() == {}
    card.list.setCurrentRow(0)
    assert card.name_input.text() == "My revised assistant"
    card.name_input.clear()
    card.list.setCurrentRow(1)
    assert card.current().id == mode_id
    card.name_input.setText("My final assistant")
    card.list.setCurrentRow(1)
    assert editor.save()
    assert next(mode["name"] for mode in owner._read_preferences()["answer_modes"]
                if mode["id"] == mode_id) == "My final assistant"


def test_quiet_ai_results_do_not_dirty_settings_on_open(setup):
    _, owner, editor, _, _ = setup
    owner._write_preferences({"ai_provider": "ollama"})
    dialog = SettingsDialog(owner)
    dialog._ai_request = (dialog._draft_ai_url("ollama"), True)
    dialog._on_ai_tested("ollama", True, "Connected.", ["local-model"])
    assert dialog.model_combo.findData("local-model") >= 0
    assert not dialog.has_unsaved_changes()
    dialog.model_combo.setCurrentIndex(dialog.model_combo.findData("local-model"))
    assert dialog.draft.changes == {"ai_models": {"ollama": "local-model"}}
    assert "ai_models" not in owner._read_preferences()
    editor.done(0)


def test_remote_ollama_endpoint_requires_explicit_connection_test(setup):
    _, _, editor, _, _ = setup
    editor.ai_service_combo.setCurrentIndex(editor.ai_service_combo.findData("ollama"))
    editor._start_ai_test.reset_mock()
    editor.ai_url_input.setText("https://models.example.test")
    editor._on_ai_url_edited()
    editor._refresh_ai()
    editor._start_ai_test.assert_not_called()
    assert editor.ai_offline_badge.isHidden()
    editor._ai_request = ("http://localhost:11434", True)
    editor._on_ai_tested("ollama", True, "Connected.", ["stale-model"])
    assert editor.model_combo.findData("stale-model") == -1



def test_workspace_layout_menu_is_owned_by_open_settings(setup):
    _, owner, editor, _, _ = setup
    owner._show_workspace = Mock()
    anchor = QPushButton("Arrange workspace panes", editor.surface)
    opened = []

    def populate_menu(menu, _pane):
        opened.append(menu)
        menu.addAction("Close menu")

    owner.dock_workspace = SimpleNamespace(populate_menu=populate_menu)
    owner._show_dock_layout_menu(anchor=anchor)
    assert opened[0].parentWidget() is editor
    opened[0].close()
