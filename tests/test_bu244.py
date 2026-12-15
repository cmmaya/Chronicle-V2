"""BU244 actual explorer navigation, filtering, capture isolation and render evidence."""
import os
from datetime import datetime, timedelta
from pathlib import Path
import pytest
from PySide6.QtCore import Qt, QMimeData, QPointF
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QToolButton
from src.app import theme
from src.app.workspace.sessions import matching_sessions, LAYOUT_PREF, SESSION_MIME, SessionsExplorer
from test_bu224 import app, host


@pytest.fixture(autouse=True)
def desktop(app):
    previous = theme._active
    theme.activate(os.environ.get('BU244_RENDER_MODE', 'light'))
    yield
    theme._active = previous


def fixture_sessions(host, count=4):
    db = host.session_manager.db
    folder = db.create_folder('Computer science', color='#63766A', kind='course')
    other = db.create_folder('Project Chronicle', kind='project')
    ids = []
    for i in range(count):
        sid = db.create_session(['Algorithms · Stable sorting', 'Architecture review', 'Calculus · Integration', 'Unfiled seminar'][i % 4], datetime.now() - timedelta(days=i))
        db.update_session(sid, end_time=(datetime.now() - timedelta(days=i) + timedelta(minutes=48)).timestamp(), status='completed')
        if i % 4 != 3:
            db.set_session_folder(sid, folder if i % 4 in (0, 2) else other)
        if i % 4 in (0, 1):
            db.add_transcript(sid, datetime.now(), 'Stable algorithms preserve equal keys.', 'microphone')
        if i % 4 == 0:
            db.add_summary(sid, 'overview', 'Stable sorting and complexity bounds.', 'fixture')
        ids.append(sid)
    host._show_workspace('sessions')
    return ids, folder, other


def visible(explorer):
    return [explorer.items.item(i).data(Qt.UserRole) for i in range(explorer.items.count())]


@pytest.mark.parametrize('layout', ['list', 'cards'])
def test_shared_folder_search_status_and_no_unfiled(host, app, layout):
    ids, folder, _ = fixture_sessions(host)
    e = host.sessions_explorer
    folders = e.folders
    e.set_layout(layout)
    assert e.folders is folders
    assert visible(e) == ids
    assert [folders.item(i).data(Qt.UserRole) for i in range(folders.count())] == ['all', folder, folder + 1]
    assert not any('Unfiled' in folders.item(i).text() for i in range(folders.count()))
    folders.setCurrentRow(1)
    assert visible(e) == [ids[0], ids[2]]
    e.search.setText('CALCULUS')
    assert visible(e) == [ids[2]]
    e.status.setCurrentIndex(1)
    assert visible(e) == [] and e.message.isVisibleTo(e)
    e.search.clear()
    assert visible(e) == [ids[0]]
    e.status.setCurrentIndex(2)
    assert visible(e) == [ids[0]]
    e.folders.setCurrentRow(0)
    e.status.setCurrentIndex(0)
    assert ids[3] in visible(e)


def test_live_pin_matches_first_stale_flags_do_not_pin():
    rows = [dict(id=1, name='Older lecture', start_time=1, folder_id=8, transcription_status='none'),
            dict(id=2, name='New lecture', start_time=3, folder_id=9, transcription_status='transcribed', status='active'),
            dict(id=3, name='Other lecture', start_time=2, folder_id=None, transcription_status='transcribed')]
    assert [s['id'] for s in matching_sessions(rows)] == [2, 3, 1]
    assert [s['id'] for s in matching_sessions(rows, live=(1, 'recording'))] == [1, 2, 3]
    assert [s['id'] for s in matching_sessions(rows, folder=9, live=(1, 'recording'))] == [2]
    assert [s['id'] for s in matching_sessions(rows, status='transcribed', live=(1, 'paused'))] == [2, 3]
    assert matching_sessions(rows, name='missing', live=(1, 'recording')) == []


