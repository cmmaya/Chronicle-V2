"""BU242 runtime navigation/scope regression coverage and actual-widget renders."""
import os
from pathlib import Path
from datetime import datetime
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit
from src.app import theme
from src.app.settings_dialog import SettingsDialog
from test_bu224 import app, host


@pytest.fixture(autouse=True)
def desktop_mode(app, monkeypatch):
    palette, stylesheet = app.palette(), app.styleSheet()
    previous = theme._active
    theme.activate(os.environ.get("BU242_RENDER_MODE", "light"))
    yield
    theme._active = previous
    app.setPalette(palette)
    app.setStyleSheet(stylesheet)


def session(host, name):
    return host.session_manager.db.create_session(name, datetime.now())


def test_scope_cycle_saved_chat_and_recording(host, app):
    db = host.session_manager.db
    sid = session(host, 'Past lecture')
    conv = db.create_conversation(sid, 'Exam review')
    db.add_message(conv, 'user', 'What was discussed?')
    host._clear_scope()
    assert host._scope_label.text() == 'Scope: Any session'
    assert host.scope_combo.currentData() == 'any'
    host._switch_scope_to_specific(sid)
    assert host._scope_label.text() == 'Scope: Past lecture'
    host.session_manager.start_session('Live meeting')
    active = host.session_manager.get_active_session()
    host._sync_companion()
    companion_session = host._companion_bridge._session_id
    host._clear_scope()
    assert host._selected_session_id is None
    assert host.scope_combo.currentData() == 'any'
    assert host._scope_label.text() == 'Scope: Any session'
    host._load_conversation(conv)
    assert host._selected_session_id == sid
    assert host.scope_combo.currentData() == 'current'
    assert host.chat_name_label.text() == 'Exam review'
    assert host._scope_label.text() == 'Scope: Past lecture'
    assert host.session_manager.get_active_session() is active
    assert host._companion_bridge._session_id == companion_session
    host._refresh_recording_indicator()
    assert 'Live meeting' in host.recording_indicator.text()
    assert 'Recording' in host.recording_indicator.text()
    any_chat = db.create_conversation(None, 'Across lectures')
    host._load_conversation(any_chat)
    assert host._scope_label.text() == 'Scope: Any session'
    assert host.scope_combo.currentData() == 'any'


def test_round_trip_preserves_live_widgets(host, app):
    sid = session(host, 'Lecture')
    host._switch_scope_to_specific(sid)
    host._add_message_to_conversation('user', 'Question')
    host.question_input.setPlainText('unsent question')
    container = host._answer_container
    host.show()
    app.processEvents()
    scroll = host._answer_scroll_area.verticalScrollBar().value()
    right = not host.right_shell.isHidden()
    host._show_workspace('sessions')
    host.workspace_session_search.setText('Lecture')
    host.workspace_sessions.setCurrentRow(0)
    assert host._selected_session_id == sid
    host._show_workspace('chat')
    assert host._answer_container is container
    assert host.question_input.toPlainText() == 'unsent question'
    assert host._answer_scroll_area.verticalScrollBar().value() == scroll
    assert (not host.right_shell.isHidden()) == right
    assert host.chat_workspace_button.isChecked()


def test_all_conversations_selected_first_and_drafts(host, app):
    db = host.session_manager.db
    sid = session(host, 'Lecture')
    first = db.create_conversation(sid, 'First')
    second = db.create_conversation(None, 'Second')
    db.add_message(first, 'user', 'First question')
    host._switch_scope_to_specific(sid)
    host._load_past_conversations()
    assert host.conversations_list.count() == 2
    assert host.conversations_list.item(0).data(Qt.UserRole) == first
    host._load_conversation(first)
    host.question_input.setPlainText('First draft')
    host._load_conversation(second)
    assert host.question_input.toPlainText() == ''
    host.question_input.setPlainText('Second draft')
    host._load_conversation(first)
    app.processEvents()
    assert host.question_input.toPlainText() == 'First draft'
    host._load_conversation(second)
    assert host.question_input.toPlainText() == 'Second draft'


