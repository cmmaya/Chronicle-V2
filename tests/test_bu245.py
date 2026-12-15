"""BU245 overview persistence and navigation contracts."""
import sqlite3
from datetime import datetime
from src.storage.database import Database, SCHEMA_VERSION


def test_description_migrates_schema16_without_losing_session(tmp_path):
    path = tmp_path / 'old.db'
    db = Database(str(path)); db.connect()
    sid = db.create_session('Existing meeting', datetime.now())
    db.disconnect()
    with sqlite3.connect(path) as con:
        con.execute('ALTER TABLE sessions DROP COLUMN description')
        con.execute('PRAGMA user_version = 16')
    db = Database(str(path)); db.connect()
    assert db.get_session(sid)['description'] == ''
    db.update_session(sid, description='My meeting context')
    db.disconnect()
    db = Database(str(path)); db.connect()
    assert db.get_session(sid)['description'] == 'My meeting context'
    assert db.get_session(sid)['name'] == 'Existing meeting'
    assert db.connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
    db.disconnect()

import os
from pathlib import Path
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QPushButton
from src.app import theme
# Explicit render processes activate before importing window-dependent fixtures.
if os.environ.get('BU245_RENDER_MODE'):
    theme.activate(os.environ['BU245_RENDER_MODE'])
from test_bu224 import app, host


@pytest.fixture(autouse=True)
def jobs(host, monkeypatch):
    def submit(_name, fn, done):
        try: result = fn()
        except Exception as error: done(None, error)
        else: done(result, None)
    monkeypatch.setattr(host.session_manager, 'submit_job', submit, raising=False)


@pytest.fixture(autouse=True)
def desktop(app):
    previous = theme._active
    theme.activate(os.environ.get('BU245_RENDER_MODE', 'light'))
    yield
    theme._active = previous


def overview(host, app, conversations=4):
    db = host.session_manager.db
    sid = db.create_session('Chronicle API review', datetime.now())
    db.update_session(sid, end_time=datetime.now().timestamp() + 2700, status='completed', description='Review local-first search and the next release.')
    db.add_transcript(sid, datetime.now(), 'Search should remain local, fast and easy to understand.', 'microphone')
    db.add_summary(sid, 'overview', '## Overview\nWe reviewed local search and a clearer session workflow.\n\n## Key Points\n- Keep data local.\n- Make source navigation easy.', 'fixture')
    db.save_session_notes(sid, [{'block_id': f'fixture-{i}', 'text': text, 'timestamp': int(datetime.now().timestamp())} for i, text in enumerate(['## Implementation notes', 'Confirm ownership of search indexing.', '- Review source navigation before release.'])])
    db.add_session_document(sid, 'API design notes.md', 'md', 120, 'The API keeps meeting data local and searchable.')
    db.add_session_document(sid, 'Release checklist.txt', 'txt', 160, 'Review source navigation and export before release.')
    for i in range(conversations):
        cid = db.create_conversation(sid, f'Review conversation {i + 1}')
        db.add_message(cid, 'user', 'What should we review next?')
        db.add_message(cid, 'assistant', 'The source navigation and local search.')
    host.show()
    host.setWindowState(Qt.WindowNoState)
    host.resize(1440, 960)
    app.processEvents()
    host._show_workspace('sessions')
    host.sessions_explorer.open_session(sid)
    QTest.qWait(80)
    app.processEvents()
    return host.session_overview


def test_description_explicit_persistent_edit(host, app, monkeypatch):
    o = overview(host, app)
    monkeypatch.setattr(QInputDialog, 'getMultiLineText', lambda *args: ('Changed description', False))
    o.edit.click()
    assert host.session_manager.db.get_session(o.sid)['description'] == o.row['description']
    monkeypatch.setattr(QInputDialog, 'getMultiLineText', lambda *args: ('Changed description', True))
    o.edit.click()
    assert host.session_manager.db.get_session(o.sid)['description'] == 'Changed description'
    assert o.description.text() == 'Changed description'


