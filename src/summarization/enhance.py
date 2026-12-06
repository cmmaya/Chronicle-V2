"""Enhance My Notes (BU192): expand the user's notes with facts from the transcript.

The user's notes are the outline and the transcript is the evidence. The model
never re-types a user note: it refers to each one by number, and this module
puts the original text back. A note the model leaves out is kept anyway, so
user sentences are never altered or lost. AI additions carry the transcript
time they came from.
"""
from datetime import datetime
import json
import re
from uuid import uuid4

STYLES = (("Concise", "concise"), ("Detailed", "detailed"))
LANGUAGES = ("", "English", "Spanish", "French", "German", "Portuguese", "Italian")
MAX_TRANSCRIPT_CHARS = 200_000

_SYSTEM_PROMPT = (
    "You help a person complete the notes they took during a recording. Their notes are the "
    "outline: keep their structure, order and priorities. The transcript is the evidence: add "
    "only facts that are stated in it. Never invent names, dates, decisions or tasks. Never "
    "rewrite, merge, correct or repeat the user's notes; refer to each note only by its number. "
    "Add AI paragraphs where they fill a gap: after the user note they expand, or after the last "
    "note for important topics the notes missed. Every AI paragraph cites the [HH:MM:SS] time of "
    "the transcript line it comes from.\n\n"
    "Reply with only a JSON array, no other text. Each item is either\n"
    '{"type": "user", "note": <note number>}\n'
    'or {"type": "ai", "text": "<Markdown paragraph>", "time": "HH:MM:SS"}.\n'
    "List every user note once, in the original order."
)

_NO_NOTES_PROMPT = (
    "You write notes for a person from a recording transcript. Use only facts stated in the "
    "transcript. Never invent names, dates, decisions or tasks. Every paragraph cites the "
    "[HH:MM:SS] time of the transcript line it comes from.\n\n"
    "Reply with only a JSON array, no other text. Each item is "
    '{"type": "ai", "text": "<Markdown paragraph>", "time": "HH:MM:SS"}.'
)

_STYLE_RULES = {
    "concise": "Keep additions short: at most two sentences each, only what the notes are missing.",
    "detailed": "Add full detail: explanations, examples, numbers and who said what when stated.",
}


class EnhanceError(Exception):
    """A plain-language reason the notes could not be enhanced."""


def _clock(timestamp):
    return datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")


def transcript_lines(rows):
    """Transcript rows as '[HH:MM:SS] speaker: text' lines, plus label -> timestamp."""
    lines, times = [], {}
    for row in rows:
        text = (row.get("text") or "").strip()
        if not text or row.get("timestamp") is None:
            continue
        label = _clock(row["timestamp"])
        times.setdefault(label, int(row["timestamp"]))
        speaker = row.get("speaker_name")
        lines.append(f"[{label}] {speaker + ': ' if speaker else ''}{text}")
    return lines, times


def build_messages(notes, transcript_rows, style="concise", outline="", language=""):
    """Chat messages for one enhancement. ``notes`` are note blocks with 'text'."""
    lines, _times = transcript_lines(transcript_rows)
    if not lines:
        raise EnhanceError("No transcript text found. Transcribe the session first.")
    transcript = "\n".join(lines)
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        transcript = transcript[:MAX_TRANSCRIPT_CHARS]
    rules = [_STYLE_RULES.get(style, _STYLE_RULES["concise"])]
    if outline:
        rules.append(outline)
    rules.append(f"Write the AI paragraphs in {language}." if language
                 else "Write the AI paragraphs in the language of the notes, or of the transcript "
                      "when there are no notes.")
    if notes:
        numbered = "\n".join(f"{i}. {note['text']}" for i, note in enumerate(notes, 1))
        user = f"User notes:\n{numbered}\n\nTranscript:\n{transcript}"
        system = _SYSTEM_PROMPT
    else:
        user = f"The person took no notes.\n\nTranscript:\n{transcript}"
        system = _NO_NOTES_PROMPT
    return [{"role": "system", "content": system + "\n\n" + "\n".join(rules)},
            {"role": "user", "content": user}]


def _parse_json(reply):
    text = (reply or "").strip()
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < start:
        raise EnhanceError("The AI reply could not be read. Try Enhance notes again.")
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        raise EnhanceError("The AI reply could not be read. Try Enhance notes again.")
    return [item for item in items if isinstance(item, dict)]


