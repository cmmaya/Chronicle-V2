"""BU243 retained two-pane workspace, native drop and actual-widget evidence."""
import os
from datetime import datetime
from pathlib import Path
import pytest
from PySide6.QtCore import Qt, QPoint, QPointF, QMimeData
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu
from src.app import theme
from src.app.workspace.docking import MIME
from test_bu224 import app, host


@pytest.fixture(autouse=True)
def desktop(app):
    previous = theme._active
    theme.activate(os.environ.get('BU243_RENDER_MODE', 'light'))
    yield
    theme._active = previous


def select_session(host, name='Algorithms · Lecture 12'):
    sid = host.session_manager.db.create_session(name, datetime.now())
    host._switch_scope_to_specific(sid)
    return sid


@pytest.mark.parametrize('side,equal', [('left', True), ('right', True), ('left', True), ('right', False)])
def test_arrangements_merge_and_retained_content(host, app, side, equal):
    select_session(host)
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    host.question_input.setPlainText('Unsent draft')
    dock = host.dock_workspace
    chat, transcript = host.center_shell, host.right_shell
    assert dock.arrange('Transcript', side, equal)
    app.processEvents()
    assert dock.views == (['Transcript', 'Chat'] if side == 'left' else ['Chat', 'Transcript'])
    sizes = dock.splitter.sizes()
    assert abs(sizes[0] - sizes[1]) <= 2
    dock.select(0, 'Notes')
    assert 'Notes' in dock.views
    assert len(dock.views) == 2
    assert dock.arrange('Transcript', 'full')
    assert dock.views == ['Transcript']
    assert dock.arrange('Chat', 'full')
    assert dock.views == ['Chat']
    assert host.center_shell is chat and host.right_shell is transcript
    assert host.question_input.toPlainText() == 'Unsent draft'


def test_notes_transcript_scope_clear_restore_and_recording(host, app):
    first = select_session(host, 'Past lecture')
    host.session_manager.db.add_transcript(first, datetime.now(), 'Original lecture passage', 'microphone')
    host._switch_scope_to_specific(first)
    assert any('Original lecture passage' in text for text in host._transcription_history)
    dock = host.dock_workspace
    assert dock.arrange('Notes', 'full')
    assert dock.arrange('Transcript', 'right')
    assert dock.views == ['Chat', 'Transcript']
    host.session_manager.start_session('Live independent meeting')
    host._open_companion(view='notes')
    host._sync_companion()
    active = host.session_manager.get_active_session()
    bridge_id = host._companion_bridge._session_id
    second = select_session(host, 'Other lecture')
    host.session_manager.db.add_transcript(second, datetime.now(), 'Other lecture passage', 'microphone')
    host._switch_scope_to_specific(second)
    assert any('Other lecture passage' in text for text in host._transcription_history)
    assert not any('Original lecture passage' in text for text in host._transcription_history)
    assert host._workspace_notes.session_id == second
    assert host._current_display_session_id() == second
    host._clear_scope()
    assert dock.views == ['Chat']
    assert host._workspace_notes.session_id is None
    for tabs in dock.tabs:
        assert not tabs.isTabEnabled(1) and not tabs.isTabEnabled(2)
    assert not dock.arrange('Notes', 'right')
    host._switch_scope_to_specific(first)
    assert dock.views == ['Chat', 'Transcript']
    assert any('Original lecture passage' in text for text in host._transcription_history)
    assert host._workspace_notes.session_id == first
    assert host.session_manager.get_active_session() is active
    assert host._companion_bridge._session_id == bridge_id
    assert host._companion_window.view('notes').session_id == active.id


