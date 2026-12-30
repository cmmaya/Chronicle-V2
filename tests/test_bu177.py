"""BU177: the TranscriptionEngine interface (fake engines only: no model,
no audio devices, no network)."""
import threading
import wave
from pathlib import Path

import numpy as np

from src.audio_capture.chunk import AudioChunk
from src.transcription import parakeet
from src.transcription.engines import (
    FileEngineView, ParakeetEngine, TranscriptionEngine, as_engine, get_engine,
)
from src.transcription.live import LiveTranscriber
from src.transcription.processor import TranscriptionProcessor
from src.transcription.worker import TranscriptionWorker


class _FakeModel:
    """Stands in for parakeet.ParakeetEngine (the raw shared model)."""

    def __init__(self):
        self.loaded = False
        self.calls = []

    def load(self):
        self.loaded = True

    def is_loaded(self):
        return self.loaded

    def unload(self):
        self.loaded = False

    def transcribe(self, audio_path, initial_prompt=None):
        self.calls.append(('file', str(audio_path), initial_prompt))
        return f"model text {Path(audio_path).name}"

    def transcribe_array(self, samples, sample_rate, label="<array>"):
        self.calls.append(('array', len(samples), sample_rate))
        return "array text"


class _FakeEngine:
    """A TranscriptionEngine that is not Parakeet (like a future cloud one)."""

    name = "fake"
    is_local = False

    def __init__(self):
        self.loaded = False
        self.files = []

    def transcribe(self, samples, sample_rate, language=None, prompt=None):
        return "fake samples"

    def transcribe_file(self, path, language=None, prompt=None):
        self.files.append((str(path), prompt))
        return f"fake {len(self.files)}"

    def load(self):
        self.loaded = True

    def is_loaded(self):
        return self.loaded

    def unload(self):
        self.loaded = False


def _wav(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b'\x00\x00' * 1600)
    return path


def test_get_engine_returns_parakeet_by_default():
    for prefs in (None, {}, {"transcription_engine": "parakeet"}, {"transcription_engine": "nope"}):
        engine = get_engine(prefs)
        assert isinstance(engine, ParakeetEngine)
        assert isinstance(engine, TranscriptionEngine)
        assert engine.name == "parakeet" and engine.is_local is True


def test_parakeet_adapter_passes_through_to_shared_model_unchanged():
    model = _FakeModel()
    parakeet.set_shared_engine(model)
    try:
        engine = get_engine()
        assert engine.uses_shared_model
        assert engine.transcribe_file("a/b.wav", prompt="ctx") == "model text b.wav"
        assert engine.transcribe(np.zeros(160, dtype=np.float32), 16000) == "array text"
        assert model.calls == [('file', 'a/b.wav', 'ctx'), ('array', 160, 16000)]
        engine.load()
        assert engine.is_loaded()
        engine.unload()
        assert not model.loaded
    finally:
        parakeet.set_shared_engine(None)


def test_as_engine_keeps_interface_engines_and_wraps_old_ones():
    fake = _FakeEngine()
    assert as_engine(fake) is fake
    assert as_engine(FileEngineView(fake)) is fake
    wrapped = as_engine(_FakeModel())
    assert isinstance(wrapped, ParakeetEngine) and not wrapped.uses_shared_model


def test_worker_uses_an_injected_fake_engine(tmp_path):
    fake = _FakeEngine()
    results = []
    done = threading.Event()

    def on_result(session_id, source, chunk, result):
        results.append((session_id, source, result['text']))
        done.set()

    worker = TranscriptionWorker(LiveTranscriber(engine=_FakeModel()), on_result, engine=fake)
    worker.start()
    try:
        path = _wav(tmp_path / 'c1.wav')
        chunk = AudioChunk(source='mic', chunk_id='c1', timestamp_start='2024-01-01T09:00:00',
                           timestamp_end='2024-01-01T09:00:04', file_path=str(path))
        worker.submit(7, 'microphone', chunk)
        assert done.wait(5)
    finally:
        worker.stop()
    assert results == [(7, 'microphone', 'fake 1')]
    assert fake.files == [(str(path), None)]
    assert fake.loaded  # the worker loaded it through the interface


def test_worker_wraps_the_transcribers_own_engine(tmp_path):
    model = _FakeModel()
    transcriber = LiveTranscriber(engine=model)
    TranscriptionWorker(transcriber, lambda *a: None)
    assert isinstance(transcriber.engine, FileEngineView)
    assert transcriber.engine.transcribe('x.wav', initial_prompt='p') == 'model text x.wav'
    assert model.calls == [('file', 'x.wav', 'p')]


def test_processor_uses_the_interface(tmp_path):
    fake = _FakeEngine()
    processor = TranscriptionProcessor(str(tmp_path), engine=fake)
    assert processor.engine is fake
    assert processor.transcribe_audio(str(tmp_path / 'x.wav'), initial_prompt='p') == 'fake 1'
    assert fake.files == [(str(tmp_path / 'x.wav'), 'p')]
    assert processor.get_model_info() == {'name': 'fake', 'is_local': False}


def test_processor_never_unloads_the_shared_model(tmp_path):
    model = _FakeModel()
    model.loaded = True
    parakeet.set_shared_engine(model)
    try:
        processor = TranscriptionProcessor(str(tmp_path))
        processor.unload_model()
        assert model.loaded
    finally:
        parakeet.set_shared_engine(None)
