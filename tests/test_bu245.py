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