def test_native_drop_preview_cancel_and_keyboard_layout(host, app):
    select_session(host)
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    host.show()
    QTest.qWait(80)
    dock = host.dock_workspace
    before = dock.state()
    dock.drag_view = 'Transcript'
    dock.show_preview(QPoint(8, 200))
    assert dock.preview.isVisible() and dock.preview_target == ('left', True)
    assert dock.state() == before
    QTest.keyClick(dock, Qt.Key_Escape)
    assert dock.preview_target is None and dock.preview.isHidden()
    mime = QMimeData()
    mime.setData(MIME, b'Transcript')
    for point, expected in [(QPoint(8, 200), ['Transcript', 'Chat']),
                            (QPoint(dock.width() * 2 // 3, 200), ['Chat', 'Transcript']),
                            (QPoint(200, 12), ['Transcript'])]:
        enter = QDragEnterEvent(point, Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        app.sendEvent(dock, enter)
        move = QDragMoveEvent(point, Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        app.sendEvent(dock, move)
        assert dock.preview.isVisible()
        drop = QDropEvent(QPointF(point), Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
        app.sendEvent(dock, drop)
        assert drop.isAccepted() and dock.views == expected
    tabs = dock.tabs[0]
    tabs.setFocus()
    QTest.keyClick(tabs, Qt.Key_Left)  # Transcript -> Notes
    assert dock.views == ['Notes']
    assert not hasattr(dock, 'populate_menu')
    assert all(tab.accessibleName() for tab in dock.tabs)


def test_navigation_conversation_restores_layout_draft_and_scroll(host, app):
    sid = select_session(host)
    db = host.session_manager.db
    first = db.create_conversation(sid, 'First')
    second = db.create_conversation(sid, 'Second')
    for i in range(25):
        db.add_message(first, 'assistant', f'Answer {i}. ' + 'Stable sorting preserves equal keys. ' * 10)
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    host.show()
    host._load_conversation(first)
    host.dock_workspace.arrange('Transcript', 'right', False)
    host.question_input.setPlainText('Draft')
    QTest.qWait(80)
    bar = host._answer_scroll_area.verticalScrollBar()
    bar.setValue(bar.maximum() // 3)
    scroll = bar.value()
    state = host.dock_workspace.state()
    host._show_workspace('sessions')
    host._show_workspace('chat')
    assert host.dock_workspace.state() == state
    host._load_conversation(second)
    host.dock_workspace.arrange('Notes', 'full')
    host._load_conversation(first)
    QTest.qWait(80)
    # Owner correction (2026-12-14): the arrangement follows the latest choice
    # across chats; draft and reading position stay per conversation.
    assert host.dock_workspace.views == ['Notes']
    assert host.question_input.toPlainText() == 'Draft'
    assert bar.value() == scroll


def test_short_answer_uses_reading_width_on_resize(host, app):
    from src.app.pixel_widgets import PixelBubble
    select_session(host)
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    host.show()
    row = host._add_message_to_conversation('assistant', 'Equal keys retain their order.')
    QTest.qWait(50)
    bubble = row.findChild(PixelBubble)
    assert bubble.width() >= 300
    host.dock_workspace.arrange('Transcript', 'right')
    QTest.qWait(50)
    assert 250 < bubble.width() <= row.width()
    assert bubble.width() < 650


def test_browsing_notes_and_companion_same_session_share_latest_edits(host, app):
    from src.app.notepad import SessionNotepad
    host._notepad = SessionNotepad(host.session_manager.db, host)
    sid = select_session(host)
    notes = host._workspace_notes
    primary = host._notepad
    def settled():
        for _ in range(250):
            if not notes._loading and not primary._loading and not notes._jobs and not primary._jobs:
                return
            QTest.qWait(20)
        pytest.fail('Notes database queues did not settle')
    settled()
    assert notes.session_id == primary.session_id == sid
    notes.editor.setPlainText('Workspace edit')
    assert primary.editor.toPlainText() == 'Workspace edit'
    primary.editor.setPlainText('Companion edit')
    assert notes.editor.toPlainText() == 'Companion edit'
    notes.flush()
    primary.flush()
    other = select_session(host, 'Different lecture')
    settled()
    notes.editor.setPlainText('Other session notes')
    host._switch_scope_to_specific(sid)
    settled()
    assert notes.editor.toPlainText() == 'Companion edit'
    notes.flush()
    primary.flush()
    settled()
    assert [row['text'] for row in host.session_manager.db.get_session_notes(sid)] == ['Companion edit']
    assert other != sid


@pytest.mark.skipif(not os.environ.get('BU243_RENDER_MODE'), reason='Explicit startup theme render only')
def test_render_workspace(host, app):
    mode = os.environ['BU243_RENDER_MODE']
    target = Path('docs/validation/bu243-renders')
    target.mkdir(parents=True, exist_ok=True)
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())
    sid = select_session(host)
    db = host.session_manager.db
    conv = db.create_conversation(sid, 'Stable sorting')
    db.add_message(conv, 'user', 'Why use a stable sort?')
    db.add_message(conv, 'assistant', 'Equal keys keep their original order. This makes repeated sorting predictable.')
    host._load_conversation(conv)
    host.question_input.setPlainText('Compare this with merge sort')
    host._on_live_transcription({'session_id': sid, 'source': 'mic', 'text': 'A stable sort preserves the original order of equal keys.'})
    host.setWindowState(Qt.WindowNoState)
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    host.show()
    def save(name):
        QTest.qWait(120)
        assert host.grab().save(str(target / f'{mode}-{name}.png'))
    save('full-chat')
    host.dock_workspace.arrange('Transcript', 'right')
    save('equal-split')
    host.dock_workspace.arrange('Transcript', 'left', False)
    save('compact-left')
    host.dock_workspace.arrange('Notes', 'full')
    host.dock_workspace.arrange('Transcript', 'right')
    save('notes-transcript')
    host.dock_workspace.drag_view = 'Chat'
    host.dock_workspace.show_preview(QPoint(400, 200))
    save('drop-preview')
    host.dock_workspace.cancel_preview()
    host._clear_scope()
    save('cleared-session')


def test_scope_has_folder_choice_and_audio_in_tab_strip(host, app):
    from PySide6.QtWidgets import QComboBox
    host.session_manager.db.create_folder('Scope must stay simple')
    host._refresh_folder_scope_items()
    assert [host.scope_combo.itemData(i) for i in range(host.scope_combo.count())] == ['current', 'any', 'folders']
    select_session(host)
    assert host.scope_combo.itemText(0) == 'Current session'
    grid = host.workspace_header.layout()
    assert grid.itemAtPosition(0, 0).layout().itemAt(0).widget().findChild(QComboBox) is host.scope_combo
    assert grid.itemAtPosition(1, 0) is None
    assert host._mute_row.parent() is host.dock_workspace.tabs[0]


@pytest.mark.parametrize('views', [['Chat'], ['Chat', 'Transcript'], ['Notes', 'Chat']])
def test_layout_is_shared_across_chats_and_escape_home(host, app, views):
    sid = select_session(host)
    db = host.session_manager.db
    first = db.create_conversation(sid, 'First')
    other_sid = db.create_session('Other session', datetime.now())
    second = db.create_conversation(other_sid, 'Second')
    host._load_conversation(first)
    dock = host.dock_workspace
    dock.apply(views, [700, 400])
    host._load_conversation(second)
    assert dock.views == views
    # A newer choice applies even to a previously visited conversation.
    chosen = ['Chat'] if len(views) == 2 else ['Transcript', 'Chat']
    dock.apply(chosen)
    host._load_conversation(first)
    assert dock.views == chosen
    QTest.keyClick(host, Qt.Key_Escape)
    app.processEvents()
    assert dock.views == ['Chat']
    assert host._current_conversation_id is None
    host._load_conversation(second)
    assert dock.views == chosen
