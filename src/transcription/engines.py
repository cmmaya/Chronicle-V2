"""Speech-to-text engine interface (BU177).

The rest of the app talks to a :class:`TranscriptionEngine`; which engine it is
(local Parakeet today, cloud services later) is decided by :func:`get_engine`.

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


def get_engine(preferences: Optional[Mapping[str, Any]] = None) -> TranscriptionEngine:
    """The engine the user has configured (only Parakeet exists for now)."""
    choice = (preferences or {}).get("transcription_engine") or DEFAULT_ENGINE
    if choice != DEFAULT_ENGINE:
        logger.warning("Unknown transcription engine %r; using %s", choice, DEFAULT_ENGINE)
    return ParakeetEngine()
