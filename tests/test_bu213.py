"""BU213 local sync metadata, change capture, and conflict rules."""

import sqlite3
from datetime import datetime
from pathlib import Path
from uuid import UUID

import pytest

from src.cloud.sync_model import FieldVersion, merge_metadata, merge_notes, merge_transcripts
from src.storage.database import SCHEMA_VERSION, Database, _SYNC_TABLES


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / 'chronicle.db'))
    database.connect()
    yield database
    database.disconnect()


def changes(conn, table):
    return conn.execute(
        'SELECT record_uuid, operation, updated_at, deleted_at FROM sync_change_log '
        'WHERE table_name = ? ORDER BY id', (table,),
    ).fetchall()


def test_v13_backfill_and_backup(db):
    session_id = db.create_session('Existing session', datetime(2026, 12, 6))
    path = db.db_path
    # Build a populated, pre-sync schema using the repository's migration-fixture pattern.
    with db.connection as conn:
        for table in _SYNC_TABLES:
            for operation in ('insert', 'update', 'delete'):
                conn.execute(f'DROP TRIGGER sync_{operation}_{table}')
            conn.execute(f'DROP INDEX idx_{table}_uuid')
            conn.execute(f'ALTER TABLE {table} DROP COLUMN uuid')
            conn.execute(f'ALTER TABLE {table} DROP COLUMN deleted_at')
            if table not in ('session_notes', 'action_items'):
                conn.execute(f'ALTER TABLE {table} DROP COLUMN updated_at')
        conn.execute('DROP TABLE sync_change_log')
        conn.execute('PRAGMA user_version = 13')
    db.disconnect()

    db = Database(path)
    db.connect()
    assert db.connection.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION
    row = db.get_session(session_id)
    assert row['name'] == 'Existing session'
    assert UUID(row['uuid']).version == 4
    assert row['updated_at'] > 0
    assert row['deleted_at'] is None
    assert not changes(db.connection, 'sessions')
    templates = db.connection.execute('SELECT uuid FROM templates').fetchall()
    assert templates and all(UUID(row['uuid']).version == 4 for row in templates)
    db.disconnect()
    db.connect()
    assert db.get_session(session_id)['uuid'] == row['uuid']

    db.disconnect()

    backup, = Path(path).parent.glob('chronicle.db.bak-v13-*')
    with sqlite3.connect(backup) as old:
        assert old.execute('PRAGMA user_version').fetchone()[0] == 13
        assert old.execute('SELECT name FROM sessions').fetchone()[0] == 'Existing session'


def test_mutations_and_session_purge(db):
    now = datetime(2026, 12, 6)
    session = db.create_session('Session', now)
    db.update_session(session, name='Renamed')
    folder = db.create_folder('Course')
    db.set_session_folder(session, folder)
    db.delete_folder(folder)
    assert db.get_session(session)['folder_id'] is None
    template = db.save_template({'name': 'Custom', 'instructions': 'Summarize', 'sections': ['Summary']})
    db.save_template({'name': 'Renamed', 'instructions': 'Summarize', 'sections': ['Summary']}, template)
    db.delete_template(template)
    db.add_transcript(session, now, 'Transcript', 'mic', language='en')
    db.replace_diarized_transcripts(session, [
        {'timestamp': now, 'text': 'Transcript', 'source': 'mic', 'speaker': 0},
    ])
    db.set_speaker_name(session, 0, 'Ada')
    db.set_speaker_name(session, 0, 'Ana')
    db.save_session_notes(session, [{'block_id': 'a', 'text': 'Note', 'timestamp': 0}])
    db.add_summary(session, 'full', 'Summary', 'local')
    item = db.add_action_item(session, 'Task')
    db.update_action_item(item, done=True)
    db.add_session_document(session, 'Doc.txt', 'txt', 4, 'Text')

    # Screenshot capture writes SQL on its own connection.
    with sqlite3.connect(db.db_path) as capture:
        capture.execute(
            'INSERT INTO screenshots (session_id, timestamp, filepath) VALUES (?, 1, ?)',
            (session, 'capture.png'),
        )
        capture.execute('UPDATE screenshots SET description = ? WHERE filepath = ?',
                        ('Description', 'capture.png'))
    db.purge_session(session)
    assert db.get_session(session) is None

    expected = {
        'sessions': ['insert', 'update', 'update', 'update', 'delete'],
        'transcripts': ['insert', 'delete'],
        'diarized_transcripts': ['insert', 'delete'],
        'session_speakers': ['insert', 'update', 'delete'],
        'session_notes': ['insert', 'delete'],
        'summaries': ['insert', 'delete'],
        'action_items': ['insert', 'update', 'delete'],
        'folders': ['insert', 'delete'],
        'templates': ['insert', 'update', 'delete'],
        'screenshots': ['insert', 'update', 'delete'],
        'session_documents': ['insert', 'delete'],
    }
    identities = set()
    for table, operations in expected.items():
        rows = changes(db.connection, table)
        assert [row['operation'] for row in rows] == operations, table
        identity = rows[0]['record_uuid']
        assert UUID(identity).version == 4
        assert identity not in identities
        identities.add(identity)
        assert all(row['record_uuid'] == identity for row in rows)
        assert all(row['deleted_at'] is None for row in rows[:-1])
        assert rows[-1]['updated_at'] == rows[-1]['deleted_at'] > 0


