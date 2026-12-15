"""Audio retention policy, migration and background cleanup."""

import json
import sqlite3
import threading
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from src import config, paths
from src.app.session_manager import SessionManager
from src.storage import database, retention


NOW = datetime(2026, 12, 6, 12)
STAMP = "20260101_120000"


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "preferences_path", lambda: tmp_path / "preferences.json")
    mgr = SessionManager(tmp_path / "sessions", tmp_path / "chronicle.db")
    yield mgr
    mgr.close()


def add_session(manager, age=45, status="stopped", transcription_status="transcribed", **fields):
    end = NOW - timedelta(days=age)
    db = manager.db
    session_id = db.create_session("Recording", end - timedelta(days=120), status=status,
                                   transcription_status=transcription_status)
    db.update_session(session_id, end_time=int(end.timestamp()), **fields)
    folder = manager._get_session_path(session_id)
    wav = folder / "audio" / "mic" / f"{STAMP}.wav"
    wav.parent.mkdir(parents=True)
    wav.write_bytes(b"recorded audio")
    if transcription_status == "transcribed":
        db.add_transcript(session_id, datetime.strptime(STAMP, "%Y%m%d_%H%M%S"), "Speech", "microphone",
                          audio_file=f"mic/{wav.name}")
    return session_id, folder


def test_v10_migration_preserves_sessions(tmp_path):
    path = tmp_path / "db.sqlite"
    db = database.Database(path)
    db.connect()
    session_id = db.create_session("Existing session", NOW)
    db.disconnect()
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE sessions DROP COLUMN audio_removed_at")
        conn.execute("ALTER TABLE sessions DROP COLUMN keep_audio")
        conn.execute("PRAGMA user_version = 10")
    db = database.Database(path)
    db.connect()
    try:
        assert db.connection.execute("PRAGMA user_version").fetchone()[0] == database.SCHEMA_VERSION
        row = db.get_session(session_id)
        assert row["name"] == "Existing session"
        assert row["audio_removed_at"] is None
        assert row["keep_audio"] == 0
    finally:
        db.disconnect()


@pytest.mark.parametrize("policy, ages", [
    ("forever", set()),
    ("unknown", set()),
    ("90_days", {90, 100}),
    ("30_days", {30, 90, 100}),
    ("7_days", {7, 30, 90, 100}),
    ("transcribed", {0, 6, 7, 30, 90, 100}),
])
def test_selects_by_end_time(manager, policy, ages):
    sessions = {age: add_session(manager, age)[0] for age in (0, 6, 7, 30, 90, 100)}
    assert {row["id"] for row in retention.sessions_to_clean(manager.db, policy, NOW)} == {
        sessions[age] for age in ages
    }


def test_skips_pinned_live_untranscribed_and_busy_sessions(manager):
    keep, _ = add_session(manager)
    assert manager.set_keep_audio(keep, True)
    add_session(manager, status="active")
    add_session(manager, status="paused")
    add_session(manager, transcription_status="none")
    add_session(manager, diarization_status="running")
    add_session(manager, needs_finalize=1)
    add_session(manager, audio_removed_at=int(NOW.timestamp()))
    missing, _ = add_session(manager)
    manager.db.delete_transcripts(missing)
    assert retention.sessions_to_clean(manager.db, "transcribed", NOW) == []
    assert manager.set_keep_audio(keep, False)
    assert [row["id"] for row in retention.sessions_to_clean(manager.db, "transcribed", NOW)] == [keep]


def test_preview_and_cleanup_preserve_other_session_data(manager):
    session_id, folder = add_session(manager)
    manager.db.add_summary(session_id, "full", "Summary", "test")
    screenshot = folder / "screenshots" / "image.png"
    screenshot.parent.mkdir()
    screenshot.write_bytes(b"image")
    note = folder / "notes.md"
    note.write_text("notes")
    partial, partial_folder = add_session(manager)
    (partial_folder / "audio" / "mic" / "20260101_120005.wav").write_bytes(b"untranscribed")

    assert manager.preview_audio_retention("transcribed") == len(b"recorded audio")
    manager.queue_audio_retention()
    assert (folder / "audio").is_dir()
    assert manager.db.get_session(session_id)["audio_removed_at"] is None

    paths.preferences_path().write_text(json.dumps({retention.PREFERENCE: "transcribed"}))
    manager.queue_audio_retention()
    assert manager._jobs.wait(5)
    assert not (folder / "audio").exists()
    assert not (folder / ".audio-retention").exists()
    assert manager.db.get_session(session_id)["audio_removed_at"] is not None
    assert not manager.set_keep_audio(session_id, True)
    assert manager.db.get_transcripts(session_id)[0]["text"] == "Speech"
    assert manager.db.get_summaries(session_id)[0]["content"] == "Summary"
    assert screenshot.read_bytes() == b"image"
    assert note.read_text() == "notes"
    assert (partial_folder / "audio").is_dir()
    assert manager.db.get_session(partial)["audio_removed_at"] is None


