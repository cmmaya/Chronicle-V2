"""BU182 low-resource tuning: settings -> engine options, priority, deferred
speaker detection and the compact-model gate. Hardware and models are faked."""
import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from src import config, paths, perf_monitor
from src.app import session_manager as sm
from src.app import settings_dialog as settings
from src.transcription import parakeet
from src.transcription.parakeet import ParakeetEngine, set_shared_engine
from tests.test_bu180 import _make_manager, _write_prefs
from tests.test_session_manager_lifecycle import _FakeEngine


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))
    monkeypatch.setitem(config.SESSION, "auto_summary_after_stop", False)
    set_shared_engine(_FakeEngine())
    yield tmp_path
    set_shared_engine(None)


# -- settings map to session options -------------------------------------------

def test_threads_and_idle_settings_resolve():
    assert parakeet.resolve_threads("auto") is None
    assert parakeet.resolve_threads(2, cores=8) == 2
    assert parakeet.resolve_threads(64, cores=8) == 8
    assert parakeet.resolve_threads(0, cores=8) == 1
    assert parakeet.resolve_idle_seconds("1") == 60
    assert parakeet.resolve_idle_seconds("15") == 900
    assert parakeet.resolve_idle_seconds("never") is None
    assert parakeet.resolve_idle_seconds("garbage", 300) == 300


def test_engine_configure_reaches_onnx_session_options(monkeypatch):
    class Options:
        pass

    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(SessionOptions=Options))
    engine = ParakeetEngine(intra_threads=4, quantization=None)
    assert engine.configure(intra_threads=2, quantization="int8") is False  # not loaded yet
    options = engine._session_options()
    assert options.intra_op_num_threads == 2
    assert engine.quantization == "int8"


def test_configure_on_loaded_engine_is_applied_at_next_load():
    engine = ParakeetEngine(intra_threads=4, quantization=None)
    engine._loaded, engine._model, engine._loaded_quantization = True, object(), None
    assert engine.configure(intra_threads=4, quantization=None) is False  # nothing changed
    assert engine.configure(intra_threads=1) is True
    assert engine.intra_threads == 4  # untouched mid-use
    engine.unload()
    engine._apply_pending()
    assert engine.intra_threads == 1


def test_session_manager_applies_preferences(data_dir):
    _write_prefs(data_dir, transcription_threads=2, model_idle_unload_minutes="15",
                 compact_model="off")
    engine = Mock()
    engine.configure.return_value = False
    set_shared_engine(engine)
    mgr = _make_manager(data_dir)
    try:
        assert mgr._idle_unload_seconds == 900
        engine.configure.assert_called_with(intra_threads=2, quantization=None, use_gpu="auto")
    finally:
        mgr._worker.stop()


def test_stale_engine_unloads_only_when_idle(data_dir):
    _write_prefs(data_dir)
    engine = Mock()
    # Keep startup from queuing a second call to the method under test.
    engine.configure.return_value = False
    engine.is_loaded.return_value = False
    set_shared_engine(engine)
    mgr = _make_manager(data_dir)
    try:
        mgr._unload_if_stale()
        engine.unload.assert_called_once()
        mgr._models_in_use = lambda: True
        mgr._unload_if_stale()
        engine.unload.assert_called_once()
    finally:
        mgr._worker.stop()


# -- priority -------------------------------------------------------------------

def test_priority_lowered_only_while_recording(data_dir, monkeypatch):
    _write_prefs(data_dir)
    calls = []
    monkeypatch.setattr(perf_monitor, "set_low_priority", lambda on: calls.append(on) or True)
    mgr = _make_manager(data_dir)
    try:
        mgr.start_session("Call", processing_mode=sm.PROCESSING_LIGHT)
        assert calls[-1] is True
        mgr.pause_session()
        assert calls[-1] is False
        mgr.resume_session()
        assert calls[-1] is True
        mgr.stop_session(background=False)
        assert calls[-1] is False
    finally:
        mgr._worker.stop()


def test_priority_setting_off_never_lowers(data_dir, monkeypatch):
    _write_prefs(data_dir, lower_priority_during_meetings=False)
    calls = []
    monkeypatch.setattr(perf_monitor, "set_low_priority", lambda on: calls.append(on) or True)
    mgr = _make_manager(data_dir)
    try:
        mgr.start_session("Call", processing_mode=sm.PROCESSING_LIGHT)
        mgr.stop_session(background=False)
        assert True not in calls
    finally:
        mgr._worker.stop()


