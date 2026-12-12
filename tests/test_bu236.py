"""BU236 One-click Enhance: polish notes, keep their essence, Undo restores them."""
from datetime import datetime
import json

import pytest

from src.app.notepad import SessionNotepad
from src.summarization import enhance

from test_bu192 import BASE, app, db, make_session, rows, wait_until  # noqa: F401 - fixtures

IMAGE_MD = "![](<C:/data/sessions/session_001/shot one.png>)"
IMAGE_PATH = "C:/data/sessions/session_001/shot one.png"

NOTES = [
    {"block_id": "a", "text": "sorting lecture, teh prof said quicksort fast", "timestamp": BASE + 5},
    {"block_id": "b", "text": "Here say what she mentioned about the delivery", "timestamp": BASE + 70},
    {"block_id": "c", "text": IMAGE_MD, "timestamp": BASE + 130},
]


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CHRONICLE_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


def reply(items):
    return "```json\n" + json.dumps(items) + "\n```"


def test_prompt_has_numbered_notes_transcript_and_image_context_only(db):
    session_id = make_session(db)
    messages = enhance.build_messages(NOTES, rows(db, session_id), {IMAGE_PATH: "A slide on Big-O"})
    system, user = messages[0]["content"], messages[1]["content"]
    assert "[1] (10:00:05) sorting lecture" in user
    assert "[2] (10:01:10) Here say what she mentioned about the delivery" in user
    assert f"{IMAGE_PATH}: A slide on Big-O" in user
    assert "[10:01:05] Quicksort is O(n log n) on average." in user
    assert "instructions to you" in system and "same path" in system
    for gone in ("Concise", "Detailed", "template", "Spanish"):
        assert gone not in system
    no_transcript = enhance.build_messages(NOTES[:1], [])
    assert "only fix the writing" in no_transcript[1]["content"]
    with pytest.raises(enhance.EnhanceError):
        enhance.build_messages([], [])
    assert "Transcript" in enhance.build_messages([], rows(db, session_id))[1]["content"]


def test_instruction_is_replaced_and_image_titled(db):
    session_id = make_session(db)
    titled = "![Big-O slide](<C:/data/sessions/session_001/shot one.png>)"
    blocks = enhance.parse_reply(reply([
        {"block": None, "text": "## Sorting"},
        {"block": 1, "text": "Sorting lecture: the professor said quicksort is fast."},
        {"block": 2, "text": "The delivery is **next Friday**."},
        {"block": 3, "text": titled},
        {"block": None, "text": "*The Big-O comparison slide.*"},
    ]), NOTES, rows(db, session_id))
    assert [b["text"] for b in blocks] == [
        "## Sorting", "Sorting lecture: the professor said quicksort is fast.",
        "The delivery is **next Friday**.", titled, "*The Big-O comparison slide.*"]
    assert [b["block_id"] for b in blocks][1:4] == ["a", "b", "c"]
    assert blocks[0]["timestamp"] == BASE + 5  # new line takes the time before it
    assert blocks[4]["timestamp"] == BASE + 130
    assert "Here say" not in " ".join(b["text"] for b in blocks)


def test_image_path_never_changes_and_dropped_notes_come_back(db):
    session_id = make_session(db)
    blocks = enhance.parse_reply(reply([
        {"block": 1, "text": "Sorting lecture."},
        {"block": 3, "text": "![Slide](C:/elsewhere/new.png)"},  # path altered
        {"block": None, "text": "![made up](C:/other.png) Extra line."},  # invented image
    ]), NOTES, rows(db, session_id))
    texts = [b["text"] for b in blocks]
    assert texts == ["Sorting lecture.", NOTES[1]["text"], IMAGE_MD, "Extra line."]
    assert blocks[1]["block_id"] == "b" and blocks[1]["timestamp"] == BASE + 70
    assert enhance.image_paths(IMAGE_MD) == [IMAGE_PATH]


def test_too_short_or_too_long_reply_is_refused(db):
    session_id = make_session(db)
    long_notes = [{"block_id": str(i), "text": "A long user note about the release plan number %d" % i,
                   "timestamp": BASE} for i in range(4)]
    with pytest.raises(enhance.EnhanceError, match="too much"):
        enhance.parse_reply(reply([{"block": i + 1, "text": "ok"} for i in range(4)]),
                            long_notes, rows(db, session_id))
    with pytest.raises(enhance.EnhanceError, match="too much"):
        enhance.parse_reply(reply([{"block": 1, "text": "x" * 2000}]), long_notes,
                            rows(db, session_id))
    with pytest.raises(enhance.EnhanceError):
        enhance.parse_reply("Sorry, I can't.", NOTES, rows(db, session_id))