def test_round_trip_retains_dock_draft_scope_capture_and_browse_state(host, app):
    ids, folder, _ = fixture_sessions(host, 24)
    host._show_workspace('chat')
    host._switch_scope_to_specific(ids[0])
    host.question_input.setPlainText('Keep my unsent comparison')
    host.dock_workspace.arrange('Transcript', 'right', False)
    host.session_manager.start_session('Independent live capture')
    active = host.session_manager.get_active_session()
    host._show_workspace('sessions')
    e = host.sessions_explorer
    e.folders.setCurrentRow(1)
    e.search.setText('Algorithms')
    e.set_layout('cards')
    e.select(ids[0])
    state = host.dock_workspace.state()
    host._show_workspace('chat')
    host._show_workspace('sessions')
    assert e.folder == folder and e.search.text() == 'Algorithms'
    assert host.question_input.toPlainText() == 'Keep my unsent comparison'
    assert host._scoped_session_id() == ids[0]
    assert host.dock_workspace.state() == state
    assert host.session_manager.get_active_session() is active
    assert active.id not in visible(e)
    e.folders.setCurrentRow(0)
    e.search.clear()
    assert visible(e)[0] == active.id
    host.session_manager.current.status = 'paused'
    e.tick()
    assert visible(e)[0] == active.id
    assert 'paused' in e.tiles[active.id].meta.text()


def test_open_and_return_reset_browsing_only_and_remember_layout(host, app):
    ids, folder, _ = fixture_sessions(host, 36)
    e = host.sessions_explorer
    host.resize(1440, 960)
    host.show()
    e.set_layout('cards')
    e.folders.setCurrentRow(1)
    e.search.setText('Algorithms')
    e.status.setCurrentIndex(2)
    QTest.qWait(40)
    e.items.verticalScrollBar().setValue(e.items.verticalScrollBar().maximum())
    e.open_session(ids[0])
    assert host._workspace_name == 'chat'
    host._show_workspace('sessions')
    QTest.qWait(40)
    assert e.folder == 'all' and e.search.text() == '' and e.status.currentData() == 'all'
    assert e.items.verticalScrollBar().value() == 0
    assert e.items.currentItem() is None
    assert e.layout_buttons['cards'].isChecked()
    assert host._get_preference(LAYOUT_PREF) == 'cards'
    replacement = SessionsExplorer(host)
    assert replacement.layout_buttons['cards'].isChecked()
    replacement.deleteLater()



def test_plain_navigation_preserves_explorer_scroll(host, app):
    fixture_sessions(host, 60)
    host.resize(1440, 960)
    host.show()
    e = host.sessions_explorer
    QTest.qWait(40)
    bar = e.items.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    scroll = bar.value()
    assert scroll > 0
    host._show_workspace('chat')
    host._show_workspace('sessions')
    QTest.qWait(40)
    assert bar.value() == scroll

def test_content_search_and_actions_are_independent(host, app, monkeypatch):
    ids, _, _ = fixture_sessions(host)
    e = host.sessions_explorer
    calls = []
    monkeypatch.setattr(host, '_open_search_dialog', lambda: calls.append('search'))
    e.search.setText('does not exist')
    e.status.setCurrentIndex(2)
    next(b for b in e.findChildren(QPushButton) if b.text() == 'Search content…').click()
    assert calls == ['search']
    assert e.search.text() == 'does not exist' and e.status.currentData() == 'summarized'
    e.reset()
    tile = e.tiles[ids[0]]
    manager = host.session_manager
    monkeypatch.setattr(manager, 'is_diarizing', lambda sid: False, raising=False)
    monkeypatch.setattr(manager, 'session_has_audio', lambda sid: True, raising=False)
    menu = host._build_session_actions_menu(tile.session, tile, e, None)
    labels = [a.text() for a in menu.actions()]
    for label in ['View summary', 'View screenshots', 'Documents…', 'Action items…', 'Study…', 'Export…', 'Move to folder', 'Tags…', 'Rename…', 'Resume', 'Delete session']:
        assert label in labels
    menu.deleteLater()



def test_transcript_content_hit_opens_visible_pane_outside_name_filter(host, app):
    ids, _, _ = fixture_sessions(host)
    host.show()
    e = host.sessions_explorer
    e.search.setText('No title matches')
    host._open_transcript_hit(ids[0], 'Stable algorithms preserve equal keys.', 'stable')
    QTest.qWait(120)
    assert host._workspace_name == 'chat'
    assert host._scoped_session_id() == ids[0]
    assert 'Transcript' in host.dock_workspace.views
    assert host.right_shell.isVisible()
    host._show_workspace('sessions')
    assert not e.search.text()

