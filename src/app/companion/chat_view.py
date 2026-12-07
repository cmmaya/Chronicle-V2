"""Companion Chat view (BU227).

One conversation thread per session, newest at the bottom, answers streamed.
Three kinds of entries: the user's question, "Heard in meeting · HH:MM"
(auto-answers, BU225) and "Explain: <quote>" (BU225).

Public API (BU225 and the shell code against it; signatures are fixed):

- ``ask(text) -> ChatEntry``: a question from the shell's "Ask anything" box;
  answered here in the background with the chosen answer mode.
- ``explain(quote, context_records) -> ChatEntry``: "Explain" on transcript
  text; also answered here in the background.
- ``post_auto_answer(question, time_label) -> ChatEntry``: only creates the
  entry; the caller streams into it with ``entry.append(delta)`` (deltas, not
  the text so far) and ends with ``entry.finish(response)`` or
  ``entry.fail(message)``.
- ``unread_changed(int)``: entries added while Chat is not on screen.

One **answer type** picker above the box, like the main window's chat: the
assistant agents first (Chronicle Assistant, Concise Helper, Research Helper -
``config.ASSISTANT_AGENTS``; an agent answers exactly as the main window does,
with the session's transcript, documents and screenshots), then the answer
modes from Settings > AI > Answer modes (BU228). The choice is remembered in
``companion_chat_answer_type`` ("agent:<id>" or "mode:<id>"); the default is
the main window's default agent. Scope is always this session; the service
persists the conversation in ``assistant_messages`` so reopening the session
shows it again.
"""
from __future__ import annotations

import logging
import re
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .views import CompanionView, placeholder_label

logger = logging.getLogger(__name__)

MODE_PREF = "companion_chat_mode"
EXPLAIN_PROMPT = "Explain this part of the meeting in plain words"
_QUOTE_RE = re.compile(r'^Quote: "(.*)"$', re.M)
_TIME_RE = re.compile(r"\[?\b(\d{1,2}:\d{2}(?::\d{2})?)\b\]?")


TYPE_PREF = "companion_chat_answer_type"


def agent_choices() -> list:
    """``[(agent_id, label)]`` in the main window's order."""
    from ...config import ASSISTANT_AGENTS
    return [(key, info.get("label", key)) for key, info in ASSISTANT_AGENTS.get("agents", {}).items()]


def default_answer_type() -> str:
    from ...config import ASSISTANT_AGENTS
    return f"agent:{ASSISTANT_AGENTS.get('default') or next(iter(agent_choices()), ('', ''))[0]}"


def answer_modes(prefs_getter=None) -> list:
    """``[(key, label, tooltip)]`` the chips offer, from Settings > AI >
    Answer modes (BU228). Without prefs, the built-ins."""
    from ...assistant.answer_modes import chip_list, modes_from_getter
    prefs = modes_from_getter(prefs_getter) if prefs_getter is not None else {}
    return chip_list(prefs)


def explain_question(quote: str, context_records=()) -> str:
    """The prompt "Explain" sends: instruction, quote, then the context text."""
    lines = []
    for record in context_records or ():
        lines.append(getattr(record, "display_text", None) or getattr(record, "text", "") or str(record))
    context = "\n".join(line for line in lines if line)
    prompt = f'{EXPLAIN_PROMPT}.\n\nQuote: "{quote}"'
    return prompt + (f"\n\nContext:\n{context}" if context else "")


_NO_ANSWER_RE = re.compile(
    r"^\s*(From transcripts|From documents)\s*:\s*No answer found\.?\s*$", re.I | re.M)


def drop_empty_sources(text: str) -> str:
    """Remove "From transcripts: No answer found" lines when another line
    carries the answer: they say nothing the reader needs."""
    stripped = _NO_ANSWER_RE.sub("", text or "")
    if not stripped.strip():
        return text or ""
    return re.sub(r"\n{3,}", "\n\n", stripped).strip("\n")


def _quote_of(question: str) -> Optional[str]:
    if not question.startswith(EXPLAIN_PROMPT):
        return None
    match = _QUOTE_RE.search(question)
    return match.group(1) if match else question


