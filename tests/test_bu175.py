"""Session storage reporting and confirmed cleanup (BU175)."""

from datetime import datetime
from time import monotonic
from unittest.mock import Mock

import pytest
from PySide6.QtTest import QTest

from src import model_manager, paths
from src.app import settings_dialog as settings
from src.storage.usage import Usage, clean_session_audio, cleanup_candidates, per_session
from src.transcription.parakeet import get_shared_engine
from tests.test_bu128 import SettingsHarness, _app, _no_key
from tests.test_bu174 import add_session, manager


def test_per_session_sizes(manager, tmp_path):
    session_id, folder = add_session(manager)
    (folder / "screenshots").mkdir()
    (folder / "screenshots" / "screen.webp").write_bytes(b"shot")
    (folder / "notes.md").write_bytes(b"notes")
    empty_id = manager.db.create_session("Empty", datetime.now())

    rows = {item.id: item for item in per_session(manager.db, tmp_path)}

    assert rows[session_id].folder == folder
    assert rows[session_id].name == "Recording"
    assert rows[session_id].usage == Usage(audio=14, screenshots=4, documents=5)
    assert rows[session_id].usage.total == 23
    assert rows[empty_id].usage == Usage()


def test_manual_removal_preserves_session_content(manager, tmp_path):
    session_id, folder = add_session(manager)
    manager.db.add_summary(session_id, "full", "Summary", "test")
    note = folder / "notes.md"
    note.write_text("notes")
    partial_id, partial_folder = add_session(manager)
    (partial_folder / "audio/mic/20260101_120005.wav").write_bytes(b"untranscribed")
    pinned_id, _ = add_session(manager)
    manager.set_keep_audio(pinned_id, True)
    items = per_session(manager.db, tmp_path)
    candidates = cleanup_candidates(manager, items, remove=True)

    assert [item.id for item in candidates] == [session_id]
    assert clean_session_audio(manager, candidates[0], remove=True)
    assert not (folder / "audio").exists()
    assert manager.db.get_session(session_id)["audio_removed_at"]
    assert manager.db.get_transcripts(session_id)[0]["text"] == "Speech"
    assert manager.db.get_summaries(session_id)
    assert note.read_text() == "notes"
    assert manager.db.get_session(partial_id)["audio_removed_at"] is None
    assert manager.db.get_session(pinned_id)["audio_removed_at"] is None


def test_rechecks_recording_state_after_confirmation(manager, tmp_path):
    session_id, folder = add_session(manager)
    [item] = per_session(manager.db, tmp_path)
    assert cleanup_candidates(manager, [item], remove=True) == [item]
    manager.db.update_session(session_id, status="active")

    assert not clean_session_audio(manager, item, remove=True)
    assert (folder / "audio").is_dir()
    assert manager.db.get_session(session_id)["audio_removed_at"] is None


def test_cache_inventory_and_refuses_to_remove_loaded_model(tmp_path, monkeypatch):
    [parakeet, _] = model_manager.required_models()
    repo = model_manager.snapshot_dir(parakeet, tmp_path).parent.parent
    blobs = repo / "blobs"
    blobs.mkdir(parents=True)
    (blobs / "weights").write_bytes(b"mock model")
    unrelated = tmp_path / "models--unrelated"
    unrelated.mkdir()
    [model] = model_manager.cached_models(tmp_path)
    assert model.name == model_manager.PARAKEET
    assert model.size == len(b"mock model")

    engine = get_shared_engine()
    monkeypatch.setattr(engine, "is_loaded", lambda: True)
    with pytest.raises(model_manager.ModelManagerError, match="in use"):
        model_manager.remove_cached_model(model.name, tmp_path)
    assert (blobs / "weights").exists()

    monkeypatch.setattr(engine, "is_loaded", lambda: False)
    assert model_manager.remove_cached_model(model.name, tmp_path)
    assert model_manager.cached_models(tmp_path) == []
    assert unrelated.is_dir()


def wait_for_ui(predicate):
    deadline = monotonic() + 5
    while not predicate() and monotonic() < deadline:
        QTest.qWait(10)
    assert predicate()


def test_settings_sort_columns_and_confirm_before_removing(manager, tmp_path, monkeypatch):
    add_session(manager)
    larger_id, larger_folder = add_session(manager)
    (larger_folder / "attachment.pdf").write_bytes(b"x" * 1024)
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(model_manager, "hub_cache", lambda: tmp_path / "models/hub")
    win = SettingsHarness()
    win.session_manager = manager
    prefs = {"storage_hidden_columns": [3], "storage_session_sort": [4, True]}
    win._read_preferences = lambda: dict(prefs)
    win._update_preferences = prefs.update
    win._ui_callback_ready.connect(win._run_ui_callback)
    with _no_key():
        dialog = settings.SettingsDialog(win)
    try:
        dialog.select_page("Storage & Performance")
        assert dialog._usage_thread.wait(5000)
        _app.processEvents()
        tree = dialog.session_storage_tree
        assert tree.isColumnHidden(3)
        assert tree.topLevelItem(0).text(4) == "1.0 KB"
        tree.sortItems(4, settings.Qt.AscendingOrder)
        assert prefs["storage_session_sort"] == [4, False]
        dialog._set_storage_column(3, True)
        assert prefs["storage_hidden_columns"] == []

        tree.selectAll()
        dialog._confirm_storage_cleanup = Mock(return_value=False)
        dialog.storage_remove.click()
        wait_for_ui(lambda: dialog._confirm_storage_cleanup.called)
        dialog._confirm_storage_cleanup.assert_called_once()
        assert "Delete local audio from 2 session(s)" in dialog._confirm_storage_cleanup.call_args.args[1]
        assert (larger_folder / "audio").is_dir()
        assert manager.db.get_session(larger_id)["audio_removed_at"] is None

        dialog._confirm_storage_cleanup = Mock(return_value=True)
        dialog.storage_remove.click()
        wait_for_ui(lambda: dialog.storage_action_status.text().startswith("Removed audio from 2"))
        assert dialog._usage_thread.wait(5000)
        _app.processEvents()
        assert dialog.storage_progress.value() == 2
        assert tree.topLevelItem(0).text(2) == "0 bytes"
        assert not (larger_folder / "audio").exists()
    finally:
        dialog.deleteLater()
        win.deleteLater()
