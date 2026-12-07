"""BU225 Companion Transcript view: Explain and auto-answer."""
import os
import threading
from datetime import datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QLineEdit, QWidget

from src.app.companion import CompanionBridge, CompanionWindow
from src.app.companion import auto_answer as auto_module
from src.app.companion import bridge as bridge_module
from src.app.companion import transcript_view as tv_module
from src.app.companion.auto_answer import AutoAnswer, NO_KEY_HINT, WINDOW_CHUNKS
from src.app.companion.views import CompanionView
from src.app.session import Session
from src.assistant.live_qa import DetectedQuestion
from src.storage.database import Database

START = datetime(2026, 12, 7, 14, 5, 0)


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "chronicle.db"))
    database.connect()
    yield database
    database.disconnect()


class FakeSession:
    def __init__(self, session_id):
        self.id, self.name = session_id, "Standup"
        self.status = Session.STATUS_ACTIVE
        self.start_time = datetime.now()
        self.end_time = None

    def get_duration(self):
        return 1.0


class FakeManager:
    def __init__(self, db):
        self.db, self.current = db, None

    def get_active_session(self):
        return self.current

    def start_session(self, name, **_):
        self.current = FakeSession(self.db.create_session(name, datetime.now()))
        return self.current

    def stop_session(self, **_):
        self.current = None


# -- fakes for the chat API, detector and answer thread -----------------------

class FakeEntry:
    def __init__(self, question, time_label=""):
        self.question, self.time_label = question, time_label
        self.text, self.response, self.error = "", None, None
        self.cancelled = False

    def append(self, delta):
        self.text += delta

    def finish(self, response):
        self.response = response

    def fail(self, message):
        self.error = message


class FakeChat(CompanionView):
    name, title, icon = "chat", "Chat", "chat"
    current_mode = "general"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.explained, self.auto, self.scrolled, self.hints = [], [], [], []

    def ask(self, text):
        return FakeEntry(text)

    def explain(self, quote, context_records=()):
        self.explained.append((quote, list(context_records)))
        return FakeEntry(f"Explain: {quote}")

    def post_auto_answer(self, question, time_label=""):
        entry = FakeEntry(question, time_label)
        self.auto.append(entry)
        return entry

    def scroll_to_entry(self, entry):
        self.scrolled.append(entry)

    def set_ai_hint(self, text):
        self.hints.append(text)


class FakeNotes(CompanionView):
    name, title, icon = "notes", "Notes", "notes"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.editor = QLineEdit(self)


class FakeDetector:
    instances = []

    def __init__(self, on_candidates, bridge):
        self.on_candidates, self.fed, self.started, self.stopped = on_candidates, [], False, False
        FakeDetector.instances.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def feed(self, record, index=None):
        self.fed.append(index)


class FakeThread(QObject):
    delta_signal = Signal(str)
    finished_signal = Signal(object)
    error_signal = Signal(str)
    made = []

    def __init__(self, bridge, question, mode, session_id):
        super().__init__()
        self.question, self.mode, self.session_id = question, mode, session_id
        FakeThread.made.append(self)

    def start(self):
        self.delta_signal.emit("Friday")
        self.delta_signal.emit("Friday at noon.")
        self.finished_signal.emit(type("R", (), {"success": True})())


@pytest.fixture(autouse=True)
def fakes(monkeypatch):
    FakeDetector.instances.clear()
    FakeThread.made.clear()
    real = auto_module.AutoAnswer.__init__

    def init(self, bridge, chat, **kwargs):
        kwargs.setdefault("detector_factory", FakeDetector)
        kwargs.setdefault("thread_factory", FakeThread)
        kwargs.setdefault("ready", lambda: True)
        real(self, bridge, chat, **kwargs)

    monkeypatch.setattr(auto_module.AutoAnswer, "__init__", init)
    monkeypatch.setattr(bridge_module, "default_session_name", lambda: "Standup")
    views = {"chat": FakeChat, "notes": FakeNotes}
    import src.app.companion.window as shell_module
    original = shell_module.load_view_class
    monkeypatch.setattr(shell_module, "load_view_class",
                        lambda name: views.get(name) or original(name))


@pytest.fixture
def manager(db):
    return FakeManager(db)


@pytest.fixture
def bridge(app, manager):
    return CompanionBridge(manager)


@pytest.fixture
def window(bridge):
    win = CompanionWindow(bridge)
    win.resize(420, 640)
    yield win
    win.close_quietly()
    win.deleteLater()