def test_folder_move_drag_target_delete_fallback_and_job_feedback(host, app):
    ids, folder, other = fixture_sessions(host)
    e = host.sessions_explorer
    host.show()
    QTest.qWait(30)
    data = QMimeData()
    data.setData(SESSION_MIME, str(ids[3]).encode())
    point = e.folders.visualItemRect(e.folders.item(1)).center()
    event = QDropEvent(QPointF(point), Qt.MoveAction, data, Qt.LeftButton, Qt.NoModifier)
    e.folders.dropEvent(event)
    QTest.qWait(20)
    assert event.isAccepted()
    assert host.session_manager.db.get_session(ids[3])['folder_id'] == folder
    e.folders.setCurrentRow(1)
    host.session_manager.db.delete_folder(folder)
    host._on_folders_changed()
    assert e.folder == 'all' and ids[3] in visible(e)
    e._mark_busy(ids[3], 'transcript_chip', 'Transcribing 42%')
    e.reload()
    assert '42%' in e.tiles[ids[3]].transcript_chip.text()
    e._clear_busy(ids[3])
    e.reload()
    assert '42%' not in e.tiles[ids[3]].transcript_chip.text()



def test_tag_chips_filter_with_folder_and_reset(host, app):
    ids, folder, _ = fixture_sessions(host)
    db = host.session_manager.db
    tag = db.create_tag('exam')
    db.add_session_tag(ids[0], tag)
    e = host.sessions_explorer
    e.reload()
    chip = next(b for b in e.tiles[ids[0]].findChildren(QToolButton) if b.text() == '#exam')
    chip.click()
    assert visible(e) == [ids[0]]
    e.folders.setCurrentRow(2)
    assert visible(e) == []
    e.tag_filter.click()
    assert visible(e) == [ids[1]]
    e.set_tag(dict(id=tag, name='exam'))
    e.reset()
    assert e.tag is None and not e.tag_filter.isVisibleTo(e)
    assert visible(e) == ids

def test_keyboard_open_does_not_change_capture(host, app):
    ids, _, _ = fixture_sessions(host)
    host.session_manager.start_session('Still recording')
    active = host.session_manager.get_active_session()
    e = host.sessions_explorer
    e.items.setCurrentRow(1)
    selected = e.items.currentItem().data(Qt.UserRole)
    QTest.keyClick(e.items, Qt.Key_Return)
    assert host._workspace_name == 'chat'
    assert host._scoped_session_id() == selected
    assert host.session_manager.get_active_session() is active


@pytest.mark.skipif(not os.environ.get('BU244_RENDER_MODE'), reason='Explicit startup theme render only')
def test_render_explorer(host, app):
    target = Path('src/app/workspace/validation/bu244-renders')
    target.mkdir(parents=True, exist_ok=True)
    mode = os.environ['BU244_RENDER_MODE']
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())
    ids, folder, _ = fixture_sessions(host, 12)
    tag = host.session_manager.db.create_tag('study')
    host.session_manager.db.add_session_tag(ids[0], tag)
    host.session_manager.start_session('Design review · live recording')
    host.session_manager.db.update_session(host.session_manager.current.id, start_time=(datetime.now() - timedelta(days=4)).timestamp())
    e = host.sessions_explorer
    e.reload()
    host._refresh_recording_indicator()
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    host.show()
    def save(name):
        QTest.qWait(100)
        assert host.grab().save(str(target / f'{mode}-{name}.png'))
    e.select(ids[0])
    save('list-recording')
    e.set_layout('cards')
    save('cards-recording')
    e.folders.setCurrentRow(1)
    e.status.setCurrentIndex(2)
    e.search.setText('Algorithms')
    save('filtered-cards')
    e.set_layout('list')
    save('filtered-list')
    e.search.setText('No such lecture')
    save('no-matches')
    host.session_manager.stop_session()
    host._refresh_recording_indicator()
    for session in host.session_manager.db.list_sessions():
        host.session_manager.db.delete_session(session['id'])
    e.reset()
    save('empty')