def test_posix_priority_steps_and_restores(monkeypatch):
    state = {"nice": 3}
    monkeypatch.setattr(perf_monitor.sys, "platform", "linux")
    monkeypatch.setattr(perf_monitor, "_original_nice", None)
    monkeypatch.setattr(perf_monitor.os, "getpriority", lambda *_: state["nice"], raising=False)
    monkeypatch.setattr(perf_monitor.os, "setpriority", lambda _w, _i, v: state.update(nice=v), raising=False)
    assert perf_monitor.set_low_priority(True) and state["nice"] == 8
    assert perf_monitor.set_low_priority(False) and state["nice"] == 3


def test_priority_refused_by_os_is_not_an_error(monkeypatch):
    def refuse(*_args):
        raise PermissionError

    monkeypatch.setattr(perf_monitor.sys, "platform", "linux")
    monkeypatch.setattr(perf_monitor.os, "getpriority", lambda *_: 0, raising=False)
    monkeypatch.setattr(perf_monitor.os, "setpriority", refuse, raising=False)
    assert perf_monitor.set_low_priority(True) is False


def test_readout_is_plain_text():
    text, tip = perf_monitor.readout(perf_monitor.CpuMeter())
    assert text.startswith("Chronicle:") and "CPU" in text and tip


# -- diarization is deferred while recording --------------------------------------

def test_diarization_queued_until_recording_stops(data_dir):
    _write_prefs(data_dir)
    mgr = _make_manager(data_dir)
    mgr._diarization = Mock()
    mgr._diarization.is_active.return_value = False
    mgr.diarization_refusal = lambda _sid: None
    try:
        old = mgr.start_session("Earlier", processing_mode=sm.PROCESSING_LIGHT)
        mgr.stop_session(background=False)
        mgr.db.update_session(old.id, needs_finalize=0)

        live = mgr.start_session("Meeting", processing_mode=sm.PROCESSING_LIGHT)
        assert mgr.start_diarization(old.id) is True
        mgr._diarization.submit.assert_not_called()
        assert mgr.is_diarizing(old.id)
        assert mgr.start_diarization(old.id) is False  # already queued

        mgr.pause_session()
        mgr._diarization.submit.assert_not_called()  # a paused meeting still counts
        mgr.resume_session()
        mgr.db.update_session(live.id, needs_finalize=0)
        mgr.stop_session(background=False)
        mgr._release_deferred_diarization()
        mgr._diarization.submit.assert_called_once_with(old.id)
        assert not mgr._deferred_diarization
    finally:
        mgr._worker.stop()


def test_deferred_diarization_can_be_cancelled(data_dir):
    _write_prefs(data_dir)
    mgr = _make_manager(data_dir)
    mgr._diarization = Mock()
    mgr._diarization.is_active.return_value = False
    try:
        old = mgr.start_session("Earlier", processing_mode=sm.PROCESSING_LIGHT)
        mgr.stop_session(background=False)
        mgr.db.update_session(old.id, needs_finalize=0)
        mgr.start_session("Meeting", processing_mode=sm.PROCESSING_LIGHT)
        mgr.start_diarization(old.id)
        assert mgr.cancel_diarization(old.id) is True
        assert not mgr.is_diarizing(old.id)
        mgr.stop_session(background=False)
        mgr._diarization.submit.assert_not_called()
    finally:
        mgr._worker.stop()


def test_diarization_while_idle_runs_at_once(data_dir):
    _write_prefs(data_dir)
    mgr = _make_manager(data_dir)
    mgr._diarization = Mock()
    mgr.diarization_refusal = lambda _sid: None
    try:
        mgr.start_diarization(1)
        mgr._diarization.submit.assert_called_once_with(1)
    finally:
        mgr._worker.stop()


# -- compact (int8) gate -----------------------------------------------------------

def test_word_agreement():
    assert parakeet.word_agreement("Hello, world!", "hello world") == 1.0
    assert parakeet.word_agreement("a b c d", "a b x d") == 0.75
    assert parakeet.word_agreement("a b", "") == 0.0


def test_int8_gate_threshold():
    assert parakeet.INT8_MIN_AGREEMENT == 0.97
    assert parakeet.int8_passes(0.97) is True
    assert parakeet.int8_passes(0.969) is False
    assert parakeet.int8_passes(None) is False


