"""Custom answer modes (BU228).

A mode says *how* a question is answered: its instructions, which sources it
may use, how long the answer is and, optionally, which model runs it. Modes
live in preferences, never in the database:

- ``answer_modes``: the ordered list (dicts, see :class:`AnswerMode`)
- ``answer_mode_default``: the id chosen in the companion's chat and main window
- ``answer_mode_auto``: the id auto-answers use

The built-ins are the assistants (Research Helper, Concise Helper, Chronicle
Assistant - ``config.ASSISTANT_AGENTS``), editable and deletable. They are
what the answer box's dropdown lists, in the main window and the companion.
The old "Transcripts" and "General" modes are dropped when read. Anything
malformed falls back to the built-ins, so a broken preference never stops
startup.

Entry points:

- :func:`load_modes(prefs)` / :func:`save_modes(prefs, modes, ...)`
- :func:`get_mode(prefs, mode_id)`, :func:`default_mode(prefs)`
- :func:`auto_answer_mode(prefs_getter)`: the mode for auto-answers
- :func:`build_instructions(mode, has_documents=False)`: the keyword arguments
  for ``AssistantQueryThread`` / ``ask_async``.
- :func:`agent_registry(prefs)`: every mode as an assistant agent, keyed by
  its id, for ``AssistantService.set_answer_modes``.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Callable, List, Optional

from ..config import ASSISTANT_AGENTS, ai_allows_task_models

SOURCE_TRANSCRIPT = "transcript"
SOURCE_DOCUMENTS = "documents"
SOURCE_GENERAL = "general"
SOURCES = (SOURCE_TRANSCRIPT, SOURCE_DOCUMENTS, SOURCE_GENERAL)
SOURCE_LABELS = {
    SOURCE_TRANSCRIPT: "Session transcript",
    SOURCE_DOCUMENTS: "Session documents & notes",
    SOURCE_GENERAL: "General knowledge",
}

MODES_PREF = "answer_modes"
DEFAULT_PREF = "answer_mode_default"
AUTO_PREF = "answer_mode_auto"
OLD_LIVE_PREF = "live_qa_answer_mode"
OLD_CHAT_PREF = "companion_chat_mode"
MAX_NAME = 24

TRANSCRIPT_EVIDENCE = "transcript_evidence_v1"
_EVIDENCE_INSTRUCTIONS = (
    "For each transcript citation, use a standalone Markdown line in this format: "
    "> [Transcript: Meeting Name] 00:02:15, 00:03:00–00:03:18\n"
    "Use the actual session name and only timestamps provided in the transcript "
    "(HH:MM:SS). Use a comma followed by a space between timestamps and one line "
    "per source. When you quote an exact transcript passage, put each line of "
    "that passage immediately below its citation, prefixed with '> ' and without "
    "adding quotation marks. Leave a blank line after the group. This format is "
    "only for transcript evidence. Keep document and screenshot references as "
    "requested elsewhere and never invent a source, quote, or timestamp."
)


@dataclass
class AnswerMode:
    id: str
    name: str
    instructions: str = ""
    sources: List[str] = field(default_factory=lambda: list(SOURCES))
    model: Optional[str] = None
    builtin: bool = False

    @property
    def tooltip(self) -> str:
        used = ", ".join(SOURCE_LABELS[s].lower() for s in self.sources) or "no sources"
        return f"{self.name}: answers from {used}"

    def to_dict(self) -> dict:
        return asdict(self)


# The pre-assistant modes; dropped when stored modes are read.
LEGACY_IDS = ("transcripts", "general")
# Assistants that answer only from the session (the evidence-only rules).
_SESSION_ONLY = (SOURCE_TRANSCRIPT, SOURCE_DOCUMENTS)


def builtin_modes() -> List[AnswerMode]:
    """Fresh copies of the assistants, the default one first."""
    agents = ASSISTANT_AGENTS.get("agents", {})
    default = ASSISTANT_AGENTS.get("default")
    order = sorted(agents, key=lambda key: key != default)
    modes = []
    for key in order:
        info = agents[key]
        sources = list(SOURCES) if key == "research_helper" else list(_SESSION_ONLY)
        modes.append(AnswerMode(key, str(info.get("label", key))[:MAX_NAME],
                                info.get("system_instruction", ""), sources, None, True))
    return modes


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
    model = raw.get("model") if isinstance(raw.get("model"), str) and raw.get("model") else None
    instructions = raw.get("instructions") if isinstance(raw.get("instructions"), str) else ""
    return AnswerMode(mode_id.strip(), name.strip()[:MAX_NAME], instructions, sources,
                      model, mode_id.strip() in ASSISTANT_AGENTS.get("agents", {}))


def load_modes(prefs) -> List[AnswerMode]:
    """The ordered modes; the built-ins when the pref is missing or malformed."""
    raw = (prefs or {}).get(MODES_PREF) if isinstance(prefs, dict) else None
    modes, seen, legacy = [], set(), False
    if isinstance(raw, list):
        for item in raw:
            mode = _clean(item)
            if mode is None or mode.id in seen:
                continue
            seen.add(mode.id)
            if mode.id in LEGACY_IDS:
                legacy = True
                continue
            modes.append(mode)
    if legacy:
        # Saved before the assistants were modes: add them, keep the user's own.
        modes = [m for m in builtin_modes() if m.id not in seen] + modes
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
    modes = load_modes(prefs)
    picked = _pick(prefs, modes, AUTO_PREF, OLD_LIVE_PREF)
    stored = prefs.get(AUTO_PREF) if isinstance(prefs, dict) else None
    if stored != picked and any(m.id == "concise_helper" for m in modes):
        return "concise_helper"  # short answers suit questions heard in a meeting
    return picked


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


def evidence_presentation(mode: AnswerMode) -> Optional[str]:
    """Only the predefined transcript-enabled instructions use this contract."""
    original = builtin(mode.id) if mode.builtin else None
    if (original is not None and mode.instructions.strip() == original.instructions.strip()
            and SOURCE_TRANSCRIPT in mode.sources):
        return TRANSCRIPT_EVIDENCE
    return None


def configured_evidence_presentation(service, agent_id) -> Optional[str]:
    """Read the presentation from the resolved service mode at dispatch time."""
    agent = getattr(service, "_agents", {}).get(agent_id) or {}
    return TRANSCRIPT_EVIDENCE if agent.get("presentation") == TRANSCRIPT_EVIDENCE else None


def stored_evidence_presentation(message) -> Optional[str]:
    """Use versioned provenance if persisted separately from the answer text."""
    if message.get("role") == "assistant" and message.get("presentation") == TRANSCRIPT_EVIDENCE:
        return TRANSCRIPT_EVIDENCE
    return None


def build_instructions(mode: AnswerMode, has_documents: bool = False) -> dict:
    """Turn ``mode`` into keyword arguments for an answer.

    Keys: ``system_instruction``, ``use_context``, ``sources`` (tuple),
    ``max_tokens`` (None keeps the caller's) and ``model`` (None = the AI page's).
    Unchecked sources really stay out: no transcript and no documents means no
    session context is fetched at all.
    """
    instruction = (mode.instructions or "").strip()
    if not instruction:
        instruction = "Answer the question clearly and accurately."
    rules = []
    session = [s for s in mode.sources if s != SOURCE_GENERAL]
    if session and SOURCE_GENERAL not in mode.sources:
        rules.append("Answer only from the session material you were given. If it does not "
                     "contain the answer, say so plainly instead of guessing.")
    if evidence_presentation(mode):
        rules.append(_EVIDENCE_INSTRUCTIONS)
    if rules:
        instruction = instruction + "\n\n" + "\n".join(rules)
    return {
        "system_instruction": instruction,
        "use_context": bool(session),
        "sources": tuple(mode.sources),
        "max_tokens": None,  # how long to answer belongs in the instructions
        # A mode's model applies only where the service offers a model list.
        "model": mode.model if ai_allows_task_models() else None,
    }


def chip_list(prefs) -> list:
    """``[(id, name, tooltip)]`` in list order (what chips show)."""
    return [(m.id, m.name, m.tooltip) for m in load_modes(prefs)]


def agent_registry(prefs) -> dict:
    """Every mode as an assistant agent: ``{id: {label, system_instruction,
    sources, use_context, max_tokens, answer_model}}``. The answer box's
    dropdown sends a mode id as its agent id; the service answers with this."""
    registry = {}
    for mode in load_modes(prefs):
        kwargs = build_instructions(mode)
        registry[mode.id] = {
            "label": mode.name,
            "system_instruction": kwargs["system_instruction"],
            "sources": kwargs["sources"],
            "use_context": kwargs["use_context"],
            "max_tokens": kwargs["max_tokens"],
            "answer_model": kwargs["model"],
            "presentation": evidence_presentation(mode),
        }
    return registry