def test_session_delete_keeps_existing_behavior_and_logs_tombstone(db):
    session = db.create_session('Session', datetime(2026, 12, 6))
    with db.connection as conn:
        conn.execute('UPDATE sessions SET updated_at = 1 WHERE id = ?', (session,))
    db.update_session(session, name='Renamed')
    row = db.get_session(session)
    assert row['updated_at'] > 1
    db.delete_session(session)
    assert db.get_session(session) is None
    assert db.list_sessions() == []
    tombstone = changes(db.connection, 'sessions')[-1]
    assert tombstone['record_uuid'] == row['uuid']
    assert tombstone['operation'] == 'delete'
    assert tombstone['deleted_at'] >= row['updated_at']


def test_note_snapshots_preserve_block_identity(db):
    session = db.create_session('Notes', datetime(2026, 12, 6))
    first = {'block_id': 'first', 'text': 'First', 'timestamp': 0}
    second = {'block_id': 'second', 'text': 'Second', 'timestamp': 0}
    db.save_session_notes(session, [first, second])
    db.save_session_notes(session, [first, second])
    db.save_session_notes(session, [dict(first, text='Edited')])
    inserted_first, inserted_second, deleted, edited = changes(db.connection, 'session_notes')
    assert (deleted['record_uuid'], deleted['operation']) == (inserted_second['record_uuid'], 'delete')
    assert (edited['record_uuid'], edited['operation']) == (inserted_first['record_uuid'], 'update')
    assert db.get_session_notes(session)[0]['text'] == 'Edited'


def test_changes_roll_back_with_mutation(db):
    with pytest.raises(RuntimeError), db.connection as conn:
        conn.execute("INSERT INTO folders (name) VALUES ('Uncommitted')")
        raise RuntimeError('abort')
    assert not db.list_folders()
    assert not changes(db.connection, 'folders')


def test_merge_metadata_per_field():
    left = {'name': FieldVersion('New name', 9, 'a'), 'color': FieldVersion('Red', 3, 'a')}
    right = {'name': FieldVersion('Old name', 4, 'b'), 'color': FieldVersion(None, 3, 'b')}
    expected = {'name': left['name'], 'color': right['color']}
    assert merge_metadata(left, right) == merge_metadata(right, left) == expected


def test_merge_notes_by_block_and_keep_tombstones():
    first = {'block_id': 'a', 'text': 'Original', 'position': 0, 'updated_at': 1}
    second = {'block_id': 'b', 'text': 'From another device', 'position': 1, 'updated_at': 2}
    edit = dict(first, text='Edit', updated_at=3)
    deleted = {'block_id': 'a', 'updated_at': 3, 'deleted_at': 3}
    assert merge_notes([first], [edit, second]) == [edit, second]
    assert merge_notes([edit], [deleted, second]) == [deleted, second]
    assert merge_notes([deleted, second], [edit]) == [deleted, second]


def test_merge_transcripts_appends_unseen_rows():
    first = {'uuid': 'first', 'text': 'Original'}
    second = {'uuid': 'second', 'text': 'New'}
    assert merge_transcripts([first], [dict(first, text='Changed'), second, second]) == [first, second]