_STYLE = """
QLabel#CompanionChatLabel { color: #8EA7D8; background: transparent; border: none;
    font-family: 'Courier New'; font-size: 12px; font-weight: 700; }
QLabel#CompanionChatQuestion { color: #FFF0BF; background: transparent; border: none;
    font-family: 'Courier New'; font-size: 14px; font-weight: 700; }
QLabel#CompanionChatAnswer { color: #BFD2FF; background: transparent; border: none;
    font-family: 'Courier New'; font-size: 14px; }
QLabel#CompanionChatError { color: #FFD9D3; background: transparent; border: none;
    font-family: 'Courier New'; font-size: 13px; }
QFrame#CompanionChatEntry { background: #071D52; border: 1px solid #254D9C; }
QFrame#CompanionChatEntry[kind="auto"], QFrame#CompanionChatEntry[kind="explain"] {
    background: transparent; border: 1px dashed #254D9C; }
QPushButton#CompanionChatChip, QPushButton#CompanionChatSmall {
    color: #BFD2FF; background: transparent; border: 1px solid #254D9C;
    font-family: 'Courier New'; font-size: 12px; padding: 2px 8px; }
QPushButton#CompanionChatChip:checked { color: #FFE9A8; background: #274F9B; border-color: #FFE9A8; }
QPushButton#CompanionAnswerType { color: #FFE9A8; background: #274F9B; border: 1px solid #FFE9A8;
    font-family: 'Courier New'; font-size: 12px; font-weight: 700; padding: 5px 12px; text-align: left; }
QPushButton#CompanionAnswerType:hover { border-color: #FFF0BF; }
QPushButton#CompanionAnswerType::menu-indicator { width: 0px; }
QPushButton#CompanionChatChip:hover, QPushButton#CompanionChatSmall:hover { border-color: #4A78D8; }
QPushButton#CompanionChatHint { color: #8EA7D8; background: transparent; border: none;
    font-family: 'Courier New'; font-size: 12px; text-align: left; padding: 2px 0; }
QPushButton#CompanionChatHint:hover { color: #FFE9A8; }
QFrame#CompanionChatEntry[flash="true"] { border: 1px solid #FFE9A8; }
QScrollArea#CompanionChatScroll, QWidget#CompanionChatThread { background: transparent; border: none; }
"""


