"""Speech-to-text engine interface (BU177).

The rest of the app talks to a :class:`TranscriptionEngine`; which engine it is
(local Parakeet or an opt-in cloud service) is decided by :func:`get_engine`.

:class:`ParakeetEngine` here is a thin adapter over the process-wide model in
``parakeet.py`` (``get_shared_engine()``): it adds no behaviour, so transcripts
are exactly what the model produced before.
"""
from __future__ import annotations

import logging
from typing import Any, Mapping, Optional, Protocol, runtime_checkable

import numpy as np

from . import parakeet as _parakeet

logger = logging.getLogger(__name__)

DEFAULT_ENGINE = "parakeet"


@runtime_checkable
class TranscriptionEngine(Protocol):
    """What the app needs from a speech-to-text engine."""

    name: str
    is_local: bool

    def transcribe(
        self,
        samples: np.ndarray,
        sample_rate: int,
        language: Optional[str] = None,
        prompt: Optional[str] = None,
    ) -> str: ...

    def transcribe_file(
        self, path: str, language: Optional[str] = None, prompt: Optional[str] = None
    ) -> str: ...

    def load(self) -> None: ...

    def is_loaded(self) -> bool: ...

    def unload(self) -> None: ...


class ParakeetEngine:
    """The local Parakeet model behind the :class:`TranscriptionEngine` interface.

    Args:
        model: An engine with ParakeetEngine's file API (``transcribe(path,
            initial_prompt=None)``, ``load``, ``is_loaded``, ``unload``). None
            means the app-wide shared model, looked up on every call so
            ``parakeet.set_shared_engine`` still takes effect.
    """

    name = "parakeet"
    is_local = True

    def __init__(self, model: Any = None):
        self._model = model

    @property
    def model(self) -> Any:
        return self._model if self._model is not None else _parakeet.get_shared_engine()

    @property
    def uses_shared_model(self) -> bool:
        return self._model is None or self._model is _parakeet.get_shared_engine()

    def transcribe(self, samples, sample_rate, language=None, prompt=None) -> str:
        # Parakeet auto-detects the language and takes no prompt.
        return self.model.transcribe_array(samples, sample_rate)

    def transcribe_file(self, path, language=None, prompt=None) -> str:
        return self.model.transcribe(path, initial_prompt=prompt)

    def load(self) -> None:
        self.model.load()

    def is_loaded(self) -> bool:
        return self.model.is_loaded()

    def unload(self) -> None:
        self.model.unload()

    def get_model_info(self) -> dict:
        return self.model.get_model_info()


class FileEngineView:
    """Presents a :class:`TranscriptionEngine` with the older file call shape
    (``transcribe(path, initial_prompt=None)``) that ``LiveTranscriber`` uses."""

    def __init__(self, engine: TranscriptionEngine):
        self.interface = engine

    def transcribe(self, audio_path, initial_prompt=None) -> str:
        return self.interface.transcribe_file(audio_path, prompt=initial_prompt)

    def load(self) -> None:
        self.interface.load()

    def is_loaded(self) -> bool:
        return self.interface.is_loaded()

    def unload(self) -> None:
        self.interface.unload()


def as_engine(engine: Any) -> TranscriptionEngine:
    """``engine`` as a TranscriptionEngine: returned as is when it already is
    one, otherwise (an older file-API engine) wrapped in :class:`ParakeetEngine`."""
    if isinstance(engine, FileEngineView):
        return engine.interface
    if all(hasattr(engine, attr) for attr in ("name", "is_local", "transcribe_file")):
        return engine
    return ParakeetEngine(engine)


def get_engine(
    preferences: Optional[Mapping[str, Any]] = None,
    *,
    db=None,
    session_id: Optional[int] = None,
    on_status=None,
) -> TranscriptionEngine:
    """Return the selected engine. Bind a fresh engine per live session.

    Pass the database and session ID together to defer live cloud failures.
    Batch callers omit them and receive a cloud error when retries run out.
    """
    preferences = preferences or {}
    choice = preferences.get("transcription_engine") or DEFAULT_ENGINE
    if choice == DEFAULT_ENGINE:
        return ParakeetEngine()
    if choice not in ("groq", "openai", "deepgram"):
        logger.warning("Unknown transcription engine; using %s", DEFAULT_ENGINE)
        return ParakeetEngine()

    from .cloud_engines import (
        CLOUD_UNAVAILABLE, NEEDS_TRANSCRIPTION,
        DeepgramEngine, GroqEngine, OpenAIEngine,
    )

    if (db is None) != (session_id is None):
        raise ValueError("Cloud deferral requires both a database and a session ID.")

    def defer_session():
        db.update_session(session_id, transcription_status=NEEDS_TRANSCRIPTION)
        if on_status is not None:
            on_status(CLOUD_UNAVAILABLE, True)

    engine_type = {"groq": GroqEngine, "openai": OpenAIEngine, "deepgram": DeepgramEngine}[choice]
    return engine_type(
        model=preferences.get("transcription_model"),
        on_unavailable=defer_session if db is not None else None,
    )
