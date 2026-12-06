"""Remember voices across sessions (BU197).

When the user turns on "Remember voices" (Settings -> Privacy), Chronicle keeps
one *centroid* voice embedding per confirmed speaker name. After a new session
is diarized, each detected speaker is compared with those centroids by cosine
similarity; a close match becomes a suggested name ("Ana (suggested)") that the
user confirms or corrects with one click.

Everything stays on this computer in ``voiceprints.json`` inside the data
folder (never in the database, never uploaded). With the feature off nothing is
read or written. Embeddings are a few hundred numbers: they cannot be turned
back into audio, but they are personal data, so the user can forget one person
or everyone (Settings asks for confirmation first).

The file holds::

    {"people":      {name: {"centroid": [...], "count": n}},
     "sessions":    {session_id: {label: {"embedding": [...], "seconds": s}}},
     "suggestions": {session_id: {label: name}}}

``sessions`` is the voice of every speaker of recently diarized sessions, kept
only so that naming a speaker later can learn from it without re-reading audio.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .. import paths

logger = logging.getLogger(__name__)

ENABLED_PREF = "remember_voices"
STRICTNESS_PREF = "voice_match_strictness"
STRICTNESS = {"strict": 0.65, "normal": 0.5}  # minimum cosine similarity
DEFAULT_STRICTNESS = "normal"
MIN_VOICE_SECONDS = 3.0      # less speech than this is too little to recognise a person
MAX_SESSIONS_KEPT = 30       # sessions whose speaker voices are kept for later naming
SUGGESTED_SUFFIX = " (suggested)"

Voices = Dict[int, Tuple[np.ndarray, float]]  # label -> (unit embedding, seconds of speech)


def preferences() -> Tuple[bool, str]:
    """(remember voices?, strictness) from preferences.json; defaults: off, normal."""
    try:
        with open(paths.preferences_path(), "r", encoding="utf-8") as f:
            prefs = json.load(f)
    except (OSError, ValueError):
        return False, DEFAULT_STRICTNESS
    if not isinstance(prefs, dict):
        return False, DEFAULT_STRICTNESS
    strictness = prefs.get(STRICTNESS_PREF)
    return bool(prefs.get(ENABLED_PREF, False)), strictness if strictness in STRICTNESS else DEFAULT_STRICTNESS


def _unit(vector) -> Optional[np.ndarray]:
    v = np.asarray(vector, dtype=np.float64)
    norm = float(np.linalg.norm(v))
    return v / norm if norm > 0 and np.isfinite(norm) else None


def match_voices(voices: Voices, people: Dict[str, np.ndarray], strictness: str = DEFAULT_STRICTNESS
                 ) -> Dict[int, Tuple[str, float]]:
    """Best name for each label: ``{label: (name, similarity)}``.

    A label needs at least :data:`MIN_VOICE_SECONDS` of speech and a similarity
    at or above the strictness threshold. A name is given to one label only
    (the closest one), since two people in a session cannot be the same person.
    """
    threshold = STRICTNESS.get(strictness, STRICTNESS[DEFAULT_STRICTNESS])
    scored = []
    for label, (embedding, seconds) in voices.items():
        v = _unit(embedding)
        if v is None or seconds < MIN_VOICE_SECONDS:
            continue
        for name, centroid in people.items():
            c = _unit(centroid)
            if c is not None and len(c) == len(v):
                score = float(v @ c)
                if score >= threshold:
                    scored.append((score, label, name))
    result: Dict[int, Tuple[str, float]] = {}
    taken = set()
    for score, label, name in sorted(scored, key=lambda s: (-s[0], s[1], s[2])):
        if label not in result and name not in taken:
            result[label] = (name, score)
            taken.add(name)
    return result


class VoiceStore:
    """The local voice file. Thread-safe; every method reloads from disk."""

    def __init__(self, path: Optional[Path] = None):
        self._path = Path(path) if path else None
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        return self._path or paths.data_dir() / "voiceprints.json"

    # -- file ---------------------------------------------------------------

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        for key in ("people", "sessions", "suggestions"):
            if not isinstance(data.get(key), dict):
                data[key] = {}
        return data

    def _save(self, data: dict) -> None:
        if not (data["people"] or data["sessions"] or data["suggestions"]):
            self.path.unlink(missing_ok=True)
            return
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, self.path)

    # -- people -------------------------------------------------------------

    def people(self) -> List[Tuple[str, int]]:
        """``(name, number of sessions it was learned from)``, sorted by name."""
        with self._lock:
            return sorted(((n, int(p.get("count", 1))) for n, p in self._load()["people"].items()),
                          key=lambda item: item[0].casefold())

    @staticmethod
    def _centroids(data: dict) -> Dict[str, np.ndarray]:
        return {n: np.asarray(p["centroid"], dtype=np.float64) for n, p in data["people"].items()
                if isinstance(p, dict) and p.get("centroid")}

    def forget(self, name: str) -> bool:
        """Remove one person's voice (and any suggestion that used it)."""
        with self._lock:
            data = self._load()
            key = next((n for n in data["people"] if n.casefold() == name.casefold()), None)
            if key is None:
                return False
            del data["people"][key]
            for labels in data["suggestions"].values():
                for label in [k for k, n in labels.items() if n.casefold() == key.casefold()]:
                    del labels[label]
            self._save(data)
            return True

    def forget_all(self) -> None:
        """Delete every stored voice: the file itself is removed."""
        with self._lock:
            self.path.unlink(missing_ok=True)
            self.path.with_suffix(".tmp").unlink(missing_ok=True)

    # -- sessions -----------------------------------------------------------

    def record_session(self, session_id: int, voices: Voices, strictness: str = DEFAULT_STRICTNESS
                       ) -> Dict[int, str]:
        """Keep a session's speaker voices and suggest names; returns ``{label: name}``."""
        with self._lock:
            data = self._load()
            matches = match_voices(voices, self._centroids(data), strictness)
            sid = str(session_id)
            data["sessions"][sid] = {str(label): {"embedding": [round(float(x), 6) for x in emb],
                                                  "seconds": round(float(seconds), 1)}
                                     for label, (emb, seconds) in voices.items()}
            data["suggestions"][sid] = {str(label): name for label, (name, _s) in matches.items()}
            for old in sorted((k for k in data["sessions"] if k.isdigit()), key=int)[:-MAX_SESSIONS_KEPT]:
                data["sessions"].pop(old, None)
                data["suggestions"].pop(old, None)
            self._save(data)
            return {label: name for label, (name, _s) in matches.items()}

    def suggestions(self, session_id: int) -> Dict[int, str]:
        with self._lock:
            labels = self._load()["suggestions"].get(str(session_id), {})
            return {int(k): n for k, n in labels.items() if str(k).isdigit()}

    def confirm(self, session_id: int, label: int, name: str) -> bool:
        """The user named this speaker: learn the voice and drop the suggestion.

        Returns True when a voice was learned (the session's voice for that
        label is known and had enough speech).
        """
        name = name.strip()
        with self._lock:
            data = self._load()
            sid = str(session_id)
            data["suggestions"].get(sid, {}).pop(str(label), None)
            entry = data["sessions"].get(sid, {}).get(str(label))
            learned = False
            v = _unit(entry["embedding"]) if entry else None
            if name and v is not None and float(entry.get("seconds", 0)) >= MIN_VOICE_SECONDS:
                key = next((n for n in data["people"] if n.casefold() == name.casefold()), name)
                person = data["people"].get(key)
                count = int(person.get("count", 1)) if person else 0
                old = _unit(person["centroid"]) if person else None
                if old is not None and len(old) == len(v):
                    v = _unit(old * count + v)
                data["people"][key] = {"centroid": [round(float(x), 6) for x in v], "count": count + 1}
                learned = True
            self._save(data)
            return learned