def _engines(full_text, int8_text):
    texts = {None: full_text, "int8": int8_text}
    return lambda q: SimpleNamespace(transcribe=lambda _p: texts[q], unload=Mock())


def test_check_respects_threshold(tmp_path):
    sample = tmp_path / "s.wav"
    sample.write_bytes(b"x")
    words = [f"w{i}" for i in range(100)]

    def changed(count):
        return " ".join("zz" if i < count else w for i, w in enumerate(words))

    full = " ".join(words)
    at_line = parakeet.check_compact_precision(str(sample), _engines(full, changed(3)))
    assert at_line["agreement"] == 0.97 and at_line["ok"] is True
    below = parakeet.check_compact_precision(str(sample), _engines(full, changed(4)))
    assert below["agreement"] == 0.96 and below["ok"] is False


def test_check_fails_safely(tmp_path):
    assert parakeet.check_compact_precision(str(tmp_path / "missing.wav"))["ok"] is False
    sample = tmp_path / "s.wav"
    sample.write_bytes(b"x")

    def broken(_q):
        raise RuntimeError("illegal instruction")

    assert parakeet.check_compact_precision(str(sample), broken)["ok"] is False


def test_quantization_needs_auto_vnni_and_passing_check():
    good = {"ok": True, "agreement": 0.99}
    assert parakeet.resolve_quantization("auto", good, True) == "int8"
    assert parakeet.resolve_quantization("auto", good, False) is None
    assert parakeet.resolve_quantization("off", good, True) is None
    assert parakeet.resolve_quantization("auto", None, True) is None
    assert parakeet.resolve_quantization("auto", {"ok": True, "agreement": 0.9}, True) is None


def test_missing_int8_files_fall_back_to_installed_full_precision(monkeypatch):
    from src import model_manager

    int8_files = model_manager.required_models("int8")[0].files
    engine = ParakeetEngine(quantization="int8")
    monkeypatch.setattr(model_manager, "is_installed",
                        lambda models=None, **_k: models[0].files != int8_files)
    engine._fall_back_to_installed_precision()
    assert engine.quantization is None


def test_compact_check_stores_result_and_never_downloads(data_dir, monkeypatch):
    from src import hardware, model_manager

    _write_prefs(data_dir)
    mgr = _make_manager(data_dir)
    try:
        monkeypatch.setattr(hardware, "probe", lambda: hardware.HardwareProfile(avx_vnni=True))
        monkeypatch.setattr(model_manager, "is_installed", lambda **_k: False)
        monkeypatch.setattr(parakeet, "check_compact_precision", Mock(side_effect=AssertionError))
        mgr._run_compact_check()  # variants missing: nothing runs, nothing stored
        monkeypatch.setattr(model_manager, "is_installed", lambda **_k: True)
        monkeypatch.setattr(parakeet, "check_compact_precision",
                            Mock(return_value={"ok": True, "agreement": 0.99}))
        mgr._run_compact_check()
        stored = json.loads((data_dir / "preferences.json").read_text())["compact_model_check"]
        assert stored["ok"] and stored["vnni"]
    finally:
        mgr._worker.stop()


# -- settings card ----------------------------------------------------------------

def test_background_work_card_saves_each_choice(app):
    prefs, applied = {}, []
    window = SimpleNamespace(
        _get_preference=lambda key, default=None: prefs.get(key, default),
        _set_preference=prefs.__setitem__,
        apply_performance_settings=lambda: applied.append(dict(prefs)),
    )
    card = settings._BackgroundWorkCard(window)
    assert card.threads.currentData() == "auto"
    assert card.idle.currentData() == "5"
    assert card.compact.currentData() == "auto"
    assert card.priority.isChecked() and not card.readout.isChecked()
    card.threads.setCurrentIndex(1)
    card.idle.setCurrentIndex(card.idle.findData("never"))
    card.compact.setCurrentIndex(card.compact.findData("off"))
    card.priority.toggled.emit(False)
    card.readout.toggled.emit(True)
    assert prefs == {"transcription_threads": 1, "model_idle_unload_minutes": "never",
                     "compact_model": "off", "lower_priority_during_meetings": False,
                     "show_performance_readout": True}
    assert len(applied) == 5
