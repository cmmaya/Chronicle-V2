"""Action items: who does what by when, linked to where it was said (BU198).

``extract_action_items`` asks the configured AI service (BU185/186 routing,
through ``SummaryGenerator._call_api``) for JSON, resolves relative dates such
as "next Friday" against the session date and stores the result. It blocks, so
callers run it off the UI thread.
"""

import json
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

CHUNK_CHARS = 12000
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                 "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}

PROMPT = """You extract action items from a meeting or lecture transcript.
The session took place on {session_date} ({weekday}). Each transcript line starts with
[seconds from the start] and may name the speaker.

Return ONLY a JSON array. Each element is an object with:
  "task": what must be done, one short sentence starting with a verb
  "owner": the person responsible (use the speaker's name when someone commits with "I will"), or ""
  "due": the due date as YYYY-MM-DD when it can be worked out from the session date, else ""
  "due_text": the deadline wording as spoken (for example "next Friday"), or ""
  "at": the [seconds] value of the line where it was said, as a number
Only include real commitments, assignments, homework or deadlines. Do not invent items.
If there are none, return [].

Transcript:
{transcript}"""


class ActionItemError(Exception):
    """A plain-language reason extraction failed."""


# -- dates ---------------------------------------------------------------------

def _to_date(value) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.fromtimestamp(float(value)).date()