def feed(app, bridge, manager, texts):
    for n, text in enumerate(texts):
        start = START + timedelta(seconds=5 * n)
        bridge.feed_live_result({"text": text, "source": "system" if n % 2 else "mic",
                                 "timestamp_start": start.isoformat(),
                                 "timestamp_end": (start + timedelta(seconds=5)).isoformat(),
                                 "session_id": manager.current.id})
    app.processEvents()


def candidate(text="When do we ship?", indices=(1,)):
    return DetectedQuestion(text=text, asker="system", kind="genuine", directed_at_user=True,
                            answerable=True, confidence=0.95, record_indices=list(indices),
                            detected_at=START + timedelta(seconds=5))


def settle(app, view, ms=60000):
    """Let held questions come due (they wait for the question to finish)."""
    auto = view.auto_answer
    base = auto._now()
    auto._clock = lambda: base + ms
    auto._flush_due()
    app.processEvents()


# -- tests ----------------------------------------------------------------------

def test_detector_uses_one_chunk_window_and_no_manual_controls(app, window, bridge, manager):
    assert WINDOW_CHUNKS == 1
    from unittest import mock
    with mock.patch("src.assistant.openrouter_client.OpenRouterClient"):
        detector = auto_module._default_detector(lambda c: None, bridge)
    assert detector.window_chunks == 1

    bridge.start_session()
    view = window.view("transcript")
    assert FakeDetector.instances and FakeDetector.instances[-1].started
    texts = {w.text().lower() for w in view.findChildren(QWidget) if hasattr(w, "text")
             and isinstance(w.text(), str)}
    assert not any(word in t for t in texts for word in ("manual", "suggest", "answer question"))


def test_records_feed_the_detector_and_show_as_bubbles(app, window, bridge, manager):
    bridge.start_session()
    feed(app, bridge, manager, ["We ship soon.", "When do we ship?"])
    view = window.view("transcript")
    assert FakeDetector.instances[-1].fed == [0, 1]
    assert sorted(view.chunks) == [0, 1]
    assert "When do we ship?" in view.text.toPlainText()


def test_detected_question_gets_one_streamed_answer_in_the_deck(app, window, bridge, manager):
    bridge.set_pref("companion_chat_mode", "transcripts")
    bridge.start_session()
    feed(app, bridge, manager, ["We ship soon.", "When do we ship?"])
    chat, view = window.view("chat"), window.view("transcript")
    detector = FakeDetector.instances[-1]

    worker = threading.Thread(target=detector.on_candidates, args=([candidate()],))
    worker.start()
    worker.join()
    app.processEvents()
    assert view.deck.entries == []  # held until the question has finished
    settle(app, view)
    # The same question again (overlapping windows) is not answered twice.
    detector.on_candidates([candidate("When do we ship?")])
    app.processEvents()
    settle(app, view)

    # Answers go to the Transcript view's deck, not to Chat.
    assert chat.auto == []
    assert len(view.deck.entries) == 1
    entry = view.deck.entries[0]
    assert entry.question == "When do we ship?"
    assert entry.label.text() == "Heard in meeting · 14:05"
    assert entry.text == "Friday at noon." and entry.response is not None
    assert FakeThread.made[0].mode == "transcripts"
    assert view.chunks[1].property("question") is True
    window.show_view("notes")
    assert view.open_answer(1) and view.deck.current is entry


def test_explain_answers_in_the_deck_without_leaving_transcript(app, window, bridge, manager,
                                                                monkeypatch):
    from src.app.companion import answer_deck

    sent = []
    monkeypatch.setattr(answer_deck.AnswerDeck, "_run_explain",
                        lambda self, entry, prompt: sent.append(prompt))
    bridge.start_session()
    feed(app, bridge, manager, ["Intro.", "The cache is sharded.", "By tenant id."])
    view, chat = window.view("transcript"), window.view("chat")
    window.show_view("transcript")
    view.select_records([1, 2])
    entry = view.explain_selection()
    assert chat.explained == []
    assert view.deck.current is entry
    assert entry.label.isHidden() and entry.question_label.isHidden()  # answer only
    assert sent[0].startswith('Selected passage: "The cache is sharded. By tenant id."')
    assert "Intro." in sent[0]
    assert window.current_view_name() == "transcript"


def test_explain_instruction_answers_or_gives_intuition():
    from src.app.companion.answer_deck import EXPLAIN_INSTRUCTION
    text = EXPLAIN_INSTRUCTION.lower()
    assert "answer it directly" in text and "what is being discussed" in text
    assert "at most 2 short sentences" in text and "speaker's feelings" in text
    assert "from transcripts" in text  # named only to forbid the label


