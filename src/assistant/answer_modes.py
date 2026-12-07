"""Custom answer modes (BU228).

A mode says *how* a question is answered: its instructions, which sources it
may use, how long the answer is and, optionally, which model runs it. Modes
live in preferences, never in the database:

- ``answer_modes``: the ordered list (dicts, see :class:`AnswerMode`)
- ``answer_mode_default``: the id chosen in the companion's chat and main window
- ``answer_mode_auto``: the id auto-answers use

The built-ins "Transcripts" and "General" are editable presets. Anything
malformed falls back to them, so a broken preference never stops startup.

Entry points:

- :func:`load_modes(prefs)` / :func:`save_modes(prefs, modes, ...)`
- :func:`get_mode(prefs, mode_id)`, :func:`default_mode(prefs)`
- :func:`auto_answer_mode(prefs_getter)`: the mode for auto-answers
- :func:`build_instructions(mode, has_documents=False)`: the keyword arguments
  for ``AssistantQueryThread`` / ``ask_async``.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional

from ..config import LIVE_QA

SOURCE_TRANSCRIPT = "transcript"
SOURCE_DOCUMENTS = "documents"
SOURCE_GENERAL = "general"
SOURCES = (SOURCE_TRANSCRIPT, SOURCE_DOCUMENTS, SOURCE_GENERAL)
SOURCE_LABELS = {
    SOURCE_TRANSCRIPT: "Session transcript",
    SOURCE_DOCUMENTS: "Session documents & notes",
    SOURCE_GENERAL: "General knowledge",
}

LENGTHS = ("short", "normal", "detailed")
LENGTH_LABELS = {"short": "Short", "normal": "Normal", "detailed": "Detailed"}
_LENGTH_RULES = {
    "short": "Keep the answer very short: one or two sentences.",
    "normal": "",
    "detailed": "Give a thorough, detailed answer; use a short list when it helps.",
}
_LENGTH_TOKENS = {"short": 250, "normal": None, "detailed": 1500}

MODES_PREF = "answer_modes"
DEFAULT_PREF = "answer_mode_default"
AUTO_PREF = "answer_mode_auto"
OLD_LIVE_PREF = "live_qa_answer_mode"
OLD_CHAT_PREF = "companion_chat_mode"
MAX_NAME = 24


@dataclass
class AnswerMode:
    id: str
    name: str
    instructions: str = ""
    sources: List[str] = field(default_factory=lambda: list(SOURCES))
    length: str = "normal"
    model: Optional[str] = None
    builtin: bool = False

    @property
    def tooltip(self) -> str:
        used = ", ".join(SOURCE_LABELS[s].lower() for s in self.sources) or "no sources"
        return f"{self.name}: {LENGTH_LABELS[self.length].lower()} answers from {used}"

    def to_dict(self) -> dict:
        return asdict(self)


def builtin_modes() -> List[AnswerMode]:
    """Fresh copies of the two presets (the pre-BU228 answer modes)."""
    texts = LIVE_QA.get("answer_instructions", {})
    notes = {m["id"]: m for m in LIVE_QA.get("answer_modes", [])}
    return [
        AnswerMode("transcripts", notes.get("transcripts", {}).get("label", "Transcripts"),
                   texts.get("transcripts", ""), list(SOURCES), "normal", None, True),
        AnswerMode("general", notes.get("general", {}).get("label", "General"),
                   texts.get("general", ""), [SOURCE_GENERAL], "normal", None, True),
    ]


def builtin(mode_id: str) -> Optional[AnswerMode]:
    return next((m for m in builtin_modes() if m.id == mode_id), None)


def _clean(raw) -> Optional[AnswerMode]:
    if not isinstance(raw, dict):
        return None
    mode_id = raw.get("id")
    name = raw.get("name")
    if not isinstance(mode_id, str) or not mode_id.strip():
        return None
    if not isinstance(name, str) or not name.strip():
        return None
    sources = raw.get("sources")
    if not isinstance(sources, (list, tuple)):
        sources = list(SOURCES)
    sources = [s for s in SOURCES if s in sources]
    length = raw.get("length") if raw.get("length") in LENGTHS else "normal"
    model = raw.get("model") if isinstance(raw.get("model"), str) and raw.get("model") else None
    instructions = raw.get("instructions") if isinstance(raw.get("instructions"), str) else ""
    return AnswerMode(mode_id.strip(), name.strip()[:MAX_NAME], instructions, sources, length,
                      model, mode_id.strip() in ("transcripts", "general"))


def load_modes(prefs) -> List[AnswerMode]:
    """The ordered modes; the built-ins when the pref is missing or malformed."""
    raw = (prefs or {}).get(MODES_PREF) if isinstance(prefs, dict) else None
    modes, seen = [], set()
    if isinstance(raw, list):
        for item in raw:
            mode = _clean(item)
            if mode is not None and mode.id not in seen:
                seen.add(mode.id)
                modes.append(mode)
    return modes or builtin_modes()


def _pick(prefs, modes, key, *fallback_keys) -> str:
    ids = [m.id for m in modes]
    prefs = prefs if isinstance(prefs, dict) else {}
    for k in (key, *fallback_keys):
        value = prefs.get(k)
        if value in ids:
            return value
    return ids[0]


def default_mode_id(prefs) -> str:
    """The chosen mode; migrates from ``companion_chat_mode``/``live_qa_answer_mode``."""
    return _pick(prefs, load_modes(prefs), DEFAULT_PREF, OLD_CHAT_PREF, OLD_LIVE_PREF)


def auto_mode_id(prefs) -> str:
    return _pick(prefs, load_modes(prefs), AUTO_PREF, OLD_LIVE_PREF)


def get_mode(prefs, mode_id) -> AnswerMode:
    modes = load_modes(prefs)
    return next((m for m in modes if m.id == mode_id), modes[0])


def default_mode(prefs) -> AnswerMode:
    return get_mode(prefs, default_mode_id(prefs))


def auto_answer_mode(prefs_getter: Callable) -> AnswerMode:
    """The mode auto-answers use. ``prefs_getter(key, default)`` is e.g.
    ``bridge.get_pref``; pair it with :func:`build_instructions`."""
    prefs = {k: prefs_getter(k, None) for k in (MODES_PREF, AUTO_PREF, OLD_LIVE_PREF)}
    return get_mode(prefs, auto_mode_id(prefs))


def modes_from_getter(prefs_getter: Callable) -> dict:
    """The answer-mode prefs as a dict, read through ``get_pref``-style getter."""
    keys = (MODES_PREF, DEFAULT_PREF, AUTO_PREF, OLD_LIVE_PREF, OLD_CHAT_PREF)
    return {k: prefs_getter(k, None) for k in keys}


def new_id(name: str, taken) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "mode").lower()).strip("-") or "mode"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def validate(modes: List[AnswerMode]) -> Optional[str]:
    """Why ``modes`` can't be saved, in plain words, or None."""
    if not modes:
        return "Keep at least one answer mode."
    ids = [m.id for m in modes]
    if len(set(ids)) != len(ids):
        return "Two modes share the same id."
    for mode in modes:
        if not mode.name.strip():
            return "Every mode needs a name."
    return None