def resolve_due_date(text: str, session_date) -> Optional[str]:
    """Resolve a spoken deadline to ``YYYY-MM-DD`` relative to the session date.

    Handles ISO dates, today, tomorrow, "(this|next) <weekday>", a bare weekday
    (its next occurrence after the session date), "next week", "end of the
    week", "in N days/weeks/months". "next Friday" is the Friday of the calendar
    week after the session's. Returns None when nothing can be worked out."""
    base = _to_date(session_date)
    phrase = " ".join((text or "").lower().replace(",", " ").split())
    if not phrase:
        return None
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", phrase)
    if iso:
        try:
            return date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3))).isoformat()
        except ValueError:
            return None
    phrase = re.sub(r"^(by|before|on|until|due|at the)\s+", "", phrase)
    if re.match(r"(today|tonight|end of (the )?day|eod)\b", phrase):
        return base.isoformat()
    if phrase.startswith("tomorrow"):
        return (base + timedelta(days=1)).isoformat()
    match = re.match(r"(this|next)?\s*(" + "|".join(_WEEKDAYS) + r")\b", phrase)
    if match:
        target = _WEEKDAYS.index(match.group(2))
        if match.group(1) == "next":
            monday = base - timedelta(days=base.weekday())
            return (monday + timedelta(days=7 + target)).isoformat()
        ahead = (target - base.weekday()) % 7 or 7
        return (base + timedelta(days=ahead)).isoformat()
    if re.match(r"(end of (the |this )?week|eow)\b", phrase):
        return (base + timedelta(days=(4 - base.weekday()) % 7)).isoformat()
    if re.match(r"next week\b", phrase):
        return (base - timedelta(days=base.weekday()) + timedelta(days=7)).isoformat()
    if re.match(r"(end of (the |this )?month|eom)\b", phrase):
        nxt = (base.replace(day=28) + timedelta(days=4)).replace(day=1)
        return (nxt - timedelta(days=1)).isoformat()
    match = re.match(r"in (\d+|" + "|".join(_NUMBER_WORDS) + r") (day|week|month)s?\b", phrase)
    if match:
        count = int(match.group(1)) if match.group(1).isdigit() else _NUMBER_WORDS[match.group(1)]
        if match.group(2) == "day":
            return (base + timedelta(days=count)).isoformat()
        if match.group(2) == "week":
            return (base + timedelta(weeks=count)).isoformat()
        month = base.month - 1 + count
        year, month = base.year + month // 12, month % 12 + 1
        last = ((date(year + month // 12, month % 12 + 1, 1)) - timedelta(days=1)).day
        return date(year, month, min(base.day, last)).isoformat()
    return None


# -- parsing -------------------------------------------------------------------

def _json_payload(raw: str):
    text = (raw or "").strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    for opener, closer in (("[", "]"), ("{", "}")):
        start, end = text.find(opener), text.rfind(closer)
        if 0 <= start < end:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    raise ActionItemError("The AI answer could not be read. Try again.")


def parse_items(raw: str, session_start, session_date=None) -> List[Dict[str, Any]]:
    """Turn the model's JSON into ``{text, owner, due_date, source_timestamp}`` dicts.

    ``session_start`` is the session's start (epoch seconds); the model's
    ``at`` offset becomes an absolute transcript timestamp."""
    data = _json_payload(raw)
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [])
    if not isinstance(data, list):
        raise ActionItemError("The AI answer could not be read. Try again.")
    base = _to_date(session_date if session_date is not None else session_start)
    items, seen = [], set()
    for entry in data:
        if not isinstance(entry, dict):
            continue
        task = " ".join(str(entry.get("task") or entry.get("text") or "").split())
        key = task.lower()
        if not task or key in seen:
            continue
        seen.add(key)
        due = None
        for candidate in (entry.get("due"), entry.get("due_text")):
            due = resolve_due_date(str(candidate or ""), base)
            if due:
                break
        at = entry.get("at")
        try:
            stamp = int(float(session_start) + max(0.0, float(at))) if at not in (None, "") else None
        except (TypeError, ValueError):
            stamp = None
        owner = " ".join(str(entry.get("owner") or "").split())
        items.append({"text": task,
                      "owner": None if owner.lower() in ("", "none", "unknown", "n/a") else owner,
                      "due_date": due, "source_timestamp": stamp})
    return items


# -- extraction ----------------------------------------------------------------

def _transcript_lines(db, session_id: int, start_time: float) -> List[str]:
    lines = []
    for row in db.get_transcripts(session_id):
        text = (row.get("text") or "").strip()
        if not text:
            continue
        speaker = row.get("speaker_name") or (
            f"Speaker {row['speaker']}" if row.get("speaker") is not None else "")
        offset = max(0, int(row["timestamp"] - start_time))
        lines.append(f"[{offset}] {speaker + ': ' if speaker else ''}{text}")
    return lines


def _chunks(lines: List[str]) -> List[str]:
    chunks, current, size = [], [], 0
    for line in lines:
        if current and size + len(line) > CHUNK_CHARS:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


def default_call(messages):
    """Send ``messages`` through the configured AI service."""
    from .generator import SummaryError, SummaryGenerator

    try:
        return SummaryGenerator()._call_api(messages)[0]
    except SummaryError as error:
        raise ActionItemError(f"Could not reach the AI service. Check Settings → AI. ({error})")


def extract_action_items(db, session_id: int, call: Optional[Callable] = None,
                         store: bool = True) -> List[Dict[str, Any]]:
    """Extract and (by default) store the action items of a session. Blocking."""
    session = db.get_session(session_id)
    if not session:
        raise ActionItemError("This session is no longer available.")
    lines = _transcript_lines(db, session_id, session["start_time"])
    if not lines:
        raise ActionItemError("There is no transcript to read yet. Transcribe the session first.")
    call = call or default_call
    session_day = datetime.fromtimestamp(session["start_time"]).date()
    items, seen = [], set()
    for chunk in _chunks(lines):
        prompt = PROMPT.format(session_date=session_day.isoformat(),
                               weekday=session_day.strftime("%A"), transcript=chunk)
        raw = call([{"role": "user", "content": prompt}])
        for item in parse_items(raw, session["start_time"], session_day):
            if item["text"].lower() not in seen:
                seen.add(item["text"].lower())
                items.append(item)
    if store:
        db.replace_extracted_action_items(session_id, items)
    return items


# -- preferences / display helpers --------------------------------------------

def load_preference(key: str, default=None):
    """One preference from preferences.json (for code without a window)."""
    try:
        from .. import paths
        with open(paths.preferences_path(), "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data.get(key, default) if isinstance(data, dict) else default
    except (OSError, ValueError, ImportError):
        return default


def auto_extract_enabled() -> bool:
    return bool(load_preference("action_items_auto", True))


def extract_after_summary(db, session_id: int) -> None:
    """Hook run after a summary is stored: never raises, never blocks the summary."""
    if not auto_extract_enabled():
        return
    try:
        extract_action_items(db, session_id)
    except Exception as error:  # noqa: BLE001 - a summary must succeed without items
        logger.warning("Action items were not extracted for session %s: %s", session_id, error)


def format_timestamp(source_timestamp, session_start) -> str:
    if source_timestamp is None or session_start is None:
        return ""
    seconds = max(0, int(source_timestamp - session_start))
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def items_markdown(items: List[Dict[str, Any]], session_start=None) -> str:
    """A task list: ``- [ ] Task (owner, due 2026-01-02)``."""
    lines = []
    for item in items:
        details = []
        if item.get("owner"):
            details.append(item["owner"])
        if item.get("due_date"):
            details.append(f"due {item['due_date']}")
        when = format_timestamp(item.get("source_timestamp"), session_start)
        if when:
            details.append(f"at {when}")
        lines.append(f"- [{'x' if item.get('done') else ' '}] {item['text']}"
                     + (f" ({', '.join(details)})" if details else ""))
    return "\n".join(lines)