def test_deck_shows_one_answer_at_a_time_with_arrows(app, window, bridge, manager):
    bridge.start_session()
    view = window.view("transcript")
    deck = view.deck
    first = deck.post_auto_answer("One?", "14:05")
    second = deck.post_auto_answer("Two?", "14:06")
    assert deck.current is second and deck.count.text() == "2/2"
    assert not first.isVisibleTo(deck) and second.isVisibleTo(deck)
    assert deck.previous() and deck.current is first and deck.count.text() == "1/2"
    assert not deck.previous()
    assert deck.next() and deck.current is second
    assert not deck.next()


def test_auto_answer_switch_starts_and_stops_listening(app, window, bridge, manager):
    bridge.start_session()
    view = window.view("transcript")
    assert view.deck.auto_switch.isChecked() and view.auto_answer.listening
    view.deck.auto_switch.setChecked(False)
    assert not view.auto_answer.listening and FakeDetector.instances[-1].stopped
    assert bridge.get_pref("companion_auto_answer") is False
    view.deck.auto_switch.setChecked(True)
    assert view.auto_answer.listening and bridge.get_pref("companion_auto_answer") is True
    assert view.auto_answer.session_id is not None


def test_detector_errors_show_in_plain_words(app, window, bridge, manager):
    from src.app.companion.auto_answer import friendly_detection_error
    assert "out of credits" in friendly_detection_error(
        "HTTP 402: This request's maximum cost exceeds your available credits.")
    bridge.start_session()
    view = window.view("transcript")
    view.auto_answer._on_detect_error("HTTP 402: credits")
    assert "out of credits" in view.deck.status.text() and not view.deck.status.isHidden()


def test_no_key_keeps_auto_answer_off_with_the_hint(app, bridge, manager, monkeypatch):
    real = auto_module.AutoAnswer.__init__
    monkeypatch.setattr(auto_module.AutoAnswer, "__init__",
                        lambda self, b, c, **kw: real(self, b, c, ready=lambda: False, **kw))
    win = CompanionWindow(bridge)
    try:
        bridge.start_session()
        view = win.view("transcript")
        assert view.auto_answer.detector is None
        assert not view.ai_hint.isHidden()
        assert NO_KEY_HINT in view.ai_hint.text()
        assert win.view("chat").hints[-1] == NO_KEY_HINT
    finally:
        win.close_quietly()


def test_setting_off_disables_auto_answer(app, bridge, manager):
    bridge.set_pref("companion_auto_answer", False)
    win = CompanionWindow(bridge)
    try:
        bridge.start_session()
        assert win.view("transcript").auto_answer.detector is None
        assert win.view("transcript").ai_hint.isHidden()
    finally:
        win.close_quietly()


def test_stop_tears_down_detector_and_clears(app, window, bridge, manager):
    bridge.start_session()
    feed(app, bridge, manager, ["Hi."])
    detector = FakeDetector.instances[-1]
    bridge.stop_session()
    app.processEvents()
    view = window.view("transcript")
    assert detector.stopped and view.chunks == {} and view.auto_answer.detector is None


def test_flash_record_jumps_to_transcript(app, window, bridge, manager):
    bridge.start_session()
    feed(app, bridge, manager, ["One.", "Two."])
    window.show_view("chat")
    view = window.view("transcript")
    assert view.flash_record(1)
    assert window.current_view_name() == "transcript"
    assert view.chunks[1].property("flash") is True
    assert not view.flash_record(99)


def test_failed_answer_fails_the_entry(app, window, bridge, manager, monkeypatch):
    class Failing(FakeThread):
        def start(self):
            self.error_signal.emit("The AI service is unreachable.")

    view = window.view("transcript")
    view.auto_answer._thread_factory = Failing
    bridge.start_session()
    feed(app, bridge, manager, ["Ok.", "Is it done?"])
    FakeDetector.instances[-1].on_candidates([candidate("Is it done?")])
    app.processEvents()
    settle(app, view)
    assert window.view("transcript").deck.entries[0].error == "The AI service is unreachable."


def test_settings_card_toggles_the_pref():
    from src.app.settings_dialog import PixelToggle, SettingsDialog

    class Host:
        prefs = {}

        def _get_preference(self, key, default=None):
            return self.prefs.get(key, default)

        def _set_preference(self, key, value):
            self.prefs[key] = value

    QApplication.instance() or QApplication([])
    dialog = SettingsDialog.__new__(SettingsDialog)
    dialog._window = Host()
    card = SettingsDialog._build_companion_auto_answer_card(dialog)
    toggle = card.findChild(PixelToggle)
    toggle.toggled.emit(False)
    assert Host.prefs["companion_auto_answer"] is False