def save_values(modes: List[AnswerMode], default_id: str = None, auto_id: str = None) -> dict:
    """The preference values to write for ``modes`` (raises ValueError when invalid)."""
    problem = validate(modes)
    if problem:
        raise ValueError(problem)
    ids = [m.id for m in modes]
    return {
        MODES_PREF: [m.to_dict() for m in modes],
        DEFAULT_PREF: default_id if default_id in ids else ids[0],
        AUTO_PREF: auto_id if auto_id in ids else ids[0],
    }


def can_delete(modes: List[AnswerMode]) -> bool:
    return len(modes) > 1


def build_instructions(mode: AnswerMode, has_documents: bool = False) -> dict:
    """Turn ``mode`` into keyword arguments for an answer.

    Keys: ``system_instruction``, ``use_context``, ``sources`` (tuple),
    ``max_tokens`` (None keeps the caller's) and ``model`` (None = the AI page's).
    Unchecked sources really stay out: no transcript and no documents means no
    session context is fetched at all.
    """
    instruction = (mode.instructions or "").strip()
    preset = builtin(mode.id)
    if (mode.id == "transcripts" and preset is not None and instruction == preset.instructions.strip()
            and has_documents and SOURCE_DOCUMENTS in mode.sources):
        instruction = LIVE_QA.get("answer_instruction_with_documents") or instruction
    if not instruction:
        instruction = "Answer the question clearly and accurately."
    rules = []
    session = [s for s in mode.sources if s != SOURCE_GENERAL]
    if session and SOURCE_GENERAL not in mode.sources:
        rules.append("Answer only from the session material you were given. If it does not "
                     "contain the answer, say so plainly instead of guessing.")
    if _LENGTH_RULES.get(mode.length):
        rules.append(_LENGTH_RULES[mode.length])
    if rules:
        instruction = instruction + "\n\n" + "\n".join(rules)
    return {
        "system_instruction": instruction,
        "use_context": bool(session),
        "sources": tuple(mode.sources),
        "max_tokens": _LENGTH_TOKENS.get(mode.length),
        "model": mode.model,
    }


def chip_list(prefs) -> list:
    """``[(id, name, tooltip)]`` in list order (what chips show)."""
    return [(m.id, m.name, m.tooltip) for m in load_modes(prefs)]