class ChatEntry(QFrame):
    """One question and its answer as it streams in."""

    def __init__(self, question: str, time_label: str = "", kind: str = "question",
                 label: str = "", parent=None):
        super().__init__(parent)
        self.question = question
        self.time_label = time_label
        self.kind = kind
        self.text = ""
        self.response = None
        self.error = None
        self.done = False
        self.cancelled = False
        self.on_retry: Optional[Callable[[], None]] = None
        self.on_cancel: Optional[Callable[[], None]] = None
        self.on_link: Optional[Callable[[str], None]] = None

        self.setObjectName("CompanionChatEntry")
        self.setProperty("kind", kind)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        self.label = QLabel(label)
        self.label.setObjectName("CompanionChatLabel")
        self.label.setVisible(bool(label))
        layout.addWidget(self.label)
        self.question_label = QLabel(f"> {question}" if kind == "question" else question)
        self.question_label.setObjectName("CompanionChatQuestion")
        self.question_label.setWordWrap(True)
        self.question_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.question_label.setVisible(kind != "explain")
        layout.addWidget(self.question_label)
        self.answer_label = QLabel("Thinking...")
        self.answer_label.setObjectName("CompanionChatAnswer")
        self.answer_label.setWordWrap(True)
        self.answer_label.setTextFormat(Qt.RichText)
        self.answer_label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.answer_label.setOpenExternalLinks(False)
        self.answer_label.linkActivated.connect(lambda href: self.on_link and self.on_link(href))
        layout.addWidget(self.answer_label)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.error_label = QLabel()
        self.error_label.setObjectName("CompanionChatError")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        row.addWidget(self.error_label, 1)
        self.stop_button = self._small("Stop", "Stop this answer", lambda: self.on_cancel and self.on_cancel())
        self.retry_button = self._small("Retry", "Ask this again", lambda: self.on_retry and self.on_retry())
        self.retry_button.hide()
        # Auto-answers are streamed by their caller, which owns stopping them.
        self.stop_button.setVisible(kind != "auto")
        row.addWidget(self.stop_button, 0, Qt.AlignRight)
        row.addWidget(self.retry_button, 0, Qt.AlignRight)
        layout.addLayout(row)

    def _small(self, text, tip, slot):
        button = QPushButton(text)
        button.setObjectName("CompanionChatSmall")
        button.setToolTip(tip)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(slot)
        return button

    # -- the streaming API ------------------------------------------------

    def append(self, delta: str) -> None:
        """Add streamed answer text."""
        if self.done:
            return
        self.text += delta or ""
        self._render(self.text)

    def finish(self, response) -> None:
        """The answer is complete; ``response`` is an AnswerResponse (or None)."""
        if self.done:
            return
        answer = getattr(response, "answer", None)
        if response is not None and not getattr(response, "success", True):
            self.fail(getattr(response, "error", None) or "The answer could not be made.")
            return
        if answer is None and response is not None:
            answer = getattr(response, "clarification_question", None)
        if answer:
            self.text = answer
        self.response = response
        self.done = True
        self._render(self.text, getattr(response, "screenshot_refs", None) or [])
        self.stop_button.hide()

    def fail(self, message: str) -> None:
        """The answer could not be made; ``message`` is plain language."""
        if self.done:
            return
        self.error = message or "The answer could not be made."
        self.done = True
        self.stop_button.hide()
        if not self.text:
            self.answer_label.hide()
        self.error_label.setText(self.error)
        self.error_label.show()
        self.retry_button.setVisible(self.on_retry is not None)

    def reset(self) -> None:
        """Back to waiting, for Retry."""
        self.text, self.response, self.error = "", None, None
        self.done = self.cancelled = False
        self.answer_label.setText("Thinking...")
        self.answer_label.show()
        self.error_label.hide()
        self.retry_button.hide()
        self.stop_button.setVisible(self.kind != "auto")

    def _render(self, text: str, screenshot_refs=()) -> None:
        from ..pixel_widgets import format_answer_html

        body = format_answer_html(drop_empty_sources(text)) if text else ""
        body = _TIME_RE.sub(
            lambda m: f'<a href="t:{m.group(1)}" style="color:#FFE9A8;">{m.group(0)}</a>', body)
        for shot in screenshot_refs:
            body += (f'<br><a href="shot:{int(shot)}" style="color:#FFE9A8;">'
                     f'View screenshot #{int(shot)}</a>')
        self.answer_label.setText(body or "Thinking...")


