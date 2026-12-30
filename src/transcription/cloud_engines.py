"""Opt-in speech-to-text over the providers' prerecorded audio APIs."""
from __future__ import annotations

import io
import mimetypes
import time
from pathlib import Path

import httpx
import soundfile

from .. import secrets
from .parakeet import TranscriptionError

CLOUD_UNAVAILABLE = "Cloud transcription unavailable — will transcribe after the meeting"
NEEDS_TRANSCRIPTION = "needs_transcription"
_MAX_ATTEMPTS = 3
_TIMEOUT = httpx.Timeout(10.0, connect=3.0)


def _audio_content_type(filename):
    if filename.endswith(".wav"):
        return "audio/wav"
    if filename.endswith((".opus", ".ogg", ".oga")):
        return "audio/ogg"
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


class CloudTranscriptionError(TranscriptionError):
    """A safe-to-display failure with no request or response data."""


class _CloudEngine:
    is_local = False
    auth_scheme = "Bearer"

    def __init__(self, model=None, *, transport=None, on_unavailable=None):
        self.model = model or self.default_model
        self._transport = transport
        self._on_unavailable = on_unavailable
        self._client = None
        self._deferred = False

    def load(self):
        if self._client is None:
            self._client = httpx.Client(transport=self._transport, timeout=_TIMEOUT)

    def is_loaded(self):
        return self._client is not None

    def unload(self):
        if self._client is not None:
            self._client.close()
            self._client = None

    def transcribe(self, samples, sample_rate, language=None, prompt=None) -> str:
        if self._deferred:
            return ""
        audio = io.BytesIO()
        soundfile.write(audio, samples, sample_rate, format="WAV", subtype="PCM_16")
        return self._transcribe(audio.getvalue(), "chunk.wav", language, prompt)

    def transcribe_file(self, path, language=None, prompt=None) -> str:
        if self._deferred:
            return ""
        path = Path(path)
        # The provider only needs a filename extension to identify the format.
        return self._transcribe(path.read_bytes(), f"chunk{path.suffix.lower()}", language, prompt)

    def _transcribe(self, audio, filename, language, prompt):
        key = secrets.get_transcription_key(self.name)
        if not key:
            return self._fail("Add the cloud transcription API key and try again.")

        self.load()
        headers = {"Authorization": f"{self.auth_scheme} {key}"}
        for attempt in range(_MAX_ATTEMPTS):
            try:
                response = self._post(audio, filename, language, prompt, headers)
                if response.is_success:
                    text = self._response_text(response.json())
                    if isinstance(text, str):
                        return text.strip()
                elif response.status_code not in (408, 429) and response.status_code < 500:
                    break
            except (httpx.RequestError, ValueError, TypeError, KeyError, IndexError):
                # Provider bodies and HTTP exceptions can contain user content.
                pass
            if attempt + 1 < _MAX_ATTEMPTS:
                time.sleep(0.25 * 2**attempt)
        return self._fail("Cloud transcription failed. Check the connection and provider settings.")

    def _fail(self, message):
        if self._on_unavailable is not None:
            self._on_unavailable()
            self._deferred = True
            return ""
        raise CloudTranscriptionError(message)


class _MultipartEngine(_CloudEngine):
    def _post(self, audio, filename, language, prompt, headers):
        fields = {"model": self.model, "response_format": "json"}
        if language:
            fields["language"] = language
        if prompt:
            fields["prompt"] = prompt
        mime = _audio_content_type(filename)
        return self._client.post(
            self.endpoint, headers=headers, data=fields,
            files={"file": (filename, audio, mime)},
        )

    @staticmethod
    def _response_text(payload):
        return payload["text"]


class GroqEngine(_MultipartEngine):
    name = "groq"
    default_model = "whisper-large-v3-turbo"
    endpoint = "https://api.groq.com/openai/v1/audio/transcriptions"


class OpenAIEngine(_MultipartEngine):
    name = "openai"
    default_model = "gpt-4o-transcribe"
    endpoint = "https://api.openai.com/v1/audio/transcriptions"


class DeepgramEngine(_CloudEngine):
    name = "deepgram"
    default_model = "nova-3"
    endpoint = "https://api.deepgram.com/v1/listen"
    auth_scheme = "Token"

    def _post(self, audio, filename, language, prompt, headers):
        # Nova's keyterm prompting takes terms, not the free-text context.
        params = {"model": self.model, "smart_format": "true"}
        if language:
            params["language"] = language
        else:
            params["detect_language"] = "true"
        mime = _audio_content_type(filename)
        return self._client.post(
            self.endpoint, params=params, content=audio,
            headers={**headers, "Content-Type": mime},
        )

    @staticmethod
    def _response_text(payload):
        return payload["results"]["channels"][0]["alternatives"][0]["transcript"]