def test_saved_chat_restores_reading_position_and_split(host, app):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QSplitter
    db = host.session_manager.db
    first = db.create_conversation(None, 'Long conversation')
    second = db.create_conversation(None, 'Other conversation')
    for i in range(35):
        db.add_message(first, 'assistant', f'Answer {i}: ' + 'Meeting context and decisions. ' * 10)
    host.setWindowState(Qt.WindowNoState)
    host.resize(1200, 800)
    host.show()
    host._load_conversation(first)
    QTest.qWait(80)
    bar = host._answer_scroll_area.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum() // 3)
    expected = bar.value()
    splitters = host.findChildren(QSplitter)
    assert splitters, "Exercise an actual existing pane splitter"
    states = [splitter.saveState() for splitter in splitters]
    host._load_conversation(second)
    host._load_conversation(first)
    QTest.qWait(80)
    assert bar.value() == expected
    assert [splitter.saveState() for splitter in splitters] == states


def test_any_scope_query_during_recording(host, app, monkeypatch):
    from PySide6.QtTest import QTest
    host.session_manager.start_session('Live')
    host._clear_scope()
    called = []
    monkeypatch.setattr(host, '_run_assistant_query', lambda **kw: called.append(kw))
    host.question_input.setPlainText('Find deadlines across my sessions')
    host._on_ask_clicked()
    QTest.qWait(80)
    assert called[0]['explicit_scope'] == 'any_session'
    assert called[0]['selected_session_id'] is None


def test_general_greeting_updates_home(host, app):
    dialog = SettingsDialog(host)
    fields = {f.accessibleName(): f for f in dialog.findChildren(QLineEdit)}
    name = fields['Chat home name']
    greeting = fields['Chat home greeting']
    name.setText('Moncho')
    name.editingFinished.emit()
    greeting.setText('what shall we explore?')
    greeting.editingFinished.emit()
    assert host._empty_chat_heading.text() == 'Hi Moncho, what shall we explore?'
    assert host._get_preference('home_display_name') == 'Moncho'
    dialog.close()


@pytest.mark.skipif(not os.environ.get("BU242_RENDER_MODE"), reason="Explicit startup-order render run only")
def test_render_main_workspace(host, app):
    mode = os.environ.get('BU242_RENDER_MODE', 'light')
    theme._active = mode
    target = Path(os.environ.get('BU242_RENDER_DIR', '/tmp/chronicle-bu242-renders'))
    target.mkdir(exist_ok=True, parents=True)
    host.setStyleSheet(theme.remap(host.styleSheet()))
    host._set_preference('home_display_name', 'Moncho')
    host._refresh_home_greeting()
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    host.show()
    def save(state):
        from PySide6.QtTest import QTest
        QTest.qWait(80)
        app.processEvents()
        if "recording" in state:
            host._refresh_recording_indicator()
            assert host.session_manager.get_active_session() is not None
            assert "Recording" in host.recording_indicator.text()
            app.processEvents()
        assert host.grab().save(str(target / f'{mode}-{state}.png'))
    save('home')
    sid = session(host, 'Algorithms · Lecture 12')
    conv = host.session_manager.db.create_conversation(sid, 'Stable sorting')
    host.session_manager.db.add_message(conv, 'user', 'Why use a stable sort?')
    host.session_manager.db.add_message(conv, 'assistant', 'Equal keys keep their original order. This makes repeated sorting predictable.')
    host._load_conversation(conv)
    host.question_input.setPlainText('Compare this with merge sort')
    save('conversation')
    host.session_manager.start_session('Live design review')
    host._show_workspace('sessions')
    save('sessions-recording')
    host._show_workspace('chat')
    save('chat-return-recording')
    host._clear_scope()
    save('any-session-recording')
