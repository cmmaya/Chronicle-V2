"""BU197: remembered voices (synthetic embeddings, no models)."""
import json
import threading

import numpy as np
import pytest

from src.diarization import engine, job, voiceprints
from src.diarization.engine import SAMPLE_RATE, Turn
from src.diarization.voiceprints import VoiceStore, match_voices


def unit(*values):
    v = np.array(values, dtype=float)
    return v / np.linalg.norm(v)


def at_similarity(base, score):
    """A unit vector with cosine ``score`` to the unit vector ``base``."""
    other = np.zeros_like(base)
    other[-1] = 1.0
    return score * base + np.sqrt(1 - score ** 2) * other


ANA = unit(1, 0, 0, 0)


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    path = tmp_path / "preferences.json"
    monkeypatch.setattr(voiceprints.paths, "preferences_path", lambda: path)

    def write(**values):
        path.write_text(json.dumps(values))
    return write


def test_match_threshold_per_strictness():
    voice = {1: (at_similarity(ANA, 0.55), 10.0)}
    assert match_voices(voice, {"Ana": ANA}, "normal")[1][0] == "Ana"
    assert match_voices(voice, {"Ana": ANA}, "strict") == {}
    voice = {1: (at_similarity(ANA, 0.8), 10.0)}
    assert match_voices(voice, {"Ana": ANA}, "strict")[1][0] == "Ana"
    assert match_voices({1: (at_similarity(ANA, 0.3), 10.0)}, {"Ana": ANA}, "normal") == {}


def test_match_needs_enough_speech_and_one_label_per_name():
    assert match_voices({1: (ANA, 1.0)}, {"Ana": ANA}) == {}
    voices = {1: (at_similarity(ANA, 0.9), 10.0), 2: (at_similarity(ANA, 0.7), 10.0)}
    assert match_voices(voices, {"Ana": ANA}) == {1: ("Ana", pytest.approx(0.9))}


def test_confirm_learns_a_voice_and_suggests_it_later(tmp_path):
    store = VoiceStore(tmp_path / "v.json")
    assert store.record_session(1, {1: (ANA, 12.0)}) == {}
    assert store.confirm(1, 1, "Ana") is True
    assert store.people() == [("Ana", 1)]
    again = store.record_session(2, {1: (at_similarity(ANA, 0.9), 12.0), 2: (unit(0, 1, 0, 0), 12.0)})
    assert again == {1: "Ana"}
    assert store.suggestions(2) == {1: "Ana"}
    store.confirm(2, 1, "ana")  # same person, other casing: one profile, suggestion consumed
    assert store.people() == [("Ana", 2)]
    assert store.suggestions(2) == {}


def test_confirm_with_too_little_speech_learns_nothing(tmp_path):
    store = VoiceStore(tmp_path / "v.json")
    store.record_session(1, {1: (ANA, 1.0)})
    assert store.confirm(1, 1, "Ana") is False
    assert store.people() == []


def test_forget_removes_embeddings(tmp_path):
    path = tmp_path / "v.json"
    store = VoiceStore(path)
    store.record_session(1, {1: (ANA, 12.0)})
    store.confirm(1, 1, "Ana")
    store.record_session(2, {1: (ANA, 12.0)})
    assert store.suggestions(2) == {1: "Ana"}
    assert store.forget("ANA") is True
    assert store.people() == [] and store.suggestions(2) == {}
    assert store.forget("Ana") is False
    store.record_session(3, {1: (ANA, 12.0)})
    store.forget_all()
    assert not path.exists()
    assert store.people() == []


def test_keeps_only_recent_sessions(tmp_path):
    store = VoiceStore(tmp_path / "v.json")
    for sid in range(1, voiceprints.MAX_SESSIONS_KEPT + 5):
        store.record_session(sid, {1: (ANA, 12.0)})
    data = json.loads((tmp_path / "v.json").read_text())
    assert len(data["sessions"]) == voiceprints.MAX_SESSIONS_KEPT
    assert "1" not in data["sessions"]


