"""BU180 processing modes: Live, Light (transcribe later) and Live (cloud).

Fake recorder and fake speech engine throughout: no audio devices, no model,
no network.
"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from src import config, paths
from src.app import session_manager as sm
from src.app import settings_dialog as settings
from src.app import window
from src.app.start_session_popover import StartSessionPopover
from tests.test_session_manager_lifecycle import (
    _FakeEngine, _NoOpDualRecorder, _NoOpScreenshotCapture, _wait_for,
)
from src.transcription.parakeet import set_shared_engine


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setitem(config.SESSION, "auto_summary_after_stop", False)
    engine = _FakeEngine()
    set_shared_engine(engine)
    yield tmp_path, engine
    set_shared_engine(None)


def _write_prefs(folder, **prefs):
    prefs.setdefault("compress_audio_after_session", False)
    (folder / "preferences.json").write_text(json.dumps(prefs))


def _make_manager(folder, **callbacks):
    mgr = sm.SessionManager(base_path=str(folder / "sessions"), db_path=str(folder / "chronicle.db"),
                            **callbacks)
    mgr.dual_recorder_factory = _NoOpDualRecorder
    mgr.screenshot_capture_factory = _NoOpScreenshotCapture
    mgr.on_battery_probe = lambda: True
    mgr.idle_seconds_probe = lambda: None
    mgr.quiet_probe = lambda: None
    return mgr


def _record_audio(session, count=3):
    audio = Path(session.session_path) / "audio" / "mic"
    audio.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        (audio / f"20240101_09000{i}_20240101_09000{i + 1}.wav").write_bytes(b"")


def test_mode_stored_on_session_and_light_records_without_worker(data_dir):
    folder, engine = data_dir
    _write_prefs(folder)
    mgr = _make_manager(folder)
    preload = Mock()
    mgr._worker.preload = preload
    try:
        light = mgr.start_session("Lecture", processing_mode=sm.PROCESSING_LIGHT)
        assert mgr.session_processing_mode(light.id) == sm.PROCESSING_LIGHT
        assert light.dual_recorder.live_transcription_callback is None
        preload.assert_not_called()
        mgr.pause_session()
        mgr.resume_session()
        preload.assert_not_called()
        mgr.stop_session(background=False)

        live = mgr.start_session("Standup", processing_mode=sm.PROCESSING_LIVE)
        assert mgr.session_processing_mode(live.id) == sm.PROCESSING_LIVE
        assert live.dual_recorder.live_transcription_callback is not None
        preload.assert_called_once()
        mgr.stop_session(background=False)

        legacy = mgr.start_session("Old style")
        assert mgr.session_processing_mode(legacy.id) is None
        mgr.stop_session(background=False)

        # Resuming a Light session keeps it Light.
        resumed = mgr.resume_stopped_session(light.id)
        assert resumed.dual_recorder.live_transcription_callback is None
        mgr.stop_session(background=False)
    finally:
        mgr.close()
    with pytest.raises(ValueError):
        mgr.set_session_processing_mode(light.id, "turbo")


def test_light_after_meeting_transcribes_on_stop_with_progress(data_dir):
    folder, engine = data_dir
    _write_prefs(folder, light_mode_trigger=sm.LIGHT_AFTER_MEETING)
    statuses, finalized = [], []
    mgr = _make_manager(folder, status_callback=lambda msg, err: statuses.append(msg),
                        session_finalized_callback=lambda sid, outcome: finalized.append((sid, outcome)))
    try:
        session = mgr.start_session("Lecture", processing_mode=sm.PROCESSING_LIGHT)
        _record_audio(session)
        mgr.stop_session(background=True)
        assert _wait_for(lambda: finalized)
        sid, outcome = finalized[0]
        assert sid == session.id and outcome["processing_mode"] == sm.PROCESSING_LIGHT
        assert outcome["transcribed"] == 3 and len(engine.transcribe_calls) == 3
        assert any("Transcribing 'Lecture'… 33%" in m for m in statuses)
        assert any("100%" in m for m in statuses)
        row = mgr.db.get_session(session.id)
        assert row["needs_finalize"] == 0 and row["transcription_status"] == "transcribed"
        assert mgr.processing_progress(session.id) is None
        assert not mgr.light_waiting_ids()
    finally:
        mgr.close()


def test_light_queues_job_on_stop_until_plugged_in(data_dir):
    folder, engine = data_dir
    _write_prefs(folder, light_mode_trigger=sm.LIGHT_PLUGGED_IN)
    finalized = []
    mgr = _make_manager(folder, session_finalized_callback=lambda sid, outcome: finalized.append(sid))
    mgr._ensure_light_timer = Mock()
    try:
        session = mgr.start_session("Lecture", processing_mode=sm.PROCESSING_LIGHT)
        _record_audio(session, 2)
        mgr.stop_session(background=True)
        mgr._ensure_light_timer.assert_called_once()
        assert mgr.is_light_queued(session.id)
        assert mgr.db.get_session(session.id)["needs_finalize"] == 1
        assert mgr.check_light_queue() == []  # still on battery
        assert engine.transcribe_calls == []
        assert mgr.light_trigger_phrase() == "when the laptop is plugged in"

        mgr.on_battery_probe = lambda: False
        assert mgr.check_light_queue() == [session.id]
        assert not mgr.is_light_queued(session.id)  # handed to the job thread
        assert _wait_for(lambda: finalized == [session.id])
        assert len(engine.transcribe_calls) == 2
        assert mgr.db.get_session(session.id)["needs_finalize"] == 0
        assert mgr.check_light_queue() == []
    finally:
        mgr.close()


def test_light_never_starts_during_a_recording(data_dir):
    folder, _engine = data_dir
    _write_prefs(folder, light_mode_trigger=sm.LIGHT_PLUGGED_IN)
    mgr = _make_manager(folder)
    mgr._ensure_light_timer = Mock()
    mgr.on_battery_probe = lambda: True
    try:
        queued = mgr.start_session("Lecture", processing_mode=sm.PROCESSING_LIGHT)
        mgr.stop_session(background=True)
        mgr.on_battery_probe = lambda: False
        mgr.start_session("Next meeting", processing_mode=sm.PROCESSING_LIGHT)
        assert mgr.check_light_queue() == []
        assert mgr.is_light_queued(queued.id)
    finally:
        mgr.close()


def test_idle_trigger_uses_input_idle_or_sustained_low_load(data_dir, monkeypatch):
    folder, _engine = data_dir
    _write_prefs(folder, light_mode_trigger=sm.LIGHT_IDLE, light_mode_idle_minutes=5)
    mgr = _make_manager(folder)
    try:
        mgr.idle_seconds_probe = lambda: 60
        assert not mgr._light_trigger_met()
        mgr.idle_seconds_probe = lambda: 301
        assert mgr._light_trigger_met()

        mgr.idle_seconds_probe = lambda: None
        clock = {"now": 1000.0}
        monkeypatch.setattr(sm.time, "monotonic", lambda: clock["now"])
        mgr.quiet_probe = lambda: True
        assert not mgr._light_trigger_met()
        clock["now"] += 299
        assert not mgr._light_trigger_met()
        clock["now"] += 2
        assert mgr._light_trigger_met()
        mgr.quiet_probe = lambda: False
        assert not mgr._light_trigger_met()
    finally:
        mgr.close()


def test_queued_light_session_resumes_after_restart(data_dir):
    folder, engine = data_dir
    _write_prefs(folder, light_mode_trigger=sm.LIGHT_PLUGGED_IN)
    first = _make_manager(folder)
    first._ensure_light_timer = Mock()
    session = first.start_session("Lecture", processing_mode=sm.PROCESSING_LIGHT)
    _record_audio(session, 2)
    first.stop_session(background=True)
    first.close()  # app closed while the job waits

    finalized = []
    second = _make_manager(folder, session_finalized_callback=lambda sid, outcome: finalized.append(sid))
    second._ensure_light_timer = Mock()
    try:
        assert second.finalize_pending_sessions() == []
        second._ensure_light_timer.assert_called_once()
        assert second.light_waiting_ids() == {session.id}
        second.on_battery_probe = lambda: False
        assert second.check_light_queue() == [session.id]
        assert _wait_for(lambda: finalized == [session.id])
        assert len(engine.transcribe_calls) == 2
    finally:
        second.close()


def test_close_mid_recording_resumes_light_job_on_next_start(data_dir):
    folder, engine = data_dir
    _write_prefs(folder)  # right after the meeting
    first = _make_manager(folder)
    session = first.start_session("Lecture", processing_mode=sm.PROCESSING_LIGHT)
    _record_audio(session, 2)
    first.close()  # closed while recording: nothing transcribed yet

    finalized = []
    second = _make_manager(folder, session_finalized_callback=lambda sid, outcome: finalized.append(outcome))
    try:
        assert second.finalize_pending_sessions() == [session.id]
        assert _wait_for(lambda: finalized)
        assert finalized[0]["processing_mode"] == sm.PROCESSING_LIGHT
        assert finalized[0]["transcribed"] == 2
    finally:
        second.close()


def test_default_mode_and_engine_preferences():
    assert sm.default_processing_mode({}) == sm.PROCESSING_LIVE
    assert sm.default_processing_mode({"transcription_engine": "groq"}) == sm.PROCESSING_LIVE_CLOUD
    assert sm.default_processing_mode({"processing_mode": "light",
                                       "transcription_engine": "groq"}) == sm.PROCESSING_LIGHT

    cloud = {"transcription_engine": "groq", "transcription_model": "whisper-large-v3"}
    assert sm.live_engine_preferences(sm.PROCESSING_LIVE, cloud)["transcription_engine"] == "parakeet"
    assert sm.live_engine_preferences(None, cloud) == cloud
    assert sm.live_engine_preferences(sm.PROCESSING_LIVE_CLOUD, cloud) == cloud
    local = {"transcription_engine": "parakeet", "transcription_cloud_provider": "openai",
             "transcription_models": {"openai": "whisper-1"}}
    chosen = sm.live_engine_preferences(sm.PROCESSING_LIVE_CLOUD, local)
    assert chosen["transcription_engine"] == "openai" and chosen["transcription_model"] == "whisper-1"


def test_session_mode_picks_live_engine(data_dir, app):
    folder, _engine = data_dir
    _write_prefs(folder)
    prefs = {"transcription_engine": "groq", "transcription_model": "whisper-large-v3"}
    mgr = window._RecordingSessionManager(read_preferences=prefs.copy, base_path=str(folder / "sessions"),
                                          db_path=str(folder / "chronicle.db"))
    mgr.dual_recorder_factory = _NoOpDualRecorder
    mgr.screenshot_capture_factory = _NoOpScreenshotCapture
    mgr._worker._local.preload = Mock()
    try:
        local = mgr.start_session("Local", processing_mode=sm.PROCESSING_LIVE)
        assert not mgr._worker.has_cloud_worker(local.id)
        mgr.stop_session(auto_transcribe=False)

        prefs.update(transcription_engine="parakeet", transcription_cloud_provider="groq")
        cloud = mgr.start_session("Cloud", processing_mode=sm.PROCESSING_LIVE_CLOUD)
        assert mgr.cloud_transcription_providers() == {"Groq"}
        mgr.stop_session(auto_transcribe=False)

        light = mgr.start_session("Light", processing_mode=sm.PROCESSING_LIGHT)
        assert not mgr._worker.has_cloud_worker(light.id)
        assert light.dual_recorder.live_transcription_callback is None
        mgr.stop_session(auto_transcribe=False)
    finally:
        mgr.close()


def test_popover_offers_modes_and_emits_choice(app):
    host = QWidget()
    host.resize(800, 600)
    anchor = QWidget(host)
    popover = StartSessionPopover(host, anchor, run_job=Mock(), default_name="Demo",
                                  mode=sm.PROCESSING_LIGHT)
    assert popover.mode == sm.PROCESSING_LIGHT
    assert "transcribes when the meeting ends" in popover.mode_hint.text()
    assert set(popover.mode_buttons) == set(sm.PROCESSING_MODES)
    for mode, button in popover.mode_buttons.items():
        assert button.toolTip() == sm.PROCESSING_MODES[mode][1]
    popover.mode_buttons[sm.PROCESSING_LIVE_CLOUD].click()
    assert popover.mode == sm.PROCESSING_LIVE_CLOUD
    assert "cloud service" in popover.mode_hint.text()
    emitted = []
    popover.start_requested.connect(lambda *args: emitted.append(args))
    popover._request_start()
    assert emitted == [("Demo", [], sm.PROCESSING_LIVE_CLOUD)]

    fallback = StartSessionPopover(host, anchor, run_job=Mock())
    assert fallback.mode == sm.PROCESSING_LIVE


def test_settings_card_saves_mode_trigger_and_follows_engine(app, monkeypatch):
    monkeypatch.setattr(settings, "on_battery", lambda: None)
    prefs = {}
    owner = SimpleNamespace(_get_preference=prefs.get, _update_preferences=prefs.update,
                            _set_preference=prefs.__setitem__)
    engine_card = settings._TranscriptionCard(owner)
    card = settings._ProcessingModeCard(owner, engine_card)
    assert card.mode.currentData() == sm.PROCESSING_LIVE
    assert card.trigger.currentData() == sm.LIGHT_AFTER_MEETING
    assert card.idle_minutes.isHidden()

    card.mode.setCurrentIndex(card.mode.findData(sm.PROCESSING_LIVE_CLOUD))
    assert engine_card.cloud.isChecked() and prefs["transcription_engine"] in ("groq", "openai", "deepgram")
    assert sm.default_processing_mode(prefs) == sm.PROCESSING_LIVE_CLOUD

    engine_card.local.click()
    assert card.mode.currentData() == sm.PROCESSING_LIVE

    card.mode.setCurrentIndex(card.mode.findData(sm.PROCESSING_LIGHT))
    assert prefs["processing_mode"] == sm.PROCESSING_LIGHT
    assert "Live answers are off" in card.explanation.text()
    engine_card.cloud.click()  # the engine choice no longer changes the Light default
    assert card.mode.currentData() == sm.PROCESSING_LIGHT

    card.trigger.setCurrentIndex(card.trigger.findData(sm.LIGHT_IDLE))
    assert prefs["light_mode_trigger"] == sm.LIGHT_IDLE
    assert not card.idle_minutes.isHidden()
    card.idle_minutes.setValue(25)
    assert prefs["light_mode_idle_minutes"] == 25

    reopened = settings._ProcessingModeCard(owner)
    assert reopened.mode.currentData() == sm.PROCESSING_LIGHT
    assert reopened.trigger.currentData() == sm.LIGHT_IDLE
    assert reopened.idle_minutes.value() == 25