def test_all_sources_back_same_overview_draft_notes_and_dock(host, app):
    o = overview(host, app)
    o.composer.setPlainText('Unsent overview question')
    dock = host.dock_workspace
    dock.apply(['Notes', 'Transcript'])
    state = dock.state()
    original = o.overview
    for source in ('Summary', 'Notes', 'Transcript', 'Documents'):
        o.scroll.verticalScrollBar().setValue(o.scroll.verticalScrollBar().maximum())
        position = o.scroll.verticalScrollBar().value()
        o.open_source(source); app.processEvents()
        assert o.pages.currentWidget() is o.detail
        assert not o.composer.isVisibleTo(o)
        if source == 'Notes':
            host._workspace_notes.focus_editor()
            QTest.qWait(150)
            host._workspace_notes.editor.setPlainText('Retained notes draft')
        o.back(); app.processEvents()
        assert o.pages.currentWidget() is original
        assert o.composer.toPlainText() == 'Unsent overview question'
        assert o.scroll.verticalScrollBar().value() == position
        assert QApplication.focusWidget() is o.openers[source]
        assert dock.state()[0] == state[0]
    assert 'Retained notes draft' in o.source_text('Notes')
    assert host.session_manager.get_active_session() is None


@pytest.mark.parametrize('count', [0, 1, 4, 40])
def test_history_modal_keyboard_focus_restore_sizes(host, app, count):
    o = overview(host, app, count)
    o.composer.setPlainText('Keep draft')
    o.history_button.setFocus(); o.show_history(); app.processEvents()
    d = o.history_dialog
    assert d.isModal() and not (d.windowFlags() & Qt.WindowTitleHint)
    assert d.rows.count() == count
    assert d.height() <= host.height() - 64
    if count == 4: assert d.height() == 460
    if count == 1: assert d.height() < 460
    if count == 40: assert d.rows.verticalScrollBar().maximum() > 0
    for _ in range(12):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
        assert d.isAncestorOf(QApplication.focusWidget())
    # The backdrop has no close action and cannot activate Edit.
    QTest.mouseClick(d._scrim, Qt.LeftButton)
    assert d.isVisible()
    QTest.keyClick(d, Qt.Key_Escape); app.processEvents()
    assert o.pages.currentWidget() is o.overview
    assert o.composer.toPlainText() == 'Keep draft'
    assert QApplication.focusWidget() is o.history_button


def test_history_enter_restores_saved_chat_and_draft(host, app):
    o = overview(host, app)
    cid = o.conversations()[0]['id']
    host._load_conversation(cid)
    host.question_input.setPlainText('Retained chat draft')
    host._on_new_chat_clicked()
    host._show_workspace('overview')
    o.show_history(); app.processEvents()
    QTest.keyClick(o.history_dialog.rows, Qt.Key_Return); app.processEvents()
    assert host._current_conversation_id == cid
    assert host._scoped_session_id() == o.sid
    assert host.question_input.toPlainText() == 'Retained chat draft'
    assert host._workspace_name == 'chat'


def test_send_starts_new_scoped_chat_and_empty_send_is_inert(host, app, monkeypatch):
    o = overview(host, app)
    host._load_conversation(o.conversations()[0]['id'])
    host._show_workspace('overview')
    sent = []
    monkeypatch.setattr(host, '_on_ask_clicked', lambda: sent.append((host._current_conversation_id, host._scoped_session_id(), host.question_input.toPlainText())))
    o.ask(); assert sent == []
    o.composer.setPlainText('Ask this session')
    o.ask()
    assert sent == [(None, o.sid, 'Ask this session')]
    assert o.composer.toPlainText() == ''


def test_missing_processing_and_summary_menu(host, app):
    o = overview(host, app)
    db = o.db
    db.connection.execute('DELETE FROM summaries WHERE session_id = ?', (o.sid,)); db.connection.execute('DELETE FROM transcripts WHERE session_id = ?', (o.sid,)); db.connection.commit()
    assert 'No summary yet' in o.source_text('Summary')
    assert 'No transcript yet' in o.source_text('Transcript')
    db.update_session(o.sid, summary_status='processing', transcription_status='processing')
    assert 'Generating' in o.source_text('Summary')
    assert 'Transcribing' in o.source_text('Transcript')
    db.update_session(o.sid, summary_status='failed', transcription_status='failed')
    assert 'failed' in o.source_text('Summary') and 'failed' in o.source_text('Transcript')
    assert [a.text() for a in o.summary_button.menu().actions()] == ['Template', 'Regenerate…', 'Previous version', 'Reading', '', 'Export…', 'Action items']