def test_corrupt_file_is_treated_as_empty(tmp_path):
    path = tmp_path / "v.json"
    path.write_text("not json")
    assert VoiceStore(path).people() == []


def test_preferences_default_off(prefs):
    assert voiceprints.preferences() == (False, "normal")
    prefs(remember_voices=True, voice_match_strictness="strict")
    assert voiceprints.preferences() == (True, "strict")
    prefs(remember_voices=True, voice_match_strictness="bogus")
    assert voiceprints.preferences() == (True, "normal")


def _fake_turns(monkeypatch):
    """Two speakers; each turn's audio is a constant array identifying the speaker."""
    turns = [Turn("microphone", 1, 0.0, 8.0, ()), Turn("system", 2, 8.0, 16.0, ())]

    def pieces(_dir, turn, _segments=None):
        samples = np.full(8 * SAMPLE_RATE, float(turn.speaker), dtype=np.float32)
        return [(samples, turn.start_abs, turn.end_abs, "a.wav")]

    vectors = {1.0: ANA, 2.0: unit(0, 1, 0, 0)}
    monkeypatch.setattr(job, "turn_pieces", pieces)
    monkeypatch.setattr(engine, "_embed", lambda _ex, samples: vectors[float(samples[0])].astype(np.float32))
    return turns


def test_nothing_is_stored_while_the_feature_is_off(tmp_path, prefs, monkeypatch):
    turns = _fake_turns(monkeypatch)
    store = VoiceStore(tmp_path / "v.json")
    prefs(remember_voices=False)
    result = job.suggest_known_voices(1, tmp_path, turns, None, threading.Event(), store, extractor=object())
    assert result == {} and not (tmp_path / "v.json").exists()
    (tmp_path / "preferences.json").unlink()  # no preferences at all means off too
    job.suggest_known_voices(1, tmp_path, turns, None, threading.Event(), store, extractor=object())
    assert not (tmp_path / "v.json").exists()


def test_diarization_suggests_a_known_voice(tmp_path, prefs, monkeypatch):
    turns = _fake_turns(monkeypatch)
    store = VoiceStore(tmp_path / "v.json")
    prefs(remember_voices=True)
    cancel = threading.Event()
    assert job.suggest_known_voices(1, tmp_path, turns, None, cancel, store, extractor=object()) == {}
    store.confirm(1, 2, "Bea")
    assert job.suggest_known_voices(2, tmp_path, turns, None, cancel, store, extractor=object()) == {2: "Bea"}
    assert store.suggestions(2) == {2: "Bea"}


def test_failure_to_recognise_never_raises(tmp_path, prefs, monkeypatch):
    turns = _fake_turns(monkeypatch)
    prefs(remember_voices=True)

    def boom(*_a):
        raise RuntimeError("model missing")
    monkeypatch.setattr(voiceprints, "load_extractor", boom)
    assert job.suggest_known_voices(1, tmp_path, turns, None, threading.Event(),
                                    VoiceStore(tmp_path / "v.json")) == {}


def test_suggested_names_are_marked_in_the_transcript(tmp_path, prefs, monkeypatch):
    from src.app.window import MainWindow
    monkeypatch.setattr(voiceprints.paths, "data_dir", lambda: tmp_path)
    store = VoiceStore()
    store.record_session(5, {1: (ANA, 12.0)})
    store.confirm(5, 1, "Ana")
    store.record_session(6, {1: (ANA, 12.0)})
    rows = [{"speaker": 1, "speaker_name": None}, {"speaker": 2}]
    prefs(remember_voices=False)
    MainWindow._mark_suggested_voices(6, rows)
    assert rows[0]["speaker_name"] is None
    prefs(remember_voices=True)
    MainWindow._mark_suggested_voices(6, rows)
    assert rows[0]["speaker_name"] == "Ana (suggested)"
    assert "speaker_name" not in rows[1]
