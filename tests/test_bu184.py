"""BU184: resource benchmark with a fake engine (no models, no network)."""
import json

import numpy as np
import pytest
import soundfile as sf

from tools import benchmark


class FakeEngine:
    name = "fake"
    is_local = True

    def __init__(self):
        self.calls = []
        self.loaded = False
        self.unloaded = False

    def load(self):
        self.loaded = True

    def unload(self):
        self.unloaded = True

    def is_loaded(self):
        return self.loaded

    def transcribe(self, samples, sample_rate, language=None, prompt=None):
        self.calls.append(len(samples))
        return "hello world"


@pytest.fixture
def session(tmp_path):
    folder = tmp_path / "session_001"
    mic = folder / "audio" / "mic"
    mic.mkdir(parents=True)
    tone = (0.1 * np.sin(np.linspace(0, 2000, 16000 * 25))).astype("float32")
    sf.write(mic / "20240101_100000_20240101_100025.wav", tone, 16000)
    return folder


def test_light_mode_one_piece_per_chunk(session):
    engine = FakeEngine()
    result = benchmark.run_benchmark(session, "light", engine)
    assert engine.loaded and engine.unloaded
    assert engine.calls == [16000 * 25]
    assert result["audio_seconds"] == 25.0
    assert result["words"] == 2
    assert result["storage_bytes"] > 0 and result["audio_storage_bytes"] > 0
    assert result["peak_rss_mb"] >= 0 and result["wall_seconds"] >= 0
    assert "Peak memory" in benchmark.format_table(result)


def test_live_mode_uses_windows(session):
    engine = FakeEngine()
    result = benchmark.run_benchmark(session, "live", engine)
    assert engine.calls == [160000, 160000, 80000]
    assert result["pieces"] == 3


def test_realtime_paces_replay(session):
    slept = []
    benchmark.run_benchmark(session, "live", FakeEngine(), realtime=True, sleep=slept.append)
    assert len(slept) == 3 and sum(slept) > 20


def test_missing_audio_and_folder(tmp_path):
    with pytest.raises(benchmark.BenchmarkError):
        benchmark.run_benchmark(tmp_path / "nope", "light", FakeEngine())
    (tmp_path / "empty").mkdir()
    with pytest.raises(benchmark.BenchmarkError, match="no stored audio"):
        benchmark.run_benchmark(tmp_path / "empty", "light", FakeEngine())


def test_cloud_requires_flag_and_key():
    with pytest.raises(benchmark.BenchmarkError, match="--allow-cloud-upload"):
        benchmark.resolve_cloud_engine("groq", False, key_lookup=lambda name: "k")
    with pytest.raises(benchmark.BenchmarkError, match="No API key"):
        benchmark.resolve_cloud_engine("groq", True, key_lookup=lambda name: None)
    with pytest.raises(benchmark.BenchmarkError, match="--engine"):
        benchmark.resolve_cloud_engine(None, True, key_lookup=lambda name: "k")
    engine = benchmark.resolve_cloud_engine("groq", True, key_lookup=lambda name: "k")
    assert engine.name == "groq" and not engine.is_local


def test_cli_writes_json_and_cloud_never_uploads(session, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(benchmark, "local_engine", lambda threads=None, precision=None: FakeEngine())
    out = tmp_path / "out.json"
    assert benchmark.main([str(session), "--mode", "light", "--json", str(out)]) == 0
    assert json.loads(out.read_text())["mode"] == "light"
    assert "Peak memory" in capsys.readouterr().out
    assert benchmark.main([str(session), "--mode", "cloud", "--engine", "groq"]) == 2
    assert "Benchmark stopped" in capsys.readouterr().err
