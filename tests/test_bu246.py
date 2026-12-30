"""Calendar occurrence preparation and recording with fixture events."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest

from src.app.session import Session
from src.app.session_manager import PROCESSING_LIGHT, SessionManager
from src.app.window import _RecordingSessionManager
from src.app.workspace.calendar_session import CalendarOccurrence
from src.storage.database import Database, SCHEMA_VERSION
from test_bu224 import app, host
from tests.test_session_manager_lifecycle import _NoOpDualRecorder, _NoOpScreenshotCapture


EVENT = CalendarOccurrence('google', 'account-1', 'weekly:2026-12-12', 'Weekly review', 'Review the release')


def test_overview_resumes_existing_recording_and_returns_to_sessions(host, app, tmp_path):
    fixture_manager = host.session_manager
    manager = make_manager(tmp_path, read_preferences=host._read_preferences)
    host.session_manager = manager
    host.live_transcription_action.setChecked(False)
    try:
        sid = manager.db.create_session('Existing meeting', datetime.now(), status=Session.STATUS_STOPPED)
        manager.db.add_session_document(sid, 'Agenda.txt', 'txt', 64, 'Release checklist')
        host.show()
        host._open_session_overview(sid)
        app.processEvents()
        overview = host.session_overview
        assert overview.record_button.isVisible()
        assert overview.record_button.text() == 'Resume session'

        overview.record_button.click()
        assert manager.get_active_session().id == sid
        assert [row['id'] for row in manager.db.list_sessions()] == [sid]
        assert manager.db.count_session_documents(sid) == 1
        assert not overview.record_button.isVisible()

        host._on_pause_resume_session()
        assert overview.record_button.isVisible()
        overview.record_button.click()
        assert manager.get_active_session().status == Session.STATUS_ACTIVE

        header = overview.record_button.parentWidget().layout().itemAt(0).layout()
        sessions_button = header.itemAt(header.count() - 1).widget()
        assert sessions_button.text() == 'Sessions'
        sessions_button.click()
        assert host._workspace_name == 'sessions'
        assert manager.get_active_session().id == sid
    finally:
        if manager.get_active_session():
            manager.stop_session(auto_transcribe=False, finalize=False)
        host.session_manager = fixture_manager
        manager.close()


def prepare(db, event=EVENT):
    return db.prepare_calendar_session(*event.identity, event.name, event.description)


def make_manager(folder, *, read_preferences=None):
    options = dict(base_path=str(folder / 'sessions'), db_path=str(folder / 'chronicle.db'))
    if read_preferences is None:
        manager = SessionManager(**options)
    else:
        manager = _RecordingSessionManager(read_preferences=read_preferences, **options)
    manager.dual_recorder_factory = _NoOpDualRecorder
    manager.screenshot_capture_factory = _NoOpScreenshotCapture
    return manager


def test_migration_and_occurrences_are_distinct_and_idempotent(tmp_path):
    path = tmp_path / 'old.db'
    db = Database(str(path))
    db.connect()
    old = db.create_session('Existing meeting', datetime.now(), status=Session.STATUS_STOPPED)
    db.update_session(old, description='Existing description')
    db.disconnect()
    with sqlite3.connect(path) as conn:
        conn.execute('DROP INDEX sessions_calendar_occurrence')
        for column in ('calendar_provider', 'calendar_account', 'calendar_occurrence'):
            conn.execute(f'ALTER TABLE sessions DROP COLUMN {column}')
        conn.execute('PRAGMA user_version = 17')

    db = Database(str(path))
    db.connect()
    try:
        assert db.get_calendar_session(*EVENT.identity) is None
        assert db.get_session(old)['description'] == 'Existing description'
        assert db.connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
        with ThreadPoolExecutor(max_workers=4) as workers:
            assert len(set(workers.map(lambda _: prepare(db), range(8)))) == 1
        sid = prepare(db)
        db.update_session(sid, name='Local title', description='Local description')
        assert prepare(db) == sid
        assert db.get_session(sid)['name'] == 'Local title'
        assert db.get_session(sid)['description'] == 'Local description'
        other = [
            CalendarOccurrence('google', 'account-1', 'weekly:2026-12-19', EVENT.name),
            CalendarOccurrence('google', 'account-2', EVENT.occurrence_id, EVENT.name),
            CalendarOccurrence('outlook', 'account-1', EVENT.occurrence_id, EVENT.name),
        ]
        assert len({sid, *(prepare(db, occurrence) for occurrence in other)}) == 4
        assert len(db.list_sessions()) == 5
    finally:
        db.disconnect()


def test_prepare_survives_restart_and_failed_recording_with_documents(tmp_path):
    manager = make_manager(tmp_path)
    sid = prepare(manager.db)
    manager.db.add_session_document(sid, 'Agenda.txt', 'txt', 64, 'Release checklist')
    assert manager.get_active_session() is None
    assert list((tmp_path / 'sessions').iterdir()) == []
    manager.close()

    attempts = []

    class Recorder(_NoOpDualRecorder):
        def start(self):
            attempts.append('start')
            super().start()
            if attempts == ['start']:
                raise RuntimeError('Recorder failed after opening a stream')

        def stop(self):
            attempts.append('stop')
            return super().stop()

    manager = make_manager(tmp_path)
    manager.dual_recorder_factory = Recorder
    try:
        db = manager.db
        assert db.get_calendar_session(*EVENT.identity)['id'] == sid
        assert db.get_session(sid)['status'] == Session.STATUS_PREPARED
        assert db.get_session(sid)['description'] == EVENT.description
        assert db.list_sessions_needing_finalize() == []
        options = dict(prepared_session_id=sid, processing_mode=PROCESSING_LIGHT)
        with pytest.raises(RuntimeError, match='Recorder failed'):
            manager.start_session(EVENT.name, **options)
        assert attempts == ['start', 'stop']
        assert manager.current_session is None
        assert manager.current_timeline is None
        assert db.get_session(sid)['status'] == Session.STATUS_PREPARED

        session = manager.start_session(EVENT.name, **options)
        assert session.id == sid
        assert session.name == EVENT.name
        assert session.dual_recorder.is_running
        assert manager.current_timeline.session_id == sid
        assert manager.session_processing_mode(sid) == PROCESSING_LIGHT
        assert db.list_session_documents(sid)[0]['name'] == 'Agenda.txt'
        assert db.get_session_documents(sid)[0]['text'] == 'Release checklist'

        with pytest.raises(RuntimeError, match='Stop the current session'):
            manager.start_session(EVENT.name, **options)
        with pytest.raises(RuntimeError, match='Stop the current session'):
            manager.start_session('Unrelated session')
        assert attempts == ['start', 'stop', 'start']
        assert len(db.list_sessions()) == 1
    finally:
        manager.close()


def test_chat_actions_and_overview_reuse_session_and_leave_recording_independent(host, app, tmp_path):
    fixture_manager = host.session_manager
    manager = make_manager(tmp_path, read_preferences=host._read_preferences)
    host.session_manager = manager
    host.live_transcription_action.setChecked(False)
    try:
        host.show()
        host._set_chat_calendar_occurrences([(EVENT, True)])
        row = host.chat_calendar.layout().itemAt(0).widget()
        app.processEvents()
        assert row.prepare_button.isVisible()
        assert manager.db.list_sessions() == []

        row.prepare_button.click()
        overview = host.session_overview
        sid = overview.sid
        assert host._workspace_name == 'overview'
        assert overview.record_button.isVisible()
        assert manager.get_active_session() is None
        row.prepare_button.click()
        assert host.session_overview is overview

        manager.db.add_session_document(sid, 'Agenda.txt', 'txt', 64, 'Release checklist')
        overview.record_button.click()
        assert manager.get_active_session().id == sid
        assert not overview.record_button.isVisible()
        assert manager.db.count_session_documents(sid) == 1

        other = CalendarOccurrence('google', 'account-1', 'other-event', 'Another meeting')
        host._set_chat_calendar_occurrences([(other, True)])
        other_row = host.chat_calendar.layout().itemAt(0).widget()
        other_row.start_button.click()
        assert manager.db.get_calendar_session(*other.identity) is None
        assert manager.get_active_session().id == sid

        other_row.prepare_button.click()
        other_overview = host.session_overview
        assert not other_overview.record_button.isEnabled()
        assert manager.get_active_session().id == sid
        assert manager.get_active_session().dual_recorder.is_running

        manager.stop_session(auto_transcribe=False, finalize=False)
        other_row.start_button.click()
        assert manager.get_active_session().id == other_overview.sid
        assert manager.get_active_session().name == other.name
        manager.stop_session(auto_transcribe=False, finalize=False)

        quick = CalendarOccurrence('google', 'account-1', 'quick-event', 'Quick meeting')
        host._set_chat_calendar_occurrences([(quick, True)])
        quick_row = host.chat_calendar.layout().itemAt(0).widget()
        quick_row.start_button.click()
        quick_sid = manager.get_active_session().id
        assert manager.get_active_session().name == quick.name
        assert host.session_overview.sid == quick_sid
        quick_row.start_button.click()
        assert len(manager.db.list_sessions()) == 3
    finally:
        host._show_workspace('chat')
        host._set_chat_calendar_occurrences([])
        if getattr(host, 'session_overview', None) is not None:
            host.workspace_stack.removeWidget(host.session_overview)
            host.session_overview.deleteLater()
            host.session_overview = None
        host.session_manager = fixture_manager
        manager.close()
