import sqlite3
from datetime import datetime, timedelta

import pytest

from src.assistant.tools import AssistantRetrievalTools
from src.storage.database import SCHEMA_VERSION, Database


@pytest.fixture
def db():
    database = Database(':memory:')
    database.connect()
    yield database
    database.disconnect()


def test_folder_crud_and_delete_preserves_session(db):
    folder = db.create_folder(' Calculus ', color='#cc8866', icon='book', kind='course')
    session = db.create_session('Integrals', datetime.now())
    assert db.get_session(session)['folder_id'] is None
    with pytest.raises(sqlite3.IntegrityError):
        db.set_session_folder(session, folder + 1)
    with pytest.raises(sqlite3.IntegrityError):
        db.create_folder('Invalid', kind='unknown')
    db.set_session_folder(session, folder)
    db.update_folder(folder, name='Calculus II', color=None)
    record = db.get_folder(folder)
    assert record['name'] == 'Calculus II'
    assert record['color'] is None
    assert record['icon'] == 'book'
    assert record['kind'] == 'course'
    assert record['created_at'] > 0
    assert db.list_folders() == [record]

    db.add_transcript(session, datetime.now(), 'Integration by parts', 'mic')
    db.delete_folder(folder)
    assert db.get_folder(folder) is None
    assert db.list_folders() == []
    assert db.get_session(session)['folder_id'] is None
    assert db.get_transcripts(session)[0]['text'] == 'Integration by parts'


def test_tags_can_be_reused_renamed_detached_and_deleted(db):
    first = db.create_session('Lecture', datetime.now())
    second = db.create_session('Review', datetime.now())
    tag = db.create_tag('exam')
    db.add_session_tag(first, tag)
    db.add_session_tag(first, tag)
    db.add_session_tag(second, tag)
    db.update_tag(tag, 'Midterm')
    assert db.list_tags(first) == db.list_tags(second) == [{'id': tag, 'name': 'Midterm'}]

    db.remove_session_tag(first, tag)
    assert db.list_tags(first) == []
    with pytest.raises(sqlite3.IntegrityError):
        db.add_session_tag(first, tag + 1)
    db.delete_tag(tag)
    assert db.list_tags() == db.list_tags(second) == []
    assert db.connection.execute('SELECT COUNT(*) FROM session_tags').fetchone()[0] == 0


@pytest.mark.parametrize('delete_method', ['delete_session', 'purge_session'])
def test_session_deletion_removes_tag_links(db, delete_method):
    session = db.create_session('Lecture', datetime.now())
    tag = db.create_tag('exam')
    db.add_session_tag(session, tag)
    getattr(db, delete_method)(session)
    assert db.list_tags(session) == []
    assert db.list_tags() == [{'id': tag, 'name': 'exam'}]


def test_folder_scopes_retrieval_before_applying_limit(db):
    inside = db.create_folder('Inside')
    outside = db.create_folder('Outside')
    now = datetime.now()
    sessions = []
    for folder in (inside, outside, None):
        session = db.create_session('Calculus', now + timedelta(days=len(sessions)))
        sessions.append(session)
        db.set_session_folder(session, folder)
        transcript = db.add_transcript(session, now, 'Calculus on integrals', 'mic')
        db.add_summary(session, 'brief', 'Calculus basics', 'test')
        doc = db.upsert_rag_document('transcript', transcript, session, int(now.timestamp()),
                                     'Calculus', str(session), '{}')
        db.replace_rag_chunks(doc, [{'content': 'Calculus approaches'}])

    tools = AssistantRetrievalTools(db)
    assert [row['id'] for row in tools.list_sessions(limit=1)] == [sessions[2]]
    assert [row['id'] for row in tools.list_sessions(limit=1, folder_id=inside)] == [sessions[0]]
    assert [row['id'] for row in tools.find_sessions('Calculus', limit=1, folder_id=inside)] == [sessions[0]]
    for search in (tools.search_transcripts, tools.search_summaries, tools.search_everything):
        assert len(search('Calculus')) == 3
        assert [row['session_id'] for row in search('Calculus', limit=1, folder_id=inside)] == [sessions[0]]
        assert search('Calculus', session_id=sessions[1], folder_id=inside) == []
        assert search('Calculus', folder_id=outside + 1) == []
        with pytest.raises(ValueError, match='folder_id'):
            search('Calculus', folder_id=True)


def test_v6_migration_preserves_session_and_creates_backup(tmp_path):
    path = tmp_path / 'chronicle.db'
    with sqlite3.connect(path) as legacy:
        legacy.executescript("""
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY, name TEXT, start_time INTEGER, end_time INTEGER,
                status TEXT, transcription_status TEXT, summary_status TEXT, needs_finalize INTEGER,
                origin TEXT, diarization_status TEXT, diarization_enabled INTEGER
            );
            INSERT INTO sessions (id, name) VALUES (17, 'Existing session');
            PRAGMA user_version = 6;
        """)

    database = Database(str(path))
    database.connect()
    assert database.connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
    assert database.get_session(17)['name'] == 'Existing session'
    assert database.get_session(17)['folder_id'] is None
    database.disconnect()

    backup, = tmp_path.glob('chronicle.db.bak-v6-*')
    with sqlite3.connect(backup) as previous:
        assert previous.execute('PRAGMA user_version').fetchone()[0] == 6
        assert previous.execute('SELECT name FROM sessions WHERE id = 17').fetchone() == ('Existing session',)
        assert 'folder_id' not in {row[1] for row in previous.execute('PRAGMA table_info(sessions)')}
