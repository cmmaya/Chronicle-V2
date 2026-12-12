"""Study mode (BU199): study guide, flashcards, practice questions and key terms.

Material comes from one lecture or a whole course folder. Each lecture is
labelled L1, L2, ... and every transcript line and screenshot carries that
label and its time, so the model can cite where an item came from. Items
whose citation does not resolve to a real transcript moment are dropped; the
rest are linked to that moment and to the slide screenshot on screen then.

A folder is fitted into the model's context by giving every lecture an equal
share of a character budget and, when a lecture is longer than its share,
keeping evenly spaced passages from it, so ten lectures are all covered.

Generated material and flashcard review results are stored as JSON files in
``<data folder>/study`` (no schema change).
"""
from __future__ import annotations

import csv
import io
import json
import re
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

OUTPUTS = (
    ("guide", "Study guide"),
    ("flashcards", "Flashcards"),
    ("questions", "Practice questions"),
    ("glossary", "Key terms"),
)
DIFFICULTIES = (("Easy", "easy"), ("Medium", "medium"), ("Hard", "hard"))
LANGUAGES = ("", "English", "Spanish", "French", "German", "Portuguese", "Italian")
FOLDER_SESSIONS = (("All transcribed lectures", "all"), ("Latest 5 lectures", "latest5"),
                   ("Latest 10 lectures", "latest10"))
DEFAULTS = {"difficulty": "medium", "count": 10, "language": "", "folder_sessions": "all"}

CONTEXT_CHARS = 120_000
PASSAGE_LINES = 6
SCREENSHOT_TEXT_CHARS = 180

_FIELDS = {
    "guide": ("heading", "text"),
    "flashcards": ("front", "back"),
    "questions": ("question", "answer"),
    "glossary": ("term", "definition"),
}

_TASKS = {
    "guide": ("Write a study guide: the main topics in teaching order. Each item is one topic "
              'with a short heading and a Markdown explanation: {{"heading": "...", "text": "..."}}.'),
    "flashcards": ('Write {count} flashcards. Each item: {{"front": "question or cue", '
                   '"back": "short answer"}}.'),
    "questions": ('Write {count} practice exam questions with model answers. Each item: '
                  '{{"question": "...", "answer": "..."}}.'),
    "glossary": ('List the key terms a student must know, with a one or two sentence definition '
                 'as used in the lectures. Each item: {{"term": "...", "definition": "..."}}.'),
}

_DIFFICULTY_RULES = {
    "easy": "Difficulty: easy. Focus on definitions and the main ideas.",
    "medium": "Difficulty: medium. Mix recall with understanding and simple application.",
    "hard": "Difficulty: hard. Ask for reasoning, comparisons and application to new cases.",
}

_SYSTEM_PROMPT = (
    "You turn lecture transcripts into study material for a student. Use only what the "
    "lectures say; never invent facts, formulas, dates or names. Transcript lines look like "
    "[L2 10:14:05] text, where L2 is the lecture and 10:14:05 the time. Slide screenshots look "
    "like [L2 10:13:40 IMG 17] description.\n\n"
    "Reply with only a JSON array, no other text. Every item also has \"source\": the "
    "\"L<n> HH:MM:SS\" label of the transcript line it comes from, and, when a slide screenshot "
    "shows it, \"screenshot\": the IMG number."
)


class StudyError(Exception):
    """A plain-language reason study material could not be made."""