class ChatView(CompanionView):
    name = "chat"
    title = "Chat"
    icon = "chat"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries: list = []
        self.conversation_id: Optional[int] = None
        self.answer_type = default_answer_type()
        self._all_modes: list = []
        self._unread = 0
        self._threads: dict = {}
        self.setStyleSheet(_STYLE)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("CompanionChatScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.thread_widget = QWidget()
        self.thread_widget.setObjectName("CompanionChatThread")
        self.thread_layout = QVBoxLayout(self.thread_widget)
        self.thread_layout.setContentsMargins(0, 0, 0, 0)
        self.thread_layout.setSpacing(10)
        self.hint = placeholder_label("Ask anything about this session from the box below.")
        self.thread_layout.addWidget(self.hint)
        self.thread_layout.addStretch(1)
        self.scroll.setWidget(self.thread_widget)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _lo, hi: self.scroll.verticalScrollBar().setValue(hi))
        self.ai_hint = QPushButton()
        self.ai_hint.setObjectName("CompanionChatHint")
        self.ai_hint.setCursor(Qt.PointingHandCursor)
        self.ai_hint.setToolTip("Open Chronicle's main window")
        self.ai_hint.clicked.connect(lambda: self.bridge is not None and self.bridge.open_main_window())
        self.ai_hint.hide()
        layout.addWidget(self.ai_hint)
        layout.addWidget(self.scroll, 1)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.type_button = QPushButton()
        self.type_button.setObjectName("CompanionAnswerType")
        self.type_button.setCursor(Qt.PointingHandCursor)
        self.type_button.setToolTip("How answers are written: an assistant like the main "
                                    "window's, or one of your answer modes (Settings → AI)")
        self.type_menu = QMenu(self.type_button)
        self.type_button.setMenu(self.type_menu)
        row.addWidget(self.type_button)
        row.addStretch(1)
        layout.addLayout(row)
        self._build_menu(answer_modes())

    # -- lifecycle ----------------------------------------------------------

    def attach(self, bridge, shell):
        super().attach(bridge, shell)
        self.reload_modes()

    def set_session(self, session_id):
        if session_id == self.session_id and self.entries:
            return
        self._drop_entries()
        super().set_session(session_id)
        self._load_conversation()

    def clear(self):
        super().clear()
        self._drop_entries()

    def activated(self):
        self._set_unread(0)

    # -- modes --------------------------------------------------------------

    def _prefs(self) -> dict:
        from ...assistant.answer_modes import modes_from_getter
        return modes_from_getter(self.bridge.get_pref) if self.bridge is not None else {}

    def reload_modes(self) -> None:
        """Rebuild the picker (Settings > AI > Answer modes changed, BU228)."""
        self._build_menu(answer_modes(self.bridge.get_pref if self.bridge is not None else None))
        stored = self.bridge.get_pref(TYPE_PREF, None) if self.bridge is not None else None
        self.answer_type = stored if self._valid(stored) else default_answer_type()
        self._sync_type()

    @property
    def mode(self) -> Optional[str]:
        """The answer mode id, or None when an agent answers."""
        kind, _, key = self.answer_type.partition(":")
        return key if kind == "mode" else None

    @property
    def agent_id(self) -> Optional[str]:
        kind, _, key = self.answer_type.partition(":")
        return key if kind == "agent" else None

    @property
    def current_mode(self) -> Optional[str]:
        return self.mode

    def choices(self) -> list:
        """``[(answer_type, label)]`` the picker offers, in order."""
        return ([(f"agent:{key}", label) for key, label in agent_choices()]
                + [(f"mode:{key}", label) for key, label, _tip in self._all_modes])

    def _valid(self, answer_type) -> bool:
        return bool(answer_type) and answer_type in [c[0] for c in self.choices()]

    def _build_menu(self, modes) -> None:
        self._all_modes = list(modes)
        self.type_menu.clear()
        self._type_actions = {}
        agents = agent_choices()
        if agents:
            self.type_menu.addSection("Assistants")
        for key, label in agents:
            self._add_type_action(f"agent:{key}", label, "Answers like the main window's chat, "
                                  "using this session's transcript, documents and screenshots")
        if modes:
            self.type_menu.addSection("Answer modes")
        for key, label, tip in modes:
            self._add_type_action(f"mode:{key}", label, tip)
        if not self._valid(self.answer_type):
            self.answer_type = default_answer_type()
        self._sync_type()

    def _add_type_action(self, answer_type, label, tip):
        action = self.type_menu.addAction(label)
        action.setCheckable(True)
        action.setToolTip(tip)
        action.triggered.connect(lambda _c=False, a=answer_type: self.set_answer_type(a))
        self._type_actions[answer_type] = action

    def set_answer_type(self, answer_type: str) -> None:
        if not self._valid(answer_type):
            return
        self.answer_type = answer_type
        self._sync_type()
        if self.bridge is not None:
            self.bridge.set_pref(TYPE_PREF, answer_type)
            if self.mode is not None:
                from ...assistant.answer_modes import DEFAULT_PREF
                self.bridge.set_pref(DEFAULT_PREF, self.mode)
                self.bridge.set_pref(MODE_PREF, self.mode)

    def set_mode(self, key: str) -> None:
        """Pick answer mode ``key`` (BU228)."""
        self.set_answer_type(f"mode:{key}")

    def set_agent(self, agent_id: str) -> None:
        self.set_answer_type(f"agent:{agent_id}")

    def _sync_type(self):
        for answer_type, action in getattr(self, "_type_actions", {}).items():
            action.setChecked(answer_type == self.answer_type)
        label = dict(self.choices()).get(self.answer_type, "")
        self.type_button.setText(f"{label} ▾")

    # -- hints and scrolling (used by BU225) --------------------------------

    def set_ai_hint(self, text: str) -> None:
        """One quiet line atop the thread; clicking opens the main window."""
        self.ai_hint.setText(text or "")
        self.ai_hint.setVisible(bool(text))

    def scroll_to_entry(self, entry) -> None:
        """Scroll to ``entry`` and flash it briefly."""
        if entry not in self.entries:
            return
        self.scroll.ensureWidgetVisible(entry, 0, 20)
        entry.setProperty("flash", True)
        entry.style().unpolish(entry)
        entry.style().polish(entry)

        def unflash():
            try:
                entry.setProperty("flash", False)
                entry.style().unpolish(entry)
                entry.style().polish(entry)
            except RuntimeError:
                pass

        QTimer.singleShot(1200, unflash)

    # -- public API ---------------------------------------------------------

    def ask(self, text: str) -> ChatEntry:
        entry = self._add(ChatEntry(text))
        self._run(entry, text)
        return entry

    def explain(self, quote: str, context_records=()) -> ChatEntry:
        entry = self._add(ChatEntry(quote, kind="explain", label=f"Explain: {quote}"))
        self._run(entry, explain_question(quote, context_records))
        return entry

    def post_auto_answer(self, question: str, time_label: str = "") -> ChatEntry:
        label = "Heard in meeting" + (f" · {time_label}" if time_label else "")
        return self._add(ChatEntry(question, time_label, kind="auto", label=label))

    # -- background answers -------------------------------------------------

    def _run(self, entry: ChatEntry, question: str) -> None:
        entry.on_retry = lambda: (entry.reset(), self._run(entry, question))
        entry.on_cancel = lambda: self._cancel(entry)
        service = getattr(self.bridge, "assistant_service", None)
        if service is None:
            entry.fail("The assistant isn't ready yet. Open Chronicle's main window and try again.")
            return
        from ...assistant.answer_modes import build_instructions, get_mode
        from ...config import ASSISTANT_AGENTS
        from ..window import AssistantQueryThread

        if self.agent_id is not None:
            # Exactly the main window's chat: the agent's own instructions and
            # model, every source of the session (transcript, documents, screenshots).
            kwargs = {"agent_id": self.agent_id, "system_instruction": None, "use_context": True,
                      "sources": None, "model": None, "max_tokens": None}
        else:
            kwargs = build_instructions(get_mode(self._prefs(), self.mode))
            kwargs["agent_id"] = ASSISTANT_AGENTS.get("default")
        thread = AssistantQueryThread(
            assistant_service=service,
            question=question,
            agent_id=kwargs["agent_id"],
            explicit_scope="current_session",
            active_session_id=self.session_id,
            selected_session_id=self.session_id,
            conversation_id=self.conversation_id,
            system_instruction=kwargs["system_instruction"],
            persist=True,
            use_context=kwargs["use_context"],
            sources=kwargs["sources"],
            model=kwargs["model"],
            max_tokens=kwargs["max_tokens"],
            stream=True,
        )
        shown = [0]

        def on_delta(so_far):
            if not entry.cancelled:
                entry.append(so_far[shown[0]:])
                shown[0] = len(so_far)

        def on_finished(response):
            if entry.cancelled:
                return
            conv = getattr(response, "conversation_id", None)
            if conv:
                self.conversation_id = conv
            entry.finish(response)

        def on_error(message):
            if not entry.cancelled:
                logger.warning("Companion chat answer failed: %s", message)
                entry.fail("The answer could not be made. Check your connection and try again.")

        thread.delta_signal.connect(on_delta)
        thread.finished_signal.connect(on_finished)
        thread.error_signal.connect(on_error)
        thread.finished.connect(lambda: self._threads.pop(id(thread), None))
        self._threads[id(thread)] = thread
        thread.start()

    def _cancel(self, entry: ChatEntry) -> None:
        """Stop showing (and so stop waiting for) this answer.

        The request already sent can't be recalled; its reply is dropped."""
        entry.cancelled = True
        entry.fail("Stopped.")

    def wait_for_answers(self, timeout_ms: int = 5000) -> None:
        """Block until background answers end (tests and shutdown only)."""
        for thread in list(self._threads.values()):
            thread.wait(timeout_ms)

    # -- entries ------------------------------------------------------------

    def _add(self, entry: ChatEntry) -> ChatEntry:
        entry.on_link = self._on_link
        self.hint.hide()
        self.thread_layout.insertWidget(self.thread_layout.count() - 1, entry)
        self.entries.append(entry)
        visible = self.shell is not None and getattr(self.shell, "current_view_name", lambda: "")() == "chat"
        if not visible:
            self._set_unread(self._unread + 1)
        return entry

    def _set_unread(self, n: int) -> None:
        if n != self._unread:
            self._unread = n
            self.unread_changed.emit(n)

    def _drop_entries(self) -> None:
        for entry in self.entries:
            entry.cancelled = True
            entry.setParent(None)
            entry.deleteLater()
        self.entries = []
        self.conversation_id = None
        self.hint.show()
        self._set_unread(0)

    def _load_conversation(self) -> None:
        """Show this session's stored conversation (database read only)."""
        db = getattr(self.bridge, "db", None)
        if db is None or self.session_id is None:
            return
        try:
            conv = db.get_conversation_for_session(self.session_id)
            messages = db.get_messages(conv["id"]) if conv else []
        except Exception:  # noqa: BLE001 - an empty thread is a fine fallback
            logger.debug("Could not load the companion conversation", exc_info=True)
            return
        if conv:
            self.conversation_id = conv["id"]
        pending = None
        for message in messages:
            if message.get("role") == "user":
                question = message.get("content") or ""
                quote = _quote_of(question)
                pending = (ChatEntry(quote, kind="explain", label=f"Explain: {quote}")
                           if quote is not None else ChatEntry(question))
                pending.on_link = self._on_link
                self.thread_layout.insertWidget(self.thread_layout.count() - 1, pending)
                self.entries.append(pending)
            elif pending is not None:
                pending.text = message.get("content") or ""
                pending.finish(None)
                pending = None
        if pending is not None:
            pending.fail("This question has no saved answer.")
        if self.entries:
            self.hint.hide()

    # -- links --------------------------------------------------------------

    def _on_link(self, href: str) -> None:
        kind, _, value = href.partition(":")
        if kind == "t":
            self._show_moment(value)
        elif kind == "shot":
            self._open_screenshot(int(value))

    def _show_moment(self, time_text: str) -> None:
        if self.shell is None:
            return
        self.shell.show_view("transcript")
        index = None
        records = self.bridge.transcript_records() if self.bridge is not None else []
        for i, record in enumerate(records):
            start = getattr(record, "start_dt", None)
            if start is not None and start.strftime("%H:%M:%S").startswith(time_text.zfill(5)):
                index = i
                break
        view = self.shell.view("transcript")
        flash = getattr(view, "flash_record", None)
        if flash is not None and index is not None:
            flash(index)

    def _open_screenshot(self, screenshot_id: int) -> None:
        db = getattr(self.bridge, "db", None)
        if db is None or self.session_id is None:
            return
        from ..screenshot_viewer import ScreenshotViewer

        info = self.bridge.session_info() or {}
        viewer = ScreenshotViewer(db, self.session_id, info.get("name", ""), parent=self.window(),
                                  focus_screenshot_id=screenshot_id)
        viewer.setAttribute(Qt.WA_DeleteOnClose, True)
        viewer.show()


VIEW_CLASS = ChatView