def test_library_reset_and_capture_unchanged(host, app):
    o = overview(host, app)
    host.session_manager.start_session('Live capture')
    active = host.session_manager.get_active_session()
    o.open_source('Transcript'); o.back()
    host._show_workspace('sessions')
    assert host.sessions_explorer.search.text() == ''
    assert host.session_manager.get_active_session() is active


@pytest.mark.skipif(not os.environ.get('BU245_RENDER_MODE'), reason='explicit actual-theme evidence process')
def test_actual_theme_renders(host, app):
    app.setPalette(theme.app_palette())
    app.setStyleSheet(theme.app_wide_qss())
    o = overview(host, app)
    mode = os.environ['BU245_RENDER_MODE']
    target = Path('src/app/workspace/validation/bu245-renders'); target.mkdir(parents=True, exist_ok=True)
    def capture(name):
        QTest.qWait(90); app.processEvents()
        pixmap = host.grab()
        if name.startswith('history'):
            from PySide6.QtGui import QPainter
            dialog = o.history_dialog
            painter = QPainter(pixmap)
            painter.drawPixmap(host.mapFromGlobal(dialog.pos()), dialog.grab())
            painter.end()
        assert pixmap.size().width() == 1440
        assert pixmap.save(str(target / f'{mode}-{name}.png'))
    capture('overview')
    for source in ('Summary', 'Notes', 'Transcript', 'Documents'):
        o.open_source(source); capture(source.lower()); o.back()
    o.show_history(); capture('history'); o.history_dialog.reject()
    for i in range(36): o.db.create_conversation(o.sid, f'Older conversation {i + 5}')
    o.show_history(); capture('history-long'); o.history_dialog.reject()
    empty = o.db.create_session('Prepared · next project review', datetime.now())
    o.db.update_session(empty, status='prepared', description='Preparation material can be added before recording.')
    host._open_session_overview(empty)
    o = host.session_overview
    capture('prepared')
    o.open_source('Summary'); capture('missing-summary'); o.back()
    o.db.update_session(empty, summary_status='processing', transcription_status='processing')
    o.refresh(); capture('processing')


def test_summary_regenerate_retains_version_and_template_and_previous(host, app, monkeypatch):
    o = overview(host, app)
    jobs = []
    monkeypatch.setattr(host.session_manager, 'submit_job', lambda name, fn, done: jobs.append((name, fn, done)))
    template = o.db.resolve_summary_template(o.sid)['id']
    monkeypatch.setattr(host.session_manager, 'summarize_with_template', lambda sid, tid: o.db.store_template_summary(sid, tid, 'Regenerated content', 'fixture'), raising=False)
    o.regenerate()
    assert o._summary_busy
    assert 'current version retained' in o.source_text('Summary')
    assert 'local search' in o.source_text('Summary')
    _, work, done = jobs.pop(0)
    result = work(); done(result, None); app.processEvents()
    assert not o._summary_busy
    assert o.db.current_summary(o.sid)['content'] == 'Regenerated content'
    assert o.db.current_summary(o.sid)['summary_type'] == f'template:{template}'
    o.previous_summary()
    assert 'local search' in o.db.current_summary(o.sid)['content']
    assert jobs[-1][0].startswith('index summary')


def test_preview_clean_and_narrow_layout(host, app):
    o = overview(host, app)
    assert '##' not in o.previews['Summary'].text()
    assert '• Keep data local' in o.previews['Summary'].text()
    host.resize(800, 800); QTest.qWait(60)
    assert o._narrow
    assert o._grid.getItemPosition(o._grid.indexOf(o._rail))[:2] == (2, 0)