def _clock(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")


def preferences(prefs):
    """Study settings from a preferences dict, with friendly defaults."""
    prefs = prefs or {}
    try:
        count = max(3, min(30, int(prefs.get("study_count", DEFAULTS["count"]))))
    except (TypeError, ValueError):
        count = DEFAULTS["count"]
    difficulty = prefs.get("study_difficulty", DEFAULTS["difficulty"])
    if difficulty not in dict(_DIFFICULTY_RULES):
        difficulty = DEFAULTS["difficulty"]
    folder_sessions = prefs.get("study_folder_sessions", DEFAULTS["folder_sessions"])
    if folder_sessions not in {value for _label, value in FOLDER_SESSIONS}:
        folder_sessions = DEFAULTS["folder_sessions"]
    return {"difficulty": difficulty, "count": count,
            "language": prefs.get("study_language", "") or "",
            "folder_sessions": folder_sessions}


def folder_sessions(db, folder_id, policy="all"):
    """Transcribed sessions of a folder, oldest first, and the ids to tick by default."""
    sessions = [s for s in db.list_sessions(folder_id=folder_id)
                if s.get("transcription_status") == "transcribed" or db.has_transcripts(s["id"])]
    sessions.sort(key=lambda s: (s.get("start_time") or 0, s["id"]))
    keep = {"latest5": 5, "latest10": 10}.get(policy)
    chosen = sessions[-keep:] if keep else sessions
    return sessions, [s["id"] for s in chosen]


# -- Sources --------------------------------------------------------------------

def collect_sources(db, session_ids):
    """One source per session that has transcript text, labelled L1, L2, ..."""
    sources = []
    for session_id in session_ids:
        lines = []
        for row in db.get_transcripts(session_id):
            text = (row.get("text") or "").strip()
            if text and row.get("timestamp") is not None:
                speaker = row.get("speaker_name")
                lines.append((int(row["timestamp"]), f"{speaker}: {text}" if speaker else text))
        if not lines:
            continue
        shots = []
        for shot in db.get_screenshots(session_id):
            about = " ".join((shot.get(key) or "").strip() for key in
                             ("description", "ai_summary", "preview_description", "visible_text")
                             if shot.get(key))
            shots.append({"id": shot["id"], "timestamp": int(shot["timestamp"]),
                          "text": " ".join(about.split())[:SCREENSHOT_TEXT_CHARS]})
        session = db.get_session(session_id) or {}
        sources.append({"ref": f"L{len(sources) + 1}", "session_id": session_id,
                        "name": session.get("name") or f"Session {session_id}",
                        "lines": lines, "screenshots": shots})
    return sources


def _fit(entries, budget):
    """Keep ``entries`` (strings in time order) within ``budget`` characters by
    taking evenly spaced passages of PASSAGE_LINES lines across the lecture."""
    if sum(len(entry) + 1 for entry in entries) <= budget:
        return entries
    passages = [entries[i:i + PASSAGE_LINES] for i in range(0, len(entries), PASSAGE_LINES)]
    average = max(1, sum(len(e) + 1 for e in entries) // len(passages))
    wanted = max(1, min(len(passages), budget // average))
    step = len(passages) / wanted
    picked, used = [], 0
    for index in sorted({int(i * step) for i in range(wanted)}):
        size = sum(len(e) + 1 for e in passages[index])
        if used + size > budget and picked:
            break
        picked.extend(passages[index])
        used += size
    return picked


def build_context(sources, budget=CONTEXT_CHARS):
    """The lectures as cited text; each lecture gets an equal share of ``budget``."""
    if not sources:
        raise StudyError("No transcript text found. Transcribe the lecture first.")
    share = max(2_000, budget // len(sources))
    parts = []
    for source in sources:
        ref = source["ref"]
        entries = [(ts, f"[{ref} {_clock(ts)}] {text}") for ts, text in source["lines"]]
        entries += [(shot["timestamp"], f"[{ref} {_clock(shot['timestamp'])} IMG {shot['id']}] "
                     f"{shot['text'] or 'slide'}") for shot in source["screenshots"]]
        entries.sort(key=lambda entry: entry[0])
        kept = _fit([text for _ts, text in entries], share)
        parts.append(f"## {ref}: {source['name']}\n" + "\n".join(kept))
    return "\n\n".join(parts)


def build_messages(kind, context, difficulty="medium", count=10, language=""):
    rules = [_TASKS[kind].format(count=count), _DIFFICULTY_RULES.get(difficulty, "")]
    rules.append(f"Write in {language}." if language
                 else "Write in the language of the lectures.")
    return [{"role": "system", "content": _SYSTEM_PROMPT + "\n\n" + "\n".join(r for r in rules if r)},
            {"role": "user", "content": "Lectures:\n\n" + context}]


# -- Replies --------------------------------------------------------------------

def _parse_json(reply):
    text = (reply or "").strip()
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < start:
        raise StudyError("The AI reply could not be read. Try Generate again.")
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        raise StudyError("The AI reply could not be read. Try Generate again.")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


_SOURCE = re.compile(r"\[?\s*(L\d+)?\s*(\d{1,2}):(\d{2})(?::(\d{2}))?")


def resolve_citation(label, sources):
    """(source, timestamp) for a "L2 10:14:05" label, snapped to the nearest
    real transcript line of that lecture, or (None, None)."""
    match = _SOURCE.search(str(label or ""))
    if not match or not sources:
        return None, None
    ref = match[1]
    if ref:
        source = next((s for s in sources if s["ref"] == ref.upper()), None)
    else:
        source = sources[0] if len(sources) == 1 else None
    if source is None:
        return None, None
    wanted = int(match[2]) * 3600 + int(match[3]) * 60 + int(match[4] or 0)

    def distance(timestamp):
        moment = datetime.fromtimestamp(timestamp)
        return abs(moment.hour * 3600 + moment.minute * 60 + moment.second - wanted)

    timestamp = min((ts for ts, _text in source["lines"]), key=distance)
    return source, timestamp


def _screenshot_for(source, timestamp, cited=None):
    """The cited screenshot when it belongs to this lecture, else the slide on
    screen at ``timestamp`` (the latest screenshot taken at or before it)."""
    shots = source["screenshots"]
    try:
        cited = int(str(cited).replace("IMG", "").strip()) if cited not in (None, "") else None
    except ValueError:
        cited = None
    if cited is not None and any(shot["id"] == cited for shot in shots):
        return cited
    earlier = [shot for shot in shots if shot["timestamp"] <= timestamp]
    return max(earlier, key=lambda shot: shot["timestamp"])["id"] if earlier else None


def parse_reply(kind, reply, sources):
    """Study items with resolved citations; uncited or empty items are dropped."""
    first, second = _FIELDS[kind]
    items = []
    for raw in _parse_json(reply):
        a, b = str(raw.get(first) or "").strip(), str(raw.get(second) or "").strip()
        if not a or not b:
            continue
        source, timestamp = resolve_citation(raw.get("source") or raw.get("time"), sources)
        if source is None:
            continue
        items.append({"id": uuid4().hex, first: a, second: b,
                      "session_id": source["session_id"], "session_name": source["name"],
                      "timestamp": timestamp, "time": _clock(timestamp),
                      "screenshot_id": _screenshot_for(source, timestamp, raw.get("screenshot"))})
    if not items:
        raise StudyError("The AI did not return any items linked to the lectures. "
                         "Try Generate again.")
    return items


def default_call(messages):
    """Send ``messages`` through the configured AI service (BU185/186 routing)."""
    from ..summarization.generator import SummaryError, SummaryGenerator

    try:
        return SummaryGenerator()._call_api(messages)[0]
    except SummaryError as error:
        raise StudyError(f"Could not reach the AI service. Check Settings → AI. ({error})")


def generate(db, session_ids, kinds, difficulty="medium", count=10, language="", call=None):
    """Make the requested outputs. Blocking; run it off the UI thread.

    Returns {"items": {kind: [...]}, "errors": {kind: message}}; one failing
    output does not lose the others."""
    sources = collect_sources(db, session_ids)
    context = build_context(sources)
    call = call or default_call
    items, errors = {}, {}
    for kind in kinds:
        try:
            reply = call(build_messages(kind, context, difficulty, count, language))
            items[kind] = parse_reply(kind, reply, sources)
        except StudyError as error:
            errors[kind] = str(error)
    if not items:
        raise StudyError(next(iter(errors.values()), "Nothing was generated."))
    return {"items": items, "errors": errors}


# -- Storage --------------------------------------------------------------------

class StudyStore:
    """Generated material and flashcard review results, one JSON file per
    session or folder under ``<data folder>/study``."""

    def __init__(self, root=None):
        if root is None:
            from .. import paths
            root = paths.data_dir() / "study"
        self.root = Path(root)

    @staticmethod
    def key(session_id=None, folder_id=None):
        return f"folder-{folder_id}" if folder_id is not None else f"session-{session_id}"

    def _path(self, key):
        return self.root / f"{key}.json"

    def load(self, key):
        try:
            data = json.loads(self._path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"items": {}, "reviews": {}}
        if not isinstance(data, dict):
            return {"items": {}, "reviews": {}}
        data.setdefault("items", {})
        data.setdefault("reviews", {})
        return data

    def save(self, key, data):
        self.root.mkdir(parents=True, exist_ok=True)
        path = self._path(key)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    def store_generated(self, key, result, session_ids, settings):
        """Replace the generated outputs; review results of removed cards are dropped."""
        data = self.load(key)
        data["items"].update(result["items"])
        live = {card["id"] for card in data["items"].get("flashcards", [])}
        data["reviews"] = {cid: value for cid, value in data["reviews"].items() if cid in live}
        data.update({"session_ids": list(session_ids), "settings": dict(settings),
                     "generated_at": int(time.time())})
        self.save(key, data)
        return data

    def record_review(self, key, card_id, knew):
        data = self.load(key)
        data["reviews"][card_id] = {"knew": bool(knew), "at": int(time.time())}
        self.save(key, data)
        return data


# -- Anki export ----------------------------------------------------------------

def anki_csv(cards):
    """Flashcards as an Anki-importable CSV: Front, Back, Source (lecture and time)."""
    out = io.StringIO()
    out.write("#separator:comma\n#html:false\n#columns:Front,Back,Source\n")
    writer = csv.writer(out, lineterminator="\n")
    for card in cards:
        writer.writerow([card["front"], card["back"],
                         f"{card.get('session_name', '')} {card.get('time', '')}".strip()])
    return out.getvalue()