# -- the embedding model ----------------------------------------------------------

def load_extractor():
    """A TitaNet extractor (the same model diarization uses).

    Raises:
        model_manager.ModelNotInstalledError: the diarization models are missing.
    """
    import sherpa_onnx as so

    from .. import model_manager
    from .engine import EMBEDDING_FILE, NUM_THREADS

    embedding = model_manager.local_path(model_manager.SPEAKER_EMBEDDING, EMBEDDING_FILE)
    return so.SpeakerEmbeddingExtractor(
        so.SpeakerEmbeddingExtractorConfig(model=str(embedding), num_threads=NUM_THREADS))


def embed_speech(extractor, pieces: Sequence[np.ndarray]) -> Optional[Tuple[np.ndarray, float]]:
    """One unit embedding for a speaker's audio pieces and the seconds used."""
    from .engine import EMBED_SECONDS, MIN_EMBED_SECONDS, SAMPLE_RATE, _embed

    total, seconds = None, 0.0
    for samples in pieces:
        samples = samples[:int(EMBED_SECONDS * SAMPLE_RATE)]
        length = len(samples) / SAMPLE_RATE
        if length < MIN_EMBED_SECONDS:
            continue
        vector = _embed(extractor, samples)
        if vector is None:
            continue
        total = vector * length if total is None else total + vector * length
        seconds += length
    unit = _unit(total) if total is not None else None
    return (unit, seconds) if unit is not None else None