def test_detector_calls_are_capped_so_low_credits_do_not_refuse_them():
    from src.assistant.live_qa import QuestionDetector

    class Client:
        kwargs = None

        def chat(self, messages, model=None, temperature=None, max_tokens=None):
            Client.kwargs = {"max_tokens": max_tokens}
            return "[]"

    detector = QuestionDetector(Client(), lambda c: None, config={"detector_max_tokens": 1000})
    assert detector._call_detector("New:\nWhen?", "m") == "[]"
    assert Client.kwargs == {"max_tokens": 1000}

    errors = []

    class Broke:
        def chat(self, **_):
            raise RuntimeError("HTTP 402: credits")

    detector = QuestionDetector(Broke(), lambda c: None)
    detector.on_error = errors.append
    assert detector._call_detector("x", "m") is None and "402" in errors[0]


def test_left_right_keys_browse_answers(app, window, bridge, manager):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    bridge.start_session()
    window.show()
    window.show_view("transcript")
    view = window.view("transcript")
    first = view.deck.post_auto_answer("One?")
    second = view.deck.post_auto_answer("Two?")
    window.activateWindow()
    QTest.qWaitForWindowActive(window, 1000)
    view.setFocus()
    app.processEvents()
    QTest.keyClick(view, Qt.Key_Left)
    assert view.deck.current is first
    QTest.keyClick(view, Qt.Key_Right)
    assert view.deck.current is second


def test_question_waits_and_a_longer_reading_replaces_it(app, window, bridge, manager):
    bridge.start_session()
    view = window.view("transcript")
    auto = view.auto_answer
    now = [0]
    auto._clock = lambda: now[0]
    feed(app, bridge, manager, ["Okay.", "Do you know which is the best thermal"])
    auto._on_detected([candidate("Do you know which is the best thermal?", (0, 1))])
    now[0] = 3000
    auto._flush_due()
    assert view.deck.entries == []  # not answered mid-question
    feed(app, bridge, manager, ["paste for a workstation?"])
    auto._on_detected([candidate("Do you know which is the best thermal paste for a workstation?",
                                 (1, 2))])
    now[0] = 6000
    auto._flush_due()
    assert view.deck.entries == []  # the continuation re-armed the wait
    settle(app, view)
    assert [e.question for e in view.deck.entries] == [
        "Do you know which is the best thermal paste for a workstation?"]
    assert "paste for a workstation?" in FakeThread.made[-1].question


def test_a_different_next_question_is_answered_too(app, window, bridge, manager):
    bridge.start_session()
    view = window.view("transcript")
    feed(app, bridge, manager, ["When do we ship?", "Who owns the budget?"])
    view.auto_answer._on_detected([candidate("When do we ship?", (0,))])
    view.auto_answer._on_detected([candidate("Who owns the budget?", (0, 1))])
    settle(app, view)
    assert [e.question for e in view.deck.entries] == ["When do we ship?", "Who owns the budget?"]


def test_silence_answers_without_a_next_chunk(app, window, bridge, manager):
    from src.app.companion.auto_answer import SILENCE_MS
    bridge.start_session()
    view = window.view("transcript")
    auto = view.auto_answer
    now = [0]
    auto._clock = lambda: now[0]
    feed(app, bridge, manager, ["When do we ship?"])
    auto._on_detected([candidate("When do we ship?", (0,))])
    now[0] = SILENCE_MS - 1
    auto._flush_due()
    assert view.deck.entries == []
    now[0] = SILENCE_MS
    auto._flush_due()
    assert len(view.deck.entries) == 1


def test_answers_render_markdown_and_drop_empty_sources():
    from src.app.companion.chat_view import drop_empty_sources
    text = "From transcripts: No answer found\nGeneral knowledge: Use **Arctic MX-6**."
    assert drop_empty_sources(text) == "General knowledge: Use **Arctic MX-6**."
    assert drop_empty_sources("From transcripts: No answer found") == \
        "From transcripts: No answer found"
    QApplication.instance() or QApplication([])
    from src.app.companion.chat_view import ChatEntry
    entry = ChatEntry("Q?", kind="auto")
    entry.append(text)
    html_text = entry.answer_label.text()
    assert "<b>Arctic MX-6</b>" in html_text and "**" not in html_text
    assert "No answer found" not in html_text
