"""Cloud transcription with mocked HTTP and keyring."""
import io
import logging
from datetime import datetime
from unittest.mock import Mock

import httpx
import numpy as np
import pytest
import soundfile

from src import secrets
from src.audio_capture.chunk import AudioChunk
from src.storage.database import Database
from src.transcription import cloud_engines
from src.transcription.cloud_engines import (
    CLOUD_UNAVAILABLE,
    CloudTranscriptionError,
    DeepgramEngine,
    GroqEngine,
    OpenAIEngine,
)
from src.transcription.engines import ParakeetEngine, TranscriptionEngine, get_engine
from src.transcription.live import LiveTranscriber
from src.transcription.worker import TranscriptionWorker


TEST_KEY = "private-test-key"
DEEPGRAM_RESULT = {"results": {"channels": [{"alternatives": [{"transcript": " hello "}]}]}}


@pytest.fixture
def provider_key(monkeypatch):
    lookup = Mock(return_value=TEST_KEY)
    monkeypatch.setattr(secrets, "get_transcription_key", lookup)
    monkeypatch.setattr(cloud_engines.time, "sleep", Mock())
    return lookup


@pytest.mark.parametrize(("engine_type", "url", "model"), [
    (GroqEngine, "https://api.groq.com/openai/v1/audio/transcriptions", "whisper-large-v3-turbo"),
    (OpenAIEngine, "https://api.openai.com/v1/audio/transcriptions", "whisper-1"),
    (DeepgramEngine, "https://api.deepgram.com/v1/listen", "nova-3"),
])
def test_provider_requests(engine_type, url, model, provider_key):
    def respond(request):
        assert str(request.url.copy_with(query=None)) == url
        assert request.method == "POST"
        if engine_type is DeepgramEngine:
            assert request.headers["Authorization"] == f"Token {TEST_KEY}"
            assert request.headers["Content-Type"] == "audio/wav"
            assert dict(request.url.params) == {
                "model": model, "language": "en", "smart_format": "true",
            }
            samples, rate = soundfile.read(io.BytesIO(request.content))
            assert len(samples) == 160 and rate == 16000
            return httpx.Response(200, json=DEEPGRAM_RESULT)
        assert request.headers["Authorization"] == f"Bearer {TEST_KEY}"
        assert request.headers["Content-Type"].startswith("multipart/form-data")
        for value in (model.encode(), b"chunk.wav", b"RIFF", b"en", b"context", b"json"):
            assert value in request.content
        return httpx.Response(200, json={"text": " hello "})

    engine = engine_type(model=model, transport=httpx.MockTransport(respond))
    assert isinstance(engine, TranscriptionEngine) and not engine.is_local
    try:
        assert engine.transcribe(np.zeros(160), 16000, "en", "context") == "hello"
    finally:
        engine.unload()
    provider_key.assert_called_once_with(engine.name)


def test_worker_defers_session_after_retries(tmp_path, provider_key, monkeypatch, caplog):
    request_handler = Mock(return_value=httpx.Response(503, text=f"{TEST_KEY} private-audio"))
    client = httpx.Client(transport=httpx.MockTransport(request_handler))
    monkeypatch.setattr(cloud_engines.httpx, "Client", Mock(return_value=client))
    db = Database(str(tmp_path / "chronicle.db"))
    db.connect()
    session_id = db.create_session("Recording", datetime.now())
    other_id = db.create_session("Other recording", datetime.now())
    status = Mock()
    engine = get_engine({"transcription_engine": "groq"}, db=db, session_id=session_id, on_status=status)
    on_result = Mock()
    worker = TranscriptionWorker(LiveTranscriber(engine=engine), on_result)
    path = tmp_path / "capture.wav"
    soundfile.write(path, np.zeros(160), 16000)
    chunk = AudioChunk(source="mic", chunk_id="chunk-1", timestamp_start="2024-01-01T09:00:00",
                       timestamp_end="2024-01-01T09:00:05", file_path=str(path))
    try:
        with caplog.at_level(logging.DEBUG):
            worker.submit(session_id, "mic", chunk)
            worker.submit(session_id, "mic", chunk)
            assert worker.wait_idle(session_id, timeout=5)
    finally:
        worker.stop()
        engine.unload()

    assert request_handler.call_count == 3
    assert db.get_session(session_id)["transcription_status"] == "needs_transcription"
    assert db.get_session(other_id)["transcription_status"] == "none"
    status.assert_called_once_with(CLOUD_UNAVAILABLE, True)
    on_result.assert_not_called()
    assert path.exists()
    assert TEST_KEY not in caplog.text
    assert "private-audio" not in caplog.text


def test_timeout_retries_and_permanent_error_does_not(provider_key):
    handler = Mock(side_effect=[
        httpx.ReadTimeout(TEST_KEY),
        httpx.Response(200, json={"text": "recovered"}),
        httpx.Response(401, text=TEST_KEY),
    ])
    engine = OpenAIEngine(transport=httpx.MockTransport(handler))
    try:
        assert engine.transcribe(np.zeros(160), 16000) == "recovered"
        with pytest.raises(CloudTranscriptionError) as error:
            engine.transcribe(np.zeros(160), 16000)
        assert TEST_KEY not in str(error.value)
        assert handler.call_count == 3
    finally:
        engine.unload()


def test_local_selection_and_missing_key_never_open_http(provider_key, monkeypatch):
    client = Mock(side_effect=AssertionError("unexpected HTTP client"))
    monkeypatch.setattr(cloud_engines.httpx, "Client", client)
    assert isinstance(get_engine(), ParakeetEngine)
    assert isinstance(get_engine({"transcription_engine": "parakeet"}), ParakeetEngine)
    provider_key.assert_not_called()
    provider_key.return_value = None
    with pytest.raises(CloudTranscriptionError, match="API key"):
        DeepgramEngine().transcribe(np.zeros(160), 16000)
    client.assert_not_called()


def test_named_keys_are_isolated_from_openrouter(monkeypatch):
    import keyring
    from keyring.errors import PasswordDeleteError

    stored = {("Chronicle", "openrouter"): "openrouter-key"}

    def delete(service, user):
        if stored.pop((service, user), None) is None:
            raise PasswordDeleteError()

    monkeypatch.setattr(keyring, "get_password", lambda service, user: stored.get((service, user)))
    monkeypatch.setattr(keyring, "set_password", lambda service, user, key: stored.update({(service, user): key}))
    monkeypatch.setattr(keyring, "delete_password", delete)
    monkeypatch.setattr(secrets, "_from_environment", lambda: None)
    secrets.set_transcription_key("Groq", f" {TEST_KEY} ")
    assert secrets.get_transcription_key("groq") == TEST_KEY
    assert secrets.get_transcription_key("deepgram") is None
    secrets.delete_transcription_key("groq")
    secrets.delete_transcription_key("groq")
    assert secrets.get_transcription_key("groq") is None
    assert secrets.get_api_key() == "openrouter-key"
