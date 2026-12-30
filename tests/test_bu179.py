"""BU179 cloud transcription settings and recording routing, without network."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import numpy as np
import pytest
import soundfile
from PySide6.QtWidgets import QApplication, QLabel

from src import config, paths, secrets
from src.app import settings_dialog as settings
from src.app import window
from src.transcription.cloud_engines import GroqEngine, OpenAIEngine
from src.transcription.engines import get_engine
from tests.test_session_manager_lifecycle import (
    _NoOpDualRecorder, _NoOpScreenshotCapture, _drop_a_live_chunk, _wait_for,
)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_settings_persist_engine_model_language_and_battery(app, monkeypatch):
    prefs = {}
    owner = SimpleNamespace(_get_preference=prefs.get, _update_preferences=prefs.update)
    monkeypatch.setattr(settings, "on_battery", lambda: False)
    card = settings._TranscriptionCard(owner)
    assert card.local.isChecked()
    assert card.details.isHidden()
    assert get_engine(prefs).is_local

    card.cloud.click()
    card.provider.setCurrentIndex(card.provider.findData("openai"))
    card.model.setCurrentText("whisper-1")
    card.language.setCurrentIndex(card.language.findData("es"))
    card.battery.setChecked(True)

    assert prefs["transcription_language"] == "es"
    assert prefs["transcription_battery_only"]
    assert get_engine(prefs).model == "whisper-1"
    assert "Only audio is sent to OpenAI" in card.notice.text()
    assert "$0.36 USD" in card.notice.text()

    card.local.click()
    assert get_engine(prefs).is_local
    reopened = settings._TranscriptionCard(owner)
    reopened.cloud.click()
    assert reopened.model.currentText() == "whisper-1"
    assert reopened.language.currentData() == "es"
    assert reopened.battery.isChecked()


def test_battery_control_hidden_without_status(app, monkeypatch):
    monkeypatch.setattr(settings, "on_battery", lambda: None)
    owner = SimpleNamespace(_get_preference={}.get)
    card = settings._TranscriptionCard(owner)
    assert card.battery.isHidden()


@pytest.fixture
def synthetic_sample(tmp_path, monkeypatch):
    """A generated tone stands in for the shipped speech sample (not bundled yet)."""
    sample_dir = tmp_path / "assets" / "samples"
    sample_dir.mkdir(parents=True)
    rate = 16000
    tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(rate) / rate).astype("float32")
    soundfile.write(sample_dir / "test_speech.opus", tone, rate, format="OGG", subtype="OPUS")
    monkeypatch.setattr(paths, "resource_dir", lambda: tmp_path)
    return sample_dir / "test_speech.opus"


def test_sample_runs_off_ui_thread_and_key_is_kept_out_of_preferences(app, monkeypatch, synthetic_sample):
    prefs = {}
    keys = {}
    monkeypatch.setattr(secrets, "set_transcription_key", keys.__setitem__)
    monkeypatch.setattr(secrets, "get_transcription_key", keys.get)
    monkeypatch.setattr(secrets, "delete_transcription_key", keys.pop)
    release = Event()
    entered = Event()
    calls = []

    def post(engine, audio, filename, language, prompt, headers):
        calls.append((audio[:4], filename, language, prompt, headers["Authorization"]))
        entered.set()
        if not release.wait(3):
            raise AssertionError("Test request did not complete")
        return httpx.Response(200, json={"text": "Front center"})

    monkeypatch.setattr(GroqEngine, "_post", post)
    card = settings._TranscriptionCard(
        SimpleNamespace(_get_preference=prefs.get, _update_preferences=prefs.update))
    card.cloud.click()
    card.key.setText("test-secret")
    card.save_key.click()

    def showing(message):
        def check():
            app.processEvents()
            return message in card.result.text()
        return check

    assert _wait_for(showing("API key saved."))
    assert card.key.text() == ""
    assert "test-secret" not in repr(prefs)
    card.test.click()
    try:
        assert entered.wait(2)
        assert card.result.text() == "Transcribing sample…"
        assert not card.test.isEnabled()
    finally:
        release.set()
    assert _wait_for(showing("Sample transcript: Front center"))
    assert calls == [(b"RIFF", "chunk.wav", "en", None, "Bearer test-secret")]
    card.remove_key.click()
    assert _wait_for(showing("API key removed."))
    assert not keys


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setitem(config.SESSION, "auto_summary_after_stop", False)
    prefs = {"transcription_engine": "groq", "transcription_model": "whisper-large-v3",
             "transcription_language": "fr", "compress_audio_after_session": False}
    (tmp_path / "preferences.json").write_text('{"compress_audio_after_session": false}')
    mgr = window._RecordingSessionManager(read_preferences=prefs.copy)
    mgr.dual_recorder_factory = _NoOpDualRecorder
    mgr.screenshot_capture_factory = _NoOpScreenshotCapture
    try:
        yield mgr, prefs
    finally:
        mgr.close()


def test_cloud_selection_is_bound_to_recording_and_strips_prompt(manager, app, monkeypatch):
    mgr, prefs = manager
    calls = []
    monkeypatch.setattr(secrets, "get_transcription_key", lambda name: "mock-key")

    def post(engine, audio, filename, language, prompt, headers):
        calls.append((engine.name, engine.model, language, prompt))
        return httpx.Response(200, json={"text": f"Mock speech {len(calls)}"})

    monkeypatch.setattr(GroqEngine, "_post", post)
    monkeypatch.setattr(OpenAIEngine, "_post", post)
    first = mgr.start_session("First")
    fake_window = SimpleNamespace(session_manager=mgr, _cloud_transcription_icon=QLabel("☁"))
    window.MainWindow._update_cloud_transcription_indicator(fake_window)
    assert "Groq" in fake_window._cloud_transcription_icon.toolTip()
    prefs.update(transcription_engine="openai", transcription_model="whisper-1",
                 transcription_language="es")
    mgr.pause_session()
    mgr.resume_session()

    for i in range(2):
        _drop_a_live_chunk(mgr, first, f"first-{i}", start=f"20240101_09000{i}")
    # Start a second recording while the first one's cloud queue can still drain.
    mgr.stop_session(auto_transcribe=False, background=True)
    second = mgr.start_session("Second")
    _drop_a_live_chunk(mgr, second, "second")
    assert _wait_for(lambda: len(calls) == 3)
    assert calls.count(("groq", "whisper-large-v3", "fr", None)) == 2
    assert ("openai", "whisper-1", "es", None) in calls
    assert _wait_for(lambda: mgr.db.has_transcripts(first.id) and mgr.db.has_transcripts(second.id))
    mgr.stop_session(auto_transcribe=False, background=False)
    assert _wait_for(lambda: not mgr.cloud_transcription_providers())
    window.MainWindow._update_cloud_transcription_indicator(fake_window)
    assert fake_window._cloud_transcription_icon.isHidden()


def test_battery_only_checks_start_and_upload(manager, monkeypatch):
    mgr, prefs = manager
    power = {"battery": False}
    monkeypatch.setattr(window, "on_battery", lambda: power["battery"])
    prefs["transcription_battery_only"] = True
    local = Mock()
    # Avoid a real model preload on the local route.
    monkeypatch.setattr(mgr._worker._local, "preload", local)
    plugged = mgr.start_session("Plugged in")
    assert not mgr._worker.has_cloud_worker(plugged.id)
    local.assert_called_once()
    mgr.stop_session(auto_transcribe=False)

    power["battery"] = True
    post = Mock()
    monkeypatch.setattr(GroqEngine, "_post", post)
    unplugged = mgr.start_session("On battery")
    assert mgr.cloud_transcription_providers() == {"Groq"}
    power["battery"] = False
    _drop_a_live_chunk(mgr, unplugged, "plugged-in")
    mgr._worker.wait_idle(unplugged.id)
    post.assert_not_called()
    mgr.stop_session(auto_transcribe=False)


def test_shipped_sample_is_short_audio():
    path = Path(paths.resource_dir(), "assets", "samples", "test_speech.opus")
    if not path.exists():
        pytest.skip("speech sample not bundled yet (owner to supply a suitably licensed one)")
    samples, rate = soundfile.read(path)
    assert samples.ndim == 1
    assert 0.5 < samples.size / rate < 5
    assert np.max(np.abs(samples)) > 0.1
