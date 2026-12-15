"""Speech-to-text engine interface (BU177).

The rest of the app talks to a :class:`TranscriptionEngine`; which engine it is
(local Parakeet or an opt-in cloud service) is decided by :func:`get_engine`.

:class:`ParakeetEngine` here is a thin adapter over the process-wide model in
``parakeet.py`` (``get_shared_engine()``): it adds no behaviour, so transcripts
are exactly what the model produced before.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Mapping, Optional, Protocol, runtime_checkable

import numpy as np

from . import parakeet as _parakeet
from .. import paths

logger = logging.getLogger(__name__)

DEFAULT_ENGINE = "parakeet"


LANGUAGES = {
    "en": "English", "es": "Spanish", "bg": "Bulgarian", "hr": "Croatian",
    "cs": "Czech", "da": "Danish", "nl": "Dutch", "et": "Estonian",
    "fi": "Finnish", "fr": "French", "de": "German", "el": "Greek",
    "hu": "Hungarian", "it": "Italian", "lv": "Latvian", "lt": "Lithuanian",
    "mt": "Maltese", "pl": "Polish", "pt": "Portuguese", "ro": "Romanian",
    "sk": "Slovak", "sl": "Slovenian", "sv": "Swedish", "ru": "Russian",
    "uk": "Ukrainian", "ja": "Japanese", "ko": "Korean", "zh": "Chinese",
}

_LANGUAGE_WORDS = {
    "en": frozenset("the and with from this that these those have they were will would should could about because for our their your is are we".split()),
    "es": frozenset("las los una con para del este esta estos estas usted ustedes nosotros tienen hemos sobre porque pero nuestro nuestra sus son que por más también".split()),
}


def detect_transcript_language(text: str) -> str:
    """Estimate English/Spanish from distinct common words; abstain on short or ambiguous text."""
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    english = len(words & _LANGUAGE_WORDS["en"])
    spanish = len(words & _LANGUAGE_WORDS["es"])
    if min(english, spanish) >= 3:
        return "mul"
    if english >= 2 and spanish == 0:
        return "en"
    if spanish >= 2 and english == 0:
        return "es"
    return "und"


def language_preference(key: str):
    try:
        return json.loads(paths.preferences_path().read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError, AttributeError):
        return None


class TranscriptText(str):
    """Text with a language reported by the recognizer, compatible with text callers."""

    def __new__(cls, text, language):
        value = super().__new__(cls, text)
        value.detected_language = language
        return value

    def strip(self, chars=None):
        return TranscriptText(super().strip(chars), self.detected_language)


class LanguageHintEngine:
    """Bind a session's hint to file and array calls through the engine interface."""

    def __init__(self, engine, language):
        self.engine = engine
        self.language = language if language in LANGUAGES else None

    def __getattr__(self, name):
        return getattr(self.engine, name)

    def transcribe(self, samples, sample_rate, language=None, prompt=None):
        return self.engine.transcribe(samples, sample_rate, language or self.language, prompt)

    def transcribe_file(self, path, language=None, prompt=None):
        return self.engine.transcribe_file(path, language or self.language, prompt)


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

    class DetectedLanguage:
        def _response_text(self, payload):
            text = super()._response_text(payload)
            language = payload.get("language")
            if self.name == "deepgram":
                language = payload["results"]["channels"][0].get("detected_language")
            if not isinstance(language, str):
                return text
            language = language.lower()
            code = next((code for code, label in LANGUAGES.items()
                         if label.lower() == language), language.split("-")[0])
            return TranscriptText(text, code) if isinstance(text, str) and code in LANGUAGES else text

    class LanguageGroq(DetectedLanguage, GroqEngine):
        pass

    class LanguageOpenAI(DetectedLanguage, OpenAIEngine):
        pass

    class LanguageDeepgram(DetectedLanguage, DeepgramEngine):
        pass

    engine_type = {"groq": LanguageGroq, "openai": LanguageOpenAI,
                   "deepgram": LanguageDeepgram}[choice]
    return engine_type(
        model=preferences.get("transcription_model"),
        on_unavailable=defer_session if db is not None else None,
    )
