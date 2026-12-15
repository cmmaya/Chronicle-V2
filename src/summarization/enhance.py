"""One-click Enhance (BU236): polish the user's notes without changing them.

The AI fixes grammar, fills clear gaps from the transcript, carries out
instructions the user wrote in the notes ("here say what she said about the
delivery"), titles images and tidies the Markdown. Guards in code keep the
user's meaning: a note the model drops is put back verbatim, image paths never
change, and a reply that shrinks or grows the notes too much is refused.
The notes from before the click are saved so Undo can restore them exactly.
"""
from datetime import datetime
import json
import re
from uuid import uuid4

MAX_TRANSCRIPT_CHARS = 200_000
MAX_IMAGE_CONTEXT_CHARS = 300
BACKUP_NAME = "notes_before_enhance.json"

_IMAGE = re.compile(r"!\[([^\]]*)\]\((<[^>]+>|[^)\s]+)\)")

_SYSTEM_PROMPT = (
    "You polish the notes a person took during a recording. They must still read as their notes.\n"
    "- Fix grammar, spelling and punctuation; turn fragments into short, clear sentences.\n"
    "- Keep their meaning, order, priorities, language and tone (casual stays casual, terse stays "
    "terse) and about the same length. Do not add a summary or new topics.\n"
    "- Fill a gap only where a note is clearly incomplete and the transcript states the missing "
    "fact (a name, number, date, the end of a cut-off sentence). Never invent anything.\n"
    "- Some notes are instructions to you, e.g. \"Here say what she mentioned about the delivery\", "
    "\"add the deadline he gave\", \"TODO: list the options\". Replace each instruction with the "
    "answer from the transcript, as concise as the rest of the notes. If the transcript has nothing "
    "on it, keep the instruction and add \" (not found in the transcript)\".\n"
    "- Image lines look like ![alt](path). Keep each one where it is with exactly the same path; "
    "set alt to a short title and add one caption line in italics right after it, using the image "
    "context given.\n"
    "- Make it clean with light Markdown only: ## headings where the topic clearly changes, "
    "bullets for lists, **bold** for key terms, decisions and due dates. No tables, no emojis.\n\n"
    "Reply with only a JSON array, no other text. Each item is one line of the polished notes, in "
    'order: {"block": <number of the note it comes from, or null for a new line>, "text": '
    '"<Markdown line>"}. A new line may add "time": "HH:MM:SS" of the transcript it comes from.'
)

_NO_NOTES_PROMPT = (
    "You write short notes for a person from a recording transcript, in the transcript's "
    "language. Use only facts stated in the transcript; never invent names, dates, decisions or "
    "tasks. Light Markdown only: ## headings per topic, bullets, **bold** for key terms, decisions "
    "and due dates.\n\n"
    'Reply with only a JSON array, no other text. Each item is {"block": null, "text": '
    '"<Markdown line>", "time": "HH:MM:SS"} with the time of the transcript line it comes from.'
)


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


def image_paths(text):
    """The image targets in a Markdown line, without <> wrapping."""
    return [match.group(2).strip("<>") for match in _IMAGE.finditer(text or "")]


def build_messages(notes, transcript_rows, image_context=None):
    """Chat messages for one polish. ``notes`` are non-empty note blocks with 'text';
    ``image_context`` maps an image path to what is known about that image."""
    lines, _times = transcript_lines(transcript_rows)
    transcript = "\n".join(lines)[:MAX_TRANSCRIPT_CHARS]
    if not notes:
        if not lines:
            raise EnhanceError("Nothing to enhance yet. Take some notes or wait for the transcript.")
        return [{"role": "system", "content": _NO_NOTES_PROMPT},
                {"role": "user", "content": f"Transcript:\n{transcript}"}]
    numbered = []
    for index, note in enumerate(notes, 1):
        stamp = f" ({_clock(note['timestamp'])})" if note.get("timestamp") else ""
        numbered.append(f"[{index}]{stamp} {note['text']}")
    parts = ["Notes:\n" + "\n".join(numbered)]
    images = [(path, (image_context or {}).get(path, "")) for note in notes
              for path in image_paths(note["text"])]
    if images:
        parts.append("Image context:\n" + "\n".join(
            f"{path}: {context[:MAX_IMAGE_CONTEXT_CHARS] or 'no context'}"
            for path, context in images))
    parts.append(f"Transcript:\n{transcript}" if lines else
                 "There is no transcript yet: only fix the writing and title the images.")
    return [{"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(parts)}]


def _parse_json(reply):
    text = (reply or "").strip()
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < start:
        raise EnhanceError("The AI reply could not be read. Try Enhance again.")
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        raise EnhanceError("The AI reply could not be read. Try Enhance again.")
    return [item for item in items if isinstance(item, dict)]


def _resolve_time(label, times):
    if not times or not label:
        return None
    if label in times:
        return times[label]
    match = re.fullmatch(r"\s*\[?(\d{1,2}):(\d{2})(?::(\d{2}))?\]?\s*", str(label))
    if not match:
        return None
    seconds = int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3] or 0)

    def distance(key):
        h, m, s = (int(part) for part in key.split(":"))
        return abs(h * 3600 + m * 60 + s - seconds)

    return times[min(times, key=distance)]


def _visible_length(blocks):
    return sum(len(_IMAGE.sub("", block["text"]).strip()) for block in blocks)


