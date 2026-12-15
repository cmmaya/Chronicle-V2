"""Companion auto-answers (BU225).

Spoken questions are detected and answered on their own, with no manual or
suggest mode. :class:`AutoAnswer` owns one
:class:`~src.assistant.live_qa.QuestionDetector` per companion session, with
the smallest window (one ~5 s chunk), fed from the bridge's
``transcript_record`` signal. Detection runs on the detector's worker thread
and every answer on its own QThread; the UI thread only posts entries.

Each confident question gets exactly one answer, posted through the answer
deck in the Transcript view (anything with the same API works)::

    entry = deck.post_auto_answer(question, "14:05")  # labelled "Heard in meeting · 14:05"
    entry.append(delta) ... entry.finish(response) | entry.fail(message)

Settings: ``companion_auto_answer`` (on by default; the Auto-answer switch in
the Transcript view and Settings > AI). Detection model and "only questions
aimed at me" reuse the Live Q&A preferences. A failing detector call (no
credits, no network) is reported through ``detection_failed`` in plain words.
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from ...assistant.live_qa import (
    LIVE_QA, QuestionDetector, build_question_for_candidate,
    mode_policy_reason, normalize_question,
)

logger = logging.getLogger(__name__)

PREF = "companion_auto_answer"
WINDOW_CHUNKS = 1  # one chunk of ChunkedAudioRecorder.CHUNK_DURATION (5 s)
DETECT_INTERVAL_SECONDS = 5
NO_KEY_HINT = "Add an AI key in Settings → AI to get answers"
# A question is only answered once it has finished. With 5 s chunks the
# detector often sees "Do you know which thermal paste" before the speaker says
# "is best for a workstation?", so a candidate waits until the next chunk has
# been checked (or the speaker went quiet). A later candidate from the same or
# the next lines replaces it: that is the finished question.
SETTLE_AFTER_NEXT_CHUNK_MS = 4000   # detector time for the chunk after the question
SILENCE_MS = 7000                   # no new chunk: the speaker stopped, answer now
MAX_WAIT_MS = 20000                 # never hold a question longer than this
CONTINUATION_NOTE = ("The speaker may have kept talking after the detected words; if the "
                     "lines after it complete or change the question, answer the question "
                     "as finally asked.")


def ai_ready() -> bool:
    """Whether an AI service can answer: a local service, or a saved key."""
    try:
        from ... import config
        from ...ai.providers import provider_api_key

        name = config.get_ai_provider()
        if config.AI_PROVIDERS.get(name, {}).get("needs_key", True) is False:
            return True  # local services need no key
        return bool(provider_api_key(name))
    except Exception:  # noqa: BLE001 - a broken config means no answers
        return False


def friendly_detection_error(message: str) -> str:
    """A detector failure in plain words, with the next step."""
    text = (message or "").lower()
    if "402" in text or "credit" in text:
        return ("Auto-answer is paused: your AI account is out of credits. "
                "Add credits or choose another AI service in Settings → AI.")
    if "401" in text or "unauthor" in text or "invalid api key" in text:
        return "Auto-answer is paused: the AI key was refused. Check it in Settings → AI."
    if "429" in text or "rate" in text:
        return "Auto-answer is waiting: the AI service is busy. It will retry on the next question."
    return "Auto-answer could not reach the AI service. It will retry on the next question."


def same_question(earlier: str, later: str) -> bool:
    """Whether ``later`` is a longer or corrected reading of ``earlier``:
    most of the earlier words are still there."""
    a = set(normalize_question(earlier).split())
    b = set(normalize_question(later).split())
    if not a or not b:
        return False
    return len(a & b) / len(a) >= 0.6


def time_label(candidate) -> str:
    """HH:MM of the question; the chat view prefixes "Heard in meeting · "."""
    when = getattr(candidate, "detected_at", None)
    return when.strftime('%H:%M') if when else ""


def _default_detector(on_candidates, bridge):
    from ...assistant.openrouter_client import OpenRouterClient
    from ... import config

    # Settings > AI > Live answers; Default is the main model.
    model = config.get_task_model("live_detector")
    client = OpenRouterClient(model=model, temperature=0, task="live_detector")
    return QuestionDetector(client, on_candidates, config={
        "detector_model": model,
        "window_chunks": WINDOW_CHUNKS,
        "min_detect_interval_seconds": DETECT_INTERVAL_SECONDS,
    })


def _default_answer_thread(bridge, question, mode, session_id):
    from ...assistant.answer_modes import (build_instructions, evidence_presentation,
                                           get_mode, modes_from_getter)
    from ..window import AssistantQueryThread  # lazy: window.py imports the companion

    # BU228: the auto-answer mode's instructions, sources and model.
    answer_mode = get_mode(modes_from_getter(bridge.get_pref), mode)
    kwargs = build_instructions(answer_mode)
    return AssistantQueryThread(
        assistant_service=bridge.assistant_service, question=question, agent_id=None,
        explicit_scope="current_session", active_session_id=session_id,
        selected_session_id=session_id, conversation_id=None,
        system_instruction=kwargs["system_instruction"], persist=False,
        presentation=evidence_presentation(answer_mode),
        use_context=kwargs["use_context"], sources=kwargs["sources"],
        model=kwargs["model"],  # None: Settings > AI > Live answers, else the main model
        stream=True, reasoning_effort=LIVE_QA.get("answer_reasoning_effort"),
        max_tokens=kwargs["max_tokens"] or LIVE_QA.get("answer_max_tokens"),
        # A mode's own model overrides the AI page's per-feature model.
        task=None if kwargs["model"] else "live_answer")


class AutoAnswer(QObject):
    """Detects spoken questions and answers each once in the Chat view.

    ``chat`` is a callable returning the chat view (or None). The factories
    are for tests: ``detector_factory(on_candidates, bridge)`` returns
    something with ``start/stop/feed(record, index)``;
    ``thread_factory(bridge, question, mode, session_id)`` returns a QThread
    with ``delta_signal(str so far)``, ``finished_signal(response)`` and
    ``error_signal(str)``.
    """

    answer_started = Signal(str, str)        # question, time label
    answer_delta = Signal(str, str)          # question, text so far
    answer_finished = Signal(str, object)    # question, response
    answer_error = Signal(str, str)          # question, message
    question_marked = Signal(list, object)   # record indices, chat entry
    detection_failed = Signal(str)           # plain message for the UI
    detection_ok = Signal()                  # a detection went through again

    _detected = Signal(object)  # worker thread -> UI thread
    _detect_error = Signal(str)  # worker thread -> UI thread

    def __init__(self, bridge, chat: Callable[[], object], *, detector_factory=None,
                 thread_factory=None, ready: Callable[[], bool] = ai_ready, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self._chat = chat
        self._detector_factory = detector_factory or _default_detector
        self._thread_factory = thread_factory or _default_answer_thread
        self._ready = ready
        self.detector = None
        self.session_id: Optional[int] = None
        self._answered: set = set()
        self._threads: list = []
        self._waiting: list = []   # [{"candidate", "last", "since", "next_seen"}]
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.timeout.connect(self._flush_due)
        self._clock = None  # tests: callable returning ms
        self._detected.connect(self._on_detected, Qt.QueuedConnection)
        self._detect_error.connect(self._on_detect_error, Qt.QueuedConnection)
        bridge.transcript_record.connect(self._on_record)

    # -- state ------------------------------------------------------------

    def enabled(self) -> bool:
        return bool(self.bridge.get_pref(PREF, True))

    def available(self) -> bool:
        """False means no AI key: auto-answer stays off and the hint shows."""
        return bool(self._ready())

    def start(self, session_id: int) -> bool:
        """Begin listening for ``session_id``; False when off or no key."""
        self.stop()
        self.session_id = session_id
        self._answered = set()
        return self._start_detector()

    def set_enabled(self, on: bool) -> bool:
        """The Auto-answer switch: saves the choice and starts or stops
        listening for the current session. Returns whether it is listening."""
        self.bridge.set_pref(PREF, bool(on))
        if not on:
            self._stop_detector()
            return False
        if self.session_id is not None and self.detector is None:
            return self._start_detector()
        return self.detector is not None

    @property
    def listening(self) -> bool:
        return self.detector is not None

    def _start_detector(self) -> bool:
        if self.session_id is None or not (self.enabled() and self.available()):
            return False
        try:
            self.detector = self._detector_factory(self._detected.emit, self.bridge)
            try:
                self.detector.on_error = self._detect_error.emit
            except AttributeError:
                pass
            self.detector.start()
        except Exception as e:  # noqa: BLE001 - never interrupt recording
            logger.error("Companion auto-answer unavailable: %s", e)
            self.detector = None
            return False
        return True

    def stop(self) -> None:
        self._stop_detector()
        self._waiting = []
        self._settle.stop()
        self.session_id = None

    def _stop_detector(self) -> None:
        detector, self.detector = self.detector, None
        if detector is not None:
            try:
                detector.stop()
            except Exception as e:  # noqa: BLE001
                logger.debug("Detector stop failed: %s", e)

    # -- detection --------------------------------------------------------

    def _on_record(self, record, index):
        for item in self._waiting:
            if index > item["last"] and not item["next_seen"]:
                item["next_seen"] = self._now()
        self._arm()
        detector = self.detector
        if detector is None:
            return
        try:
            detector.feed(record, index=index)
        except Exception as e:  # noqa: BLE001 - recording outranks detection
            logger.error("Feeding the companion detector failed: %s", e)

    @Slot(str)
    def _on_detect_error(self, message):
        if self.detector is not None:
            self.detection_failed.emit(friendly_detection_error(message))

    @Slot(object)
    def _on_detected(self, candidates):
        if self.session_id is None:
            return
        self.detection_ok.emit()
        directed_only = bool(self.bridge.get_pref("live_qa_directed_only", False))
        for candidate in candidates or []:
            if mode_policy_reason(candidate, directed_only) is not None:
                continue
            if candidate.confidence < LIVE_QA.get("min_confidence", 0.8):
                continue
            key = normalize_question(candidate.text)
            if key in self._answered:
                continue
            self._hold(candidate)
        self._arm()

    # -- waiting for the question to finish ---------------------------------

    def _now(self) -> int:
        if self._clock is not None:
            return int(self._clock())
        from time import monotonic
        return int(monotonic() * 1000)

    @staticmethod
    def _span(candidate):
        indices = [i for i in (candidate.record_indices or []) if i is not None]
        return (min(indices), max(indices)) if indices else (None, None)

    def _hold(self, candidate):
        """Wait for ``candidate`` to finish; a continuation replaces a held one."""
        first, last = self._span(candidate)
        for item in self._waiting:
            _f, held_last = self._span(item["candidate"])
            if (first is not None and held_last is not None and first <= held_last + 1
                    and same_question(item["candidate"].text, candidate.text)):
                # Same lines or the very next one: the newer reading saw more
                # of the question, so it wins (the older text is not answered).
                self._answered.add(normalize_question(item["candidate"].text))
                item["candidate"] = candidate
                item["last"] = max(item["last"], last if last is not None else -1)
                item["next_seen"] = None
                return
        self._waiting.append({"candidate": candidate, "since": self._now(), "next_seen": None,
                              "last": last if last is not None else len(
                                  self.bridge.transcript_records()) - 1})

    def _due(self, item, now) -> bool:
        if now - item["since"] >= MAX_WAIT_MS:
            return True
        if item["next_seen"] is not None:
            return now - item["next_seen"] >= SETTLE_AFTER_NEXT_CHUNK_MS
        return now - item["since"] >= SILENCE_MS

    def _flush_due(self):
        now = self._now()
        due = [item for item in self._waiting if self._due(item, now)]
        self._waiting = [item for item in self._waiting if item not in due]
        for item in due:
            key = normalize_question(item["candidate"].text)
            if key in self._answered or self.session_id is None:
                continue
            self._answered.add(key)
            self._answer(item["candidate"])
        self._arm()

    def _arm(self):
        """Wake up when the next held question is due."""
        if not self._waiting:
            self._settle.stop()
            return
        now = self._now()
        waits = []
        for item in self._waiting:
            if item["next_seen"] is not None:
                end = item["next_seen"] + SETTLE_AFTER_NEXT_CHUNK_MS
            else:
                end = item["since"] + SILENCE_MS
            waits.append(min(end, item["since"] + MAX_WAIT_MS) - now)
        self._settle.start(max(0, min(waits)))

    # -- answering --------------------------------------------------------

    def _answer_mode(self, chat) -> str:
        # BU228: Settings > AI > Answer modes picks the auto-answer mode.
        from ...assistant.answer_modes import auto_answer_mode
        return auto_answer_mode(self.bridge.get_pref).id

    def _answer(self, candidate):
        chat = self._chat()
        if chat is None:
            return
        question, label = candidate.text, time_label(candidate)
        entry = chat.post_auto_answer(question, label)
        self.question_marked.emit(list(candidate.record_indices or []), entry)
        self.answer_started.emit(question, label)

        records = self.bridge.transcript_records()
        indices = [i for i in (candidate.record_indices or []) if 0 <= i < len(records)]
        mode = self._answer_mode(chat)
        # Everything heard so far, so the lines that finished the question are in.
        history = [] if mode == "general" or not indices else list(records)
        prompt = build_question_for_candidate(candidate, history)
        if indices and len(records) > max(indices) + 1:
            prompt = f"{prompt}\n\n{CONTINUATION_NOTE}"
        try:
            thread = self._thread_factory(self.bridge, prompt, mode, self.session_id)
        except Exception as e:  # noqa: BLE001
            logger.error("Auto-answer could not start: %s", e)
            entry.fail("The answer could not start. Check Settings → AI.")
            return

        entry.presentation = getattr(thread, "presentation", None)
        sent = {"text": ""}

        def on_delta(so_far):
            if getattr(entry, "cancelled", False):
                return
            delta = so_far[len(sent["text"]):] if so_far.startswith(sent["text"]) else so_far
            sent["text"] = so_far
            if delta:
                entry.append(delta)
            self.answer_delta.emit(question, so_far)

        def on_finished(response):
            entry.finish(response)  # the chat turns success=False into a failure
            self.answer_finished.emit(question, response)

        def on_error(message):
            entry.fail(message or "The answer could not be made.")
            self.answer_error.emit(question, message or "")

        thread.delta_signal.connect(on_delta)
        thread.finished_signal.connect(on_finished)
        thread.error_signal.connect(on_error)
        self._threads.append(thread)
        if hasattr(thread, "finished"):
            thread.finished.connect(lambda t=thread: t in self._threads and self._threads.remove(t))
        thread.start()
