"""BU199 Study mode: cited study material, folder context budget, review state, Anki CSV."""

import csv
from datetime import datetime
import io
import json
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.app.study_dialog import StudyDialog, add_study_settings
from src.study import generator
from src.storage.database import Database

BASE = int(datetime(2026, 3, 2, 10, 0, 0).timestamp())


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def wait_until(condition, timeout_ms=3000):
    deadline = time.monotonic() + timeout_ms / 1000
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(20)
    assert condition()


def make_lecture(db, name="Lecture 1", start=BASE, lines=None, shots=((60, "Quicksort slide"),)):
    session_id = db.create_session(name, datetime.fromtimestamp(start),
                                   transcription_status="transcribed")
    for offset, text in lines or ((0, "Today we cover sorting."),
                                  (65, "Quicksort is O(n log n) on average."),
                                  (130, "Mergesort is stable.")):
        db.add_transcript(session_id, datetime.fromtimestamp(start + offset), text, "mic")
    with db.connection as conn:
        for offset, description in shots:
            conn.execute("INSERT INTO screenshots (session_id, timestamp, filepath, description) "
                         "VALUES (?, ?, ?, ?)",
                         (session_id, start + offset, f"/tmp/s{session_id}-{offset}.png", description))
    return session_id


def clock(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def reply(items):
    return "```json\n" + json.dumps(items) + "\n```"


def test_context_labels_lines_and_screenshots(db):
    sid = make_lecture(db)
    sources = generator.collect_sources(db, [sid])
    context = generator.build_context(sources)
    shot_id = db.get_screenshots(sid)[0]["id"]
    assert f"[L1 {clock(BASE + 65)}] Quicksort is O(n log n) on average." in context
    assert f"[L1 {clock(BASE + 60)} IMG {shot_id}] Quicksort slide" in context


def test_citations_point_to_existing_timestamps_and_screenshots(db):
    sid = make_lecture(db)
    sources = generator.collect_sources(db, [sid])
    shot_id = db.get_screenshots(sid)[0]["id"]
    items = generator.parse_reply("flashcards", reply([
        # time a few seconds off: snapped to the real transcript line
        {"front": "Quicksort average cost?", "back": "O(n log n)", "source": f"L1 {clock(BASE + 63)}"},
        # cited screenshot that does not exist: replaced by the slide on screen
        {"front": "Stable sort?", "back": "Mergesort", "source": f"L1 {clock(BASE + 130)}",
         "screenshot": 9999},
        # before any slide: no screenshot
        {"front": "Topic?", "back": "Sorting", "source": f"[L1 {clock(BASE)}]"},
        # unknown lecture and missing source are dropped
        {"front": "x", "back": "y", "source": f"L7 {clock(BASE)}"},
        {"front": "x", "back": "y"},
    ]), sources)
    assert len(items) == 3
    stamps = {int(row["timestamp"]) for row in db.get_transcripts(sid)}
    shot_ids = {shot["id"] for shot in db.get_screenshots(sid)}
    for item in items:
        assert item["session_id"] == sid and item["timestamp"] in stamps
        assert item["screenshot_id"] is None or item["screenshot_id"] in shot_ids
    assert items[0]["timestamp"] == BASE + 65 and items[0]["screenshot_id"] == shot_id
    assert items[1]["screenshot_id"] == shot_id
    assert items[2]["screenshot_id"] is None


def test_folder_of_ten_lectures_fits_budget_and_covers_every_lecture(db):
    folder = db.create_folder("Algorithms", kind="course")
    ids = []
    for n in range(10):
        start = BASE + n * 86400
        lines = [(i * 10, f"Lecture {n} point {i} " + "detail " * 30) for i in range(400)]
        sid = make_lecture(db, f"Lecture {n + 1}", start, lines, shots=())
        db.set_session_folder(sid, folder)
        ids.append(sid)
    sessions, chosen = generator.folder_sessions(db, folder, "all")
    assert [s["id"] for s in sessions] == ids and chosen == ids
    assert generator.folder_sessions(db, folder, "latest5")[1] == ids[-5:]
    sources = generator.collect_sources(db, chosen)
    context = generator.build_context(sources, budget=60_000)
    assert len(context) < 70_000
    sections = context.split("## L")[1:]
    assert len(sections) == 10
    for n, section in enumerate(sections, 1):
        assert section.startswith(f"{n}: Lecture {n}")
        points = [int(part.split()[0]) for part in section.split(f"Lecture {n - 1} point ")[1:]]
        # passages come from across the lecture, not only its start
        assert min(points) < 50 and max(points) > 300
    # every cited item resolves to the right lecture
    items = generator.parse_reply("glossary", reply([
        {"term": "T", "definition": "D", "source": f"L10 {clock(BASE + 9 * 86400 + 100)}"}]), sources)
    assert items[0]["session_id"] == ids[9]


def test_generate_runs_each_output_and_keeps_partial_results(db):
    sid = make_lecture(db)
    calls = []

    def fake_call(messages):
        calls.append(messages)
        system = messages[0]["content"]
        if "study guide" in system:
            return reply([{"heading": "Sorting", "text": "Overview", "source": f"L1 {clock(BASE)}"}])
        if "practice exam" in system:
            assert "Difficulty: hard" in system and "Write 5 practice" in system
            assert "Write in Spanish." in system
            return reply([{"question": "Why?", "answer": "Because", "source": f"L1 {clock(BASE + 65)}"}])
        return "not json"

    result = generator.generate(db, [sid], ["guide", "questions", "glossary"], "hard", 5, "Spanish",
                                call=fake_call)
    assert len(calls) == 3
    assert result["items"]["guide"][0]["heading"] == "Sorting"
    assert result["items"]["questions"][0]["answer"] == "Because"
    assert "glossary" in result["errors"]


def test_generate_without_transcript_is_a_plain_error(db):
    sid = db.create_session("Empty", datetime.fromtimestamp(BASE))
    with pytest.raises(generator.StudyError, match="Transcribe"):
        generator.generate(db, [sid], ["guide"], call=lambda m: "[]")


def test_anki_csv_format():
    cards = [{"front": 'What is "quick"sort?', "back": "A sort,\nfast", "session_name": "Lecture 1",
              "time": "10:01:05"},
             {"front": "Stable?", "back": "Mergesort", "session_name": "L2", "time": "11:00:00"}]
    text = generator.anki_csv(cards)
    header = text.splitlines()[:3]
    assert header == ["#separator:comma", "#html:false", "#columns:Front,Back,Source"]
    body = text.split("#columns:Front,Back,Source\n", 1)[1]
    rows = list(csv.reader(io.StringIO(body)))
    assert rows == [['What is "quick"sort?', "A sort,\nfast", "Lecture 1 10:01:05"],
                    ["Stable?", "Mergesort", "L2 11:00:00"]]


def test_store_keeps_reviews_for_current_cards(tmp_path):
    store = generator.StudyStore(tmp_path / "study")
    key = store.key(session_id=3)
    card = {"id": "c1", "front": "f", "back": "b"}
    store.store_generated(key, {"items": {"flashcards": [card]}, "errors": {}}, [3], {})
    store.record_review(key, "c1", False)
    assert store.load(key)["reviews"]["c1"]["knew"] is False
    store.store_generated(key, {"items": {"guide": []}, "errors": {}}, [3], {})
    assert "c1" in store.load(key)["reviews"]  # flashcards untouched
    store.store_generated(key, {"items": {"flashcards": [{"id": "c2", "front": "f", "back": "b"}]},
                                "errors": {}}, [3], {})
    assert store.load(key)["reviews"] == {}
    assert store.key(folder_id=4) == "folder-4"


def test_preferences_defaults_and_clamping():
    assert generator.preferences({}) == {"difficulty": "medium", "count": 10, "language": "",
                                         "folder_sessions": "all"}
    prefs = generator.preferences({"study_count": 99, "study_difficulty": "bogus",
                                   "study_folder_sessions": "latest5", "study_language": "French"})
    assert prefs == {"difficulty": "medium", "count": 30, "language": "French",
                     "folder_sessions": "latest5"}


def test_dialog_generates_off_thread_reviews_and_exports(app, db, tmp_path):
    sid = make_lecture(db)
    shot_id = db.get_screenshots(sid)[0]["id"]
    opened = []

    def fake_call(messages):
        system = messages[0]["content"]
        source = f"L1 {clock(BASE + 65)}"
        if "flashcards" in system:
            return reply([{"front": "Q1", "back": "A1", "source": source},
                          {"front": "Q2", "back": "A2", "source": source}])
        if "practice exam" in system:
            return reply([{"question": "Why?", "answer": "Because", "source": source}])
        if "study guide" in system:
            return reply([{"heading": "Sorting", "text": "Overview", "source": source}])
        return reply([{"term": "Quicksort", "definition": "A sort", "source": source}])

    store = generator.StudyStore(tmp_path / "study")
    dialog = StudyDialog(db, session_id=sid, store=store, call=fake_call,
                         on_open_screenshot=opened.append)
    assert dialog.generate()
    wait_until(lambda: not dialog.is_busy())
    assert dialog.status.text() == "Done."
    assert "Sorting" in dialog.guide_view.toPlainText()
    assert "Quicksort" in dialog.glossary_view.toPlainText()

    show, answer = dialog.answer_buttons[0]
    assert answer.isHidden()
    show.click()
    assert not answer.isHidden()

    cards = dialog.flashcards
    assert cards.card.text() == "Q1"
    cards.flip()
    assert cards.card.text() == "A1"
    cards.mark(False)
    assert cards.card.text() == "Q2"
    assert f"shot:{shot_id}" in cards.source.text()
    dialog._open_link(f"shot:{shot_id}")
    assert opened == [shot_id]
    saved = store.load(store.key(session_id=sid))
    assert list(saved["reviews"].values())[0]["knew"] is False

    path = dialog.export_anki(str(tmp_path / "cards.csv"))
    assert open(path, encoding="utf-8").read().startswith("#separator:comma")

    # Reopening shows the stored material and review progress.
    again = StudyDialog(db, session_id=sid, store=store, call=fake_call)
    assert "Didn't know 1" in again.flashcards.progress.text()
    dialog.close()
    again.close()


def test_folder_dialog_lists_lectures_and_requires_one(app, db, tmp_path):
    folder = db.create_folder("Course", kind="course")
    first = make_lecture(db, "L1", BASE)
    second = make_lecture(db, "L2", BASE + 86400)
    for sid in (first, second):
        db.set_session_folder(sid, folder)
    dialog = StudyDialog(db, folder_id=folder, prefs={}, store=generator.StudyStore(tmp_path / "s"),
                         call=lambda m: "[]")
    assert dialog.selected_session_ids() == [first, second]
    for i in range(dialog.lectures.count()):
        dialog.lectures.item(i).setCheckState(Qt.Unchecked)
    assert dialog.generate() is False
    assert "Tick at least one" in dialog.status.text()
    dialog.close()


def test_settings_cards_save_preferences(app):
    from PySide6.QtWidgets import QComboBox, QSpinBox, QVBoxLayout, QWidget

    class Window:
        def __init__(self):
            self.prefs = {"study_count": 7}

        def _read_preferences(self):
            return dict(self.prefs)

        def _set_preference(self, key, value):
            self.prefs[key] = value

    class Card(QWidget):
        def __init__(self, title, detail, control):
            super().__init__()
            self.title, self.control = title, control

    host = QWidget()
    layout = QVBoxLayout(host)
    window = Window()
    add_study_settings(layout, window, Card)
    cards = {layout.itemAt(i).widget().title: layout.itemAt(i).widget().control
             for i in range(layout.count())}
    assert set(cards) == {"Study difficulty", "Study questions", "Study language",
                          "Study: lectures in a folder"}
    assert isinstance(cards["Study questions"], QSpinBox) and cards["Study questions"].value() == 7
    cards["Study questions"].setValue(12)
    difficulty = cards["Study difficulty"]
    assert isinstance(difficulty, QComboBox) and difficulty.currentData() == "medium"
    difficulty.setCurrentIndex(difficulty.findData("hard"))
    assert window.prefs["study_count"] == 12 and window.prefs["study_difficulty"] == "hard"