def parse_reply(reply, notes, transcript_rows):
    """Polished note blocks ({block_id, text, timestamp}) in order.

    A line taken from note N keeps that note's block_id (its first line) and
    timestamp; new lines get a fresh id and the time they cite or the time of
    the line before. Dropped notes and images come back verbatim; images the
    model invents are removed."""
    _lines, times = transcript_lines(transcript_rows)
    known_images = {path for note in notes for path in image_paths(note["text"])}
    result, used, sources = [], set(), []
    last_time = notes[0]["timestamp"] if notes else None
    for item in _parse_json(reply):
        text = str(item.get("text") or "").rstrip()
        try:
            index = int(item["block"]) - 1 if item.get("block") is not None else None
        except (TypeError, ValueError):
            index = None
        source = notes[index] if index is not None and 0 <= index < len(notes) else None
        if source is not None and image_paths(source["text"]) and \
                not set(image_paths(source["text"])) <= set(image_paths(text)):
            text = source["text"]  # never move or rename an image
        kept = _IMAGE.sub(lambda m: m.group(0) if m.group(2).strip("<>") in known_images else "",
                          text)
        text = kept.strip() if kept != text else text  # drop images the model invented
        if not text.strip():
            continue
        if source is not None:
            timestamp = source["timestamp"]
            block_id = source["block_id"] if source["block_id"] not in used else uuid4().hex
            used.add(source["block_id"])
        else:
            timestamp = _resolve_time(item.get("time"), times) or last_time
            block_id = uuid4().hex
        if timestamp is None:
            timestamp = int(datetime.now().timestamp())
        last_time = timestamp
        result.append({"block_id": block_id, "text": text, "timestamp": timestamp})
        sources.append(source["block_id"] if source is not None else None)

    # Put back every note the model left out (and any image it lost), after
    # the last output line of the note before it.
    present_images = {path for block in result for path in image_paths(block["text"])}
    for position, note in enumerate(notes):
        missing_image = any(path not in present_images for path in image_paths(note["text"]))
        if note["block_id"] in used and not missing_image:
            continue
        earlier = {n["block_id"] for n in notes[:position]}
        insert_at = 0
        for i, source in enumerate(sources):
            if source in earlier:
                insert_at = i + 1
        block_id = note["block_id"] if note["block_id"] not in used else uuid4().hex
        result.insert(insert_at, {"block_id": block_id, "text": note["text"],
                                  "timestamp": note["timestamp"]})
        sources.insert(insert_at, note["block_id"])
        used.add(note["block_id"])
        present_images.update(image_paths(note["text"]))

    if not result:
        raise EnhanceError("The AI found nothing to write. Try Enhance again.")
    before, after = _visible_length(notes), _visible_length(result)
    if notes and before >= 80 and (after < before * 0.4 or after > before * 2.5 + 400):
        raise EnhanceError("The AI changed your notes too much; nothing was changed. Try again.")
    return result


def default_call(messages):
    """Send ``messages`` through the configured AI service (BU185/186 routing)."""
    from .generator import SummaryError, SummaryGenerator

    try:
        return SummaryGenerator()._call_api(messages)[0]
    except SummaryError as error:
        raise EnhanceError(f"Could not reach the AI service. Check Settings → AI. ({error})")


def image_context(db, session_id, notes, transcript_rows):
    """Path -> what is known about each note image: its stored AI context, or
    else what was being said around the time of its note."""
    context = {}
    for note in notes:
        for path in image_paths(note["text"]):
            text = ""
            try:
                shot = db.get_screenshot_by_filepath(path)
            except Exception:
                shot = None
            if shot:
                text = " ".join(part for part in (shot.get("ai_summary"), shot.get("visible_text"))
                                if part)
            if not text and note.get("timestamp"):
                text = "Said around then: " + " ".join(
                    row["text"] for row in transcript_rows
                    if row.get("timestamp") is not None and row.get("text")
                    and abs(row["timestamp"] - note["timestamp"]) <= 60)
            context[path] = text.strip()
    return context


def enhance_notes(db, session_id, call=None, notes=None):
    """Polish the notes of a session. Blocking; run it off the UI thread.

    ``notes`` defaults to the saved notes; the notepad passes its live editor
    blocks so unsaved typing is included."""
    if notes is None:
        notes = db.get_session_notes(session_id)
    notes = [note for note in notes if note["text"].strip()]
    rows = db.get_transcripts(session_id)
    messages = build_messages(notes, rows, image_context(db, session_id, notes, rows))
    return parse_reply((call or default_call)(messages), notes, rows)


# -- Undo: the notes from before the click ---------------------------------------

def backup_path(session_id):
    from .. import paths

    return paths.sessions_dir() / f"session_{session_id:03d}" / BACKUP_NAME


def save_backup(session_id, original, enhanced):
    """Keep the notes from before Enhance (and what Enhance wrote) for Undo."""
    path = backup_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"original": original, "enhanced": enhanced}), encoding="utf-8")
    tmp.replace(path)


def load_backup(session_id):
    """{"original": [...], "enhanced": [...]} or None."""
    try:
        data = json.loads(backup_path(session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("original"), list) else None


def clear_backup(session_id):
    """Remove the backup after Undo has restored it into the notes."""
    try:
        backup_path(session_id).unlink()
    except FileNotFoundError:
        pass