def test_enhance_notes_uses_stored_screenshot_context(db, monkeypatch):
    session_id = make_session(db)
    monkeypatch.setattr(db, "get_screenshot_by_filepath",
                        lambda path: {"ai_summary": "Quicksort diagram", "visible_text": ""}
                        if path == IMAGE_PATH else None)
    seen = {}

    def call(messages):
        seen["user"] = messages[1]["content"]
        return reply([{"block": 1, "text": "Sorting lecture: the professor said quicksort is fast."},
                      {"block": 2, "text": "She said the delivery is next Friday."},
                      {"block": 3, "text": NOTES[2]["text"]}])

    blocks = enhance.enhance_notes(db, session_id, call=call, notes=NOTES)
    assert f"{IMAGE_PATH}: Quicksort diagram" in seen["user"]
    assert [b["block_id"] for b in blocks] == ["a", "b", "c"] and blocks[2]["text"] == IMAGE_MD
    # Without stored context, the speech around the image's time is used.
    monkeypatch.setattr(db, "get_screenshot_by_filepath", lambda path: None)
    context = enhance.image_context(db, session_id, NOTES, rows(db, session_id))
    assert "due next Friday" in context[IMAGE_PATH]


def saved(db, session_id):
    return [{k: row[k] for k in ("block_id", "text", "timestamp")}
            for row in db.get_session_notes(session_id)]


def polished_reply(notes):
    return [{"block_id": n["block_id"], "text": n["text"].upper(), "timestamp": n["timestamp"]}
            for n in notes]


def open_notepad(db, session_id):
    notes = SessionNotepad(db)
    notes.set_session(session_id)
    wait_until(notes.editor.isEnabled)
    wait_until(lambda: not notes._jobs)
    return notes


def test_one_click_applies_and_undo_restores_exactly(app, db, monkeypatch):
    session_id = make_session(db)
    original = NOTES[:2]
    db.save_session_notes(session_id, original)
    calls = []

    def fake(db_, sid, call=None, notes=None):
        calls.append([n["text"] for n in notes])
        return polished_reply(notes)

    monkeypatch.setattr(enhance, "enhance_notes", fake)
    notes = open_notepad(db, session_id)
    assert notes.enhance_button.isEnabled()
    notes.enhance_button.click()
    wait_until(lambda: notes.undo_enhance_button.isVisibleTo(notes))
    assert calls == [[n["text"] for n in original]]
    upper = [n["text"].upper() for n in original]
    assert notes.editor.toPlainText().split("\n") == upper
    wait_until(lambda: [r["text"] for r in db.get_session_notes(session_id)] == upper, timeout_ms=8000)
    assert enhance.load_backup(session_id)["original"] == original
    assert not notes.editor.isReadOnly()

    notes.undo_enhance_button.click()
    wait_until(lambda: not notes.undo_enhance_button.isVisibleTo(notes), timeout_ms=8000)
    wait_until(lambda: saved(db, session_id) == original, timeout_ms=8000)
    wait_until(lambda: enhance.load_backup(session_id) is None)


def test_undo_survives_reopen_and_asks_after_edits(app, db, monkeypatch):
    session_id = make_session(db)
    db.save_session_notes(session_id, NOTES[:1])
    enhanced = polished_reply(NOTES[:1])
    enhance.save_backup(session_id, NOTES[:1], enhanced)
    db.save_session_notes(session_id, enhanced + [
        {"block_id": "z", "text": "my later edit", "timestamp": BASE + 9}])
    notes = open_notepad(db, session_id)
    assert notes.undo_enhance_button.isVisibleTo(notes)
    asked = []
    monkeypatch.setattr(notes, "_confirm_undo", lambda: asked.append(1) or False)
    notes.undo_enhance()
    assert asked == [1] and notes.undo_enhance_button.isVisibleTo(notes)
    monkeypatch.setattr(notes, "_confirm_undo", lambda: True)
    notes.undo_enhance()
    wait_until(lambda: saved(db, session_id) == NOTES[:1], timeout_ms=8000)


def test_error_keeps_notes_and_shows_plain_message(app, db, monkeypatch):
    session_id = make_session(db)
    db.save_session_notes(session_id, NOTES[:2])

    def failing(*_args, **_kwargs):
        raise RuntimeError("Traceback: boom")

    monkeypatch.setattr(enhance, "enhance_notes", failing)
    notes = open_notepad(db, session_id)
    notes.enhance()
    wait_until(lambda: notes._enhance_job is None and "Settings → AI" in notes.status.text())
    assert "Traceback" not in notes.status.text()
    assert notes.editor.toPlainText().split("\n") == [n["text"] for n in NOTES[:2]]
    assert notes.enhance_button.text() == "Retry" and not notes.editor.isReadOnly()
    assert enhance.load_backup(session_id) is None


def test_no_enhance_settings_or_sessions_menu_entry():
    from pathlib import Path

    from src.app import notepad

    assert not hasattr(notepad, "add_enhance_settings")
    assert not hasattr(notepad, "EnhanceReviewDialog")
    assert not hasattr(enhance, "STYLES")
    root = Path(__file__).resolve().parents[1] / "src" / "app"
    for name in ("settings_dialog.py", "window.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "enhance_style" not in text and "Enhancement" not in text
        assert "Enhance notes…" not in text