def _resolve_time(label, times):
    if not times:
        return None
    if label in times:
        return times[label]
    match = re.fullmatch(r"\s*\[?(\d{1,2}):(\d{2})(?::(\d{2}))?\]?\s*", str(label or ""))
    if not match:
        return None
    seconds = int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3] or 0)

    def distance(key):
        h, m, s = (int(part) for part in key.split(":"))
        return abs(h * 3600 + m * 60 + s - seconds)

    return times[min(times, key=distance)]


def parse_reply(reply, notes, transcript_rows):
    """Enhanced blocks in order. User blocks are the original note dicts' text,
    verbatim; AI blocks carry 'timestamp' (from the cited transcript time) and
    'after' (the block_id of the user note they follow, or None for the top)."""
    _lines, times = transcript_lines(transcript_rows)
    blocks, placed = [], 0
    after = None

    def place_user_until(index):
        nonlocal placed, after
        while placed <= index:
            note = notes[placed]
            blocks.append({"kind": "user", "text": note["text"], "block_id": note["block_id"],
                           "timestamp": note.get("timestamp")})
            after = note["block_id"]
            placed += 1

    for item in _parse_json(reply):
        if item.get("type") == "user":
            try:
                index = int(item.get("note")) - 1
            except (TypeError, ValueError):
                continue
            if placed <= index < len(notes):
                place_user_until(index)
        elif item.get("type") == "ai":
            text = str(item.get("text") or "").strip()
            timestamp = _resolve_time(item.get("time"), times)
            if not text or timestamp is None:
                continue
            for paragraph in (p.strip() for p in text.split("\n") if p.strip()):
                blocks.append({"kind": "ai", "text": paragraph, "timestamp": timestamp,
                               "time": _clock(timestamp), "after": after})
    if notes:
        place_user_until(len(notes) - 1)
    if not any(block["kind"] == "ai" for block in blocks):
        raise EnhanceError("The AI found nothing to add from the transcript.")
    return blocks


def merge_accepted(current, accepted):
    """Insert accepted AI blocks into ``current`` note blocks after their anchor.

    Returns (new_blocks, added_block_ids). Existing blocks are kept unchanged.
    """
    result = [dict(block) for block in current]
    added = []
    last_insert = {}
    for block in accepted:
        new = {"block_id": uuid4().hex, "text": block["text"], "timestamp": block["timestamp"]}
        anchor = block.get("after")
        ids = [row["block_id"] for row in result]
        if anchor in last_insert:
            position = ids.index(last_insert[anchor]) + 1
        elif anchor is None:
            position = 0
        elif anchor in ids:
            position = ids.index(anchor) + 1
        else:
            position = len(result)
        result.insert(position, new)
        last_insert[anchor] = new["block_id"]
        added.append(new["block_id"])
    return result, added


def remove_added(current, added):
    """Undo: drop AI blocks that the user has not edited since accepting.

    ``added`` maps block_id -> the text as accepted."""
    return [block for block in current
            if not (block["block_id"] in added and block["text"] == added[block["block_id"]])]


def default_call(messages):
    """Send ``messages`` through the configured AI service (BU185/186 routing)."""
    from .generator import SummaryError, SummaryGenerator

    try:
        return SummaryGenerator()._call_api(messages)[0]
    except SummaryError as error:
        raise EnhanceError(f"Could not reach the AI service. Check Settings → AI. ({error})")


def enhance_notes(db, session_id, style="concise", template_id=None, language="", call=None,
                  notes=None):
    """Run one enhancement for a session. Blocking; run it off the UI thread.

    ``notes`` defaults to the saved notes; the notepad passes its live editor
    blocks so unsaved typing is included."""
    from .templates import template_outline

    if notes is None:
        notes = db.get_session_notes(session_id)
    notes = [note for note in notes if note["text"].strip()]
    rows = db.get_transcripts(session_id)
    record = (db.get_template(template_id) if template_id else None) \
        or db.resolve_summary_template(session_id)
    messages = build_messages(notes, rows, style, template_outline(record), language)
    return parse_reply((call or default_call)(messages), notes, rows)
