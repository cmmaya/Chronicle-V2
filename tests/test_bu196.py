"""Speaker names are session-scoped and searchable."""
import sqlite3
from datetime import datetime

import pytest

from src.storage.database import Database


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


def test_migration_keeps_v7_folder_and_session_data(db, tmp_path):
    path = tmp_path / "chronicle.db"
    session = db.create_session("History", datetime(2026, 1, 1))
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TRIGGER delete_session_speakers")
        conn.execute("DROP TABLE session_speakers")
        conn.execute("CREATE TABLE folders (id INTEGER PRIMARY KEY)")
        conn.execute("ALTER TABLE sessions ADD COLUMN folder_id INTEGER REFERENCES folders(id)")
        conn.execute("INSERT INTO folders VALUES (7)")
        conn.execute("UPDATE sessions SET folder_id = 7 WHERE id = ?", (session,))
        conn.execute("PRAGMA user_version = 7")

    migrated = Database(str(path))
    migrated.connect()
    try:
        assert migrated.connection.execute("PRAGMA user_version").fetchone()[0] == 8
        assert migrated.get_session(session)["folder_id"] == 7
        migrated.connection.execute("INSERT INTO session_speakers VALUES (?, 1, 'Ana')", (session,))
        migrated.delete_session(session)
        assert migrated.connection.execute("SELECT * FROM session_speakers").fetchall() == []
    finally:
        migrated.disconnect()


def _session(db, day, name="Methods"):
    start = datetime(2026, 1, day)
    session = db.create_session(name, start, status="stopped")
    ts = int(start.timestamp())
    db.replace_diarized_transcripts(session, [
        {"timestamp": ts, "end_timestamp": ts + 2, "text": "the microphone",
         "source": "microphone", "speaker": 2},
        {"timestamp": ts + 3, "end_timestamp": ts + 7, "text": "a confound distorts the result",
         "source": "system", "speaker": 1},
        {"timestamp": ts + 8, "end_timestamp": ts + 10, "text": "it changes with both",
         "source": "system", "speaker": 1},
    ])
    db.set_diarization(session, enabled=True, status="ready")
    return session


def test_session_names_replace_labels_in_full_evidence(db):
    from src.assistant.context import AssistantContextRetriever

    session = _session(db, 1)
    other = _session(db, 2)
    db.set_speaker_name(session, 1, "Ana")
    assert db.default_microphone_speaker(session, "Morgan")
    assert not db.default_microphone_speaker(session, "Another name")

    context = AssistantContextRetriever(db).build_session_context(session, "What did Ana say?")
    assert [excerpt.text for excerpt in context.transcripts] == [
        "Morgan: the microphone",
        "Ana: a confound distorts the result",
        "Ana: it changes with both",
    ]
    assert all(row["speaker_name"] is None for row in db.get_transcripts(other))


def test_names_suggested_from_earlier_sessions_only(db):
    first = _session(db, 1)
    second = _session(db, 2)
    current = _session(db, 3)
    later = _session(db, 4)
    for session, name in [(first, "ANA"), (second, "Ana"), (current, "Miko"), (later, "Beto")]:
        db.set_speaker_name(session, 1, name)

    assert db.suggest_speaker_names(current) == ["Ana"]
    assert db.suggest_speaker_names(first) == []