def test_startup_and_finalization_queue_cleanup(manager, monkeypatch):
    # Retention runs after finalization. Keep summary generation out of that job.
    monkeypatch.setitem(config.SESSION, "auto_summary_after_stop", False)
    sid, folder = add_session(manager)
    paths.preferences_path().write_text(json.dumps({retention.PREFERENCE: "transcribed"}))
    restarted = SessionManager(manager.base_path, manager.db.db_path)
    try:
        assert restarted._jobs.wait(5)
        assert not (folder / "audio").exists()
        sid, folder = add_session(restarted, needs_finalize=1)
        monkeypatch.setattr(restarted, "_compact_after_finalize", Mock(return_value=False))
        monkeypatch.setattr("src.app.session_manager.index_session_content", Mock(return_value=True))
        restarted.finalize_in_background(sid, auto_transcribe=False)
        assert restarted._jobs.wait(5)
        assert not (folder / "audio").exists()
        assert restarted.db.get_session(sid)["audio_removed_at"] is not None
    finally:
        restarted.close()


def test_indexed_opus_is_included_in_cleanup(manager):
    sid, folder = add_session(manager)
    audio = folder / "audio"
    (audio / "mic" / f"{STAMP}.wav").unlink()
    (audio / "mic.opus").write_bytes(b"compacted audio")
    (audio / "mic.index.json").write_text(json.dumps({"chunks": [{
        "file": f"{STAMP}.wav", "offset": 0, "duration": 5,
        "start": "2026-01-01T12:00:00", "end": "2026-01-01T12:00:05",
    }]}))
    assert manager.preview_audio_retention("transcribed") > 0
    paths.preferences_path().write_text(json.dumps({retention.PREFERENCE: "transcribed"}))
    manager.queue_audio_retention()
    assert manager._jobs.wait(5)
    assert not audio.exists()
    assert manager.db.get_session(sid)["audio_removed_at"] is not None


def test_settings_previews_and_only_saves_after_confirmation(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from src.app.settings_dialog import SettingsDialog
    from tests.test_bu128 import SettingsHarness, _no_key

    app = QApplication.instance() or QApplication([])
    assert app is not None
    window = SettingsHarness()
    prefs = {}

    def save(values):
        prefs.update(values)
        return True

    window._read_preferences = lambda: dict(prefs)
    window._write_preferences = save
    window._post_to_ui = lambda fn: fn()
    manager = Mock()
    manager.preview_audio_retention.return_value = 1024
    manager.submit_job.side_effect = lambda _label, fn, done: done(fn(), None)
    confirm = Mock(side_effect=[QMessageBox.No, QMessageBox.Yes])
    monkeypatch.setattr(QMessageBox, "question", confirm)
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    with _no_key():
        dialog = SettingsDialog(window)
    window.session_manager = manager
    dialog.isVisible = lambda: True
    try:
        target = dialog.retention_combo.findData("transcribed")
        dialog.retention_combo.setCurrentIndex(target)
        assert "1.0 KB" in confirm.call_args.args[2]
        assert dialog.retention_combo.currentData() == "forever"
        assert retention.PREFERENCE not in prefs
        manager.queue_audio_retention.assert_not_called()

        dialog.retention_combo.setCurrentIndex(target)
        assert prefs[retention.PREFERENCE] == "transcribed"
        manager.queue_audio_retention.assert_called_once()
        dialog.retention_combo.setCurrentIndex(0)
        assert prefs[retention.PREFERENCE] == "forever"
        assert confirm.call_count == 2
    finally:
        dialog._usage_thread.wait(5000)
        dialog.deleteLater()
        window.deleteLater()



def test_resume_waits_until_audio_cleanup_releases_the_session(manager, monkeypatch):
    import shutil

    session_id, _ = add_session(manager)
    entered = threading.Event()
    release = threading.Event()
    rmtree = shutil.rmtree

    def delayed_remove(path):
        entered.set()
        assert release.wait(5)
        rmtree(path)

    paths.preferences_path().write_text(json.dumps({retention.PREFERENCE: "transcribed"}))
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", delayed_remove)
        manager.queue_audio_retention()
        try:
            assert entered.wait(5)
            assert manager.resume_stopped_session(session_id) is None
            assert manager.db.get_session(session_id)["status"] == "stopped"
        finally:
            release.set()
            assert manager._jobs.wait(5)