def test_rename_job_reindexes_only_the_named_session(db, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from src.app.window import MainWindow
    from src.rag import indexer

    session = _session(db, 1)
    other = _session(db, 2)
    index = Mock(return_value=True)
    monkeypatch.setattr(indexer, "index_session_content", index)

    def submit(_label, job, done):
        done(job(), None)

    refresh = Mock()
    window = SimpleNamespace(
        session_manager=SimpleNamespace(db=db, submit_job=submit),
        _post_to_ui=lambda callback: callback(),
        _after_diarization_switch=refresh,
        _on_status_update=Mock(),
    )

    def save():
        db.set_speaker_name(session, 1, "Ana")
        return True

    MainWindow._queue_speaker_name_change(window, session, save)
    index.assert_called_once_with(db, session, force=True)
    refresh.assert_called_once_with(session)
    assert all(row["speaker_name"] is None for row in db.get_transcripts(other))


def test_session_names_replace_labels_in_windowed_evidence(db, monkeypatch):
    from src.assistant import context

    session = _session(db, 1)
    db.set_speaker_name(session, 1, "Ana")
    monkeypatch.setitem(context.SESSION, "full_transcript_max_chars", 0)

    evidence = context.AssistantContextRetriever(db).build_session_context(session, "Ana")
    assert any(excerpt.text.startswith("Ana: a confound") for excerpt in evidence.transcripts)


def test_clickable_speaker_label_targets_the_row_session():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from PySide6.QtWidgets import QApplication, QPushButton

    from src.app.pixel_widgets import aligned_bubble_with_time
    from src.app.window import MainWindow

    app = QApplication.instance() or QApplication([])
    row = aligned_bubble_with_time("A transcript turn", time_text="10:00")
    host = SimpleNamespace(_rename_speaker=Mock())
    MainWindow._add_speaker_label(host, row, 5, 2, "Ana", "left")
    button = row.findChild(QPushButton)
    assert button.text() == "Ana"
    button.click()
    host._rename_speaker.assert_called_once_with(5, 2, "Ana")
    row.deleteLater()
    app.processEvents()


def test_reindex_replaces_only_renamed_sessions_search_chunks(db, monkeypatch):
    from types import SimpleNamespace

    from src.rag import embeddings, indexer

    monkeypatch.setattr(embeddings, "get_embedding_service",
                        lambda: SimpleNamespace(is_available=False))
    session = _session(db, 1)
    other = _session(db, 2)
    assert indexer.index_session_content(db, session)
    assert indexer.index_session_content(db, other)
    other_hits = db.search_rag_fts("distorts", session_id=other)
    assert other_hits[0]["content"].startswith("Speaker 1:")

    db.set_speaker_name(session, 1, "Ana")
    assert indexer.index_session_content(db, session)
    hits = db.search_rag_fts("Ana", session_id=session)
    assert [hit["content"] for hit in hits] == ["Ana: a confound distorts the result it changes with both"]
    [unchanged] = db.search_rag_fts("distorts", session_id=other)
    assert unchanged["chunk_id"] == other_hits[0]["chunk_id"]
    assert unchanged["content"] == other_hits[0]["content"]
    assert db.search_rag_fts("speaker", session_id=session)[0]["content"].startswith("Speaker 2:")


def test_split_search_chunks_keep_the_speaker_name():
    from src.rag.indexer import _chunk_transcripts

    rows = [{"speaker": 1, "speaker_name": "Ana", "text": "one two three four"}]
    chunks = _chunk_transcripts(rows, max_chars=8)
    assert len(chunks) > 1
    assert all(chunk["content"].startswith("Ana: ") for chunk in chunks)


@pytest.mark.parametrize("name", ["  Morgan  ", ""])
def test_first_run_display_name_is_optional_and_asked_once(tmp_path, monkeypatch, name):
    import json

    from PySide6.QtWidgets import QApplication

    from src.app import setup_wizard as sw

    app = QApplication.instance() or QApplication([])
    preferences = tmp_path / "preferences.json"
    state = tmp_path / "setup-state.json"
    preferences.write_text(json.dumps({"suggest_speaker_names": False}), encoding="utf-8")
    monkeypatch.setattr(sw.paths, "preferences_path", lambda: preferences)
    monkeypatch.setattr(sw.paths, "setup_state_path", lambda: state)
    monkeypatch.setattr(sw, "location_problem", lambda *_: None)
    monkeypatch.setattr(sw.secrets, "get_api_key", lambda: None)
    monkeypatch.setattr(sw.model_manager, "is_installed", lambda *_: False)

    assert sw.needed_pages(sw.check_setup()) == [sw.LOCATION, sw.DISPLAY_NAME, sw.API_KEY, sw.DOWNLOAD]
    sw._mark_done(sw.LOCATION)
    assert sw.needed_pages(sw.check_setup())[0] == sw.DISPLAY_NAME

    wizard = sw.SetupWizard([sw.DISPLAY_NAME])
    page = wizard.pages[sw.DISPLAY_NAME]
    page.name_edit.setText(name)
    assert page.validatePage()

    expected = {"suggest_speaker_names": False}
    if name:
        expected["speaker_display_name"] = "Morgan"
    assert json.loads(preferences.read_text(encoding="utf-8")) == expected
    assert sw.needed_pages(sw.check_setup()) == [sw.API_KEY, sw.DOWNLOAD]
    wizard.deleteLater()
    app.processEvents()
