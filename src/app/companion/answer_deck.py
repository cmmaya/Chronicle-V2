"""The answer deck at the bottom of the companion's Transcript view.

Answers to questions heard in the meeting (auto-answers) and explanations of
selected transcript text appear here, right above the "Ask anything" bar,
**one at a time**. The ‹ › buttons, or the Left/Right arrow keys, move between
them; a new answer comes to the front. The **Auto-answer** switch turns
question detection on and off (preference ``companion_auto_answer``, also in
Settings > AI).

Entries reuse :class:`~.chat_view.ChatEntry`, so the streaming API is the
chat's: ``post_auto_answer(question, time_label) -> entry`` then
``entry.append(delta)`` ... ``entry.finish(response)`` | ``entry.fail(message)``.
"""
from __future__ import annotations

from ..theme import PALETTE as _C
import logging
from typing import Callable, Optional

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .chat_view import _STYLE as ENTRY_STYLE, ChatEntry
from .. import theme
from ..ui_kit import view_qss

logger = logging.getLogger(__name__)

# Explain answers the selected question, or gives an intuition for the idea,
# using the meeting around it. It is its own instruction rather than an answer
# mode: the modes' "From transcripts / General knowledge" layout is noise here.
EXPLAIN_INSTRUCTION = (
    "You help someone follow a live meeting or lecture. They selected a passage of the "
    "transcript. Reply in at most 2 short sentences (about 40 words), plain text.\n"
    "- If the passage asks a real question, answer it directly, starting with the answer.\n"
    "- Otherwise (including rhetorical questions) say simply what is being discussed here "
    "and what it means, using the meeting context.\n"
    "Do not describe the speaker's feelings or tone, do not start with \"The speaker\", "
    "do not repeat the passage, and use no headings, lists or labels such as "
    "\"From transcripts\" or \"General knowledge\"."
)
# Explanations are short by design; the cap keeps a chatty model from running on.
EXPLAIN_MAX_TOKENS = 600  # room for reasoning models; the instruction keeps the reply short

DECK_STYLE = ENTRY_STYLE + f"""
QFrame#CompanionAnswerDeck {{ background: {_C.BLUE_850_C}; border: 2px solid {_C.BLUE_600}; border-radius: 8px; }}
QFrame#CompanionAnswerDeck QFrame#CompanionChatEntry {{ background: transparent; border: none; }}
QScrollArea#CompanionDeckScroll, QWidget#CompanionDeckBody {{ background: transparent; border: none; }}
QLabel#CompanionDeckCount, QLabel#CompanionDeckEmpty {{ color: {_C.BLUE_300}; background: transparent;
    border: none; font-family: 'Courier New'; font-size: 12px; }}
QLabel#CompanionDeckStatus {{ color: {_C.AMBER_150_B}; background: transparent; border: none;
    font-family: 'Courier New'; font-size: 12px; }}
QPushButton#CompanionDeckArrow {{ color: {_C.AMBER_150_C}; background: transparent; border: 1px solid {_C.BLUE_600};
    border-radius: 4px; font-family: 'Courier New'; font-size: 14px; font-weight: 700;
    min-width: 22px; padding: 0px 4px; }}
QPushButton#CompanionDeckArrow:hover {{ border-color: {_C.BLUE_450}; }}
QPushButton#CompanionDeckArrow:disabled {{ color: {_C.BLUE_600}; border-color: {_C.BLUE_750_E}; }}
QPushButton#CompanionAutoSwitch {{ color: {_C.BLUE_300}; background: transparent; border: 1px solid {_C.BLUE_600};
    border-radius: 6px; font-family: 'Courier New'; font-size: 12px; font-weight: 700;
    padding: 2px 8px; }}
QPushButton#CompanionAutoSwitch:checked {{ color: {_C.BLUE_850_A}; background: {_C.AMBER_150_B}; border-color: {_C.AMBER_150_B}; }}
QPushButton#CompanionAutoSwitch:hover {{ border-color: {_C.BLUE_450}; }}
"""


def explain_prompt(quote: str, context_records=()) -> str:
    """The user message Explain sends: the passage, then what came before it."""
    lines = []
    for record in context_records or ():
        text = getattr(record, "display_text", None) or getattr(record, "text", "") or str(record)
        if text:
            lines.append(text)
    prompt = f'Selected passage: "{quote}"'
    if lines:
        prompt += "\n\nWhat was said just before and including it:\n" + "\n".join(lines)
    return prompt


class AnswerDeck(QFrame):
    """One answer card at a time, with ‹ n/m › and the Auto-answer switch."""

    auto_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CompanionAnswerDeck")
        t = theme.semantic
        self.setStyleSheet(view_qss("transcript") + f"""
            QFrame#CompanionAnswerDeck {{ background: {t('surface')};
                border: 1px solid {t('control_border')}; border-radius: 8px; }}
            QPushButton#CompanionAutoSwitch {{ color: {t('text')};
                background: {t('surface')}; padding: 4px 8px; }}
            QPushButton#CompanionAutoSwitch:checked {{ color: {t('on_action')};
                background: {t('action')}; border-color: {t('action')}; }}
            QPushButton#CompanionAutoSwitch:disabled {{ color: {t('disabled_text')};
                background: {t('surface')}; }}
            QLabel#CompanionDeckEmpty, QLabel#CompanionDeckCount {{ color: {t('secondary')}; }}
            QLabel#CompanionDeckStatus {{ color: {t('error')}; }}
        """)
        self.setFocusPolicy(Qt.ClickFocus)
        self.entries: list = []
        self.index = -1
        self._threads: dict = {}
        self.bridge = None
        self.session_id: Optional[int] = None
        self.on_link: Optional[Callable[[str], None]] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.px('sm', 10), theme.px('sm', 6), theme.px('sm', 10), 8)
        layout.setSpacing(4)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(theme.px('sm', 6))
        self.auto_switch = QPushButton("Auto-answer")
        self.auto_switch.setObjectName("CompanionAutoSwitch")
        self.auto_switch.setCheckable(True)
        self.auto_switch.setCursor(Qt.PointingHandCursor)
        self.auto_switch.setToolTip(
            "Answer questions heard in the meeting automatically. Each detected question "
            "uses AI credits.")
        self.auto_switch.toggled.connect(self._on_switch)
        row.addWidget(self.auto_switch)
        row.addStretch(1)
        self.prev_button = self._arrow("‹", "Previous answer (Left arrow)", self.previous)
        self.count = QLabel("")
        self.count.setObjectName("CompanionDeckCount")
        self.next_button = self._arrow("›", "Next answer (Right arrow)", self.next)
        row.addWidget(self.prev_button)
        row.addWidget(self.count)
        row.addWidget(self.next_button)
        layout.addLayout(row)

        self.status = QLabel("")
        self.status.setObjectName("CompanionDeckStatus")
        self.status.setWordWrap(True)
        self.status.hide()
        layout.addWidget(self.status)

        self.empty = QLabel("Answers to questions heard in the meeting, and your Explain "
                            "requests, appear here.")
        self.empty.setObjectName("CompanionDeckEmpty")
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("CompanionDeckScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body.setObjectName("CompanionDeckBody")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(0)
        self.body_layout.addStretch(1)  # the card sits at the top, never stretched
        self.scroll.setWidget(self.body)
        self.scroll.viewport().setStyleSheet("background: transparent;")
        self.scroll.hide()
        layout.addWidget(self.scroll, 1)
        self._sync()

    def _arrow(self, text, tip, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("CompanionDeckArrow")
        button.setToolTip(tip)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        button.clicked.connect(slot)
        return button

    # -- state ----------------------------------------------------------------

    def set_auto(self, on: bool) -> None:
        """Show the switch's state without emitting ``auto_toggled``."""
        self.auto_switch.blockSignals(True)
        self.auto_switch.setChecked(bool(on))
        self.auto_switch.blockSignals(False)
        self._sync_switch_text()

    def _on_switch(self, on: bool) -> None:
        self._sync_switch_text()
        if not on:
            self.set_status("")
        self.auto_toggled.emit(bool(on))

    def _sync_switch_text(self) -> None:
        self.auto_switch.setText("Auto-answer: on" if self.auto_switch.isChecked()
                                 else "Auto-answer: off")

    def set_status(self, text: str) -> None:
        self.status.setText(text or "")
        self.status.setVisible(bool(text))

    def clear(self) -> None:
        for entry in self.entries:
            entry.cancelled = True
            entry.setParent(None)
            entry.deleteLater()
        self.entries = []
        self.index = -1
        self.set_status("")
        self._sync()

    # -- adding answers -------------------------------------------------------

    def post_auto_answer(self, question: str, time_label: str = "") -> ChatEntry:
        label = "Heard in meeting" + (f" · {time_label}" if time_label else "")
        return self._add(ChatEntry(question, time_label, kind="auto", label=label))

    def explain(self, quote: str, context_records=()) -> ChatEntry:
        """Answer or explain ``quote`` here, in the background."""
        # Answer only: the selection can be long, and it is still highlighted above.
        entry = self._add(ChatEntry(quote, kind="explain"))
        self._run_explain(entry, explain_prompt(quote, context_records))
        return entry

    def _add(self, entry: ChatEntry) -> ChatEntry:
        entry.on_link = lambda href: self.on_link and self.on_link(href)
        entry.installEventFilter(self)  # grows the card as the answer streams in
        entry.label.setWordWrap(True)
        self.body_layout.insertWidget(self.body_layout.count() - 1, entry)
        self.entries.append(entry)
        self.show_index(len(self.entries) - 1)
        return entry

    def _run_explain(self, entry: ChatEntry, prompt: str) -> None:
        entry.on_retry = lambda: (entry.reset(), self._run_explain(entry, prompt))
        entry.on_cancel = lambda: (setattr(entry, "cancelled", True), entry.fail("Stopped."))
        service = getattr(self.bridge, "assistant_service", None)
        if service is None:
            entry.fail("The assistant isn't ready yet. Open Chronicle's main window and try again.")
            return
        from ...assistant.answer_modes import (SOURCE_DOCUMENTS, SOURCE_GENERAL,
                                               SOURCE_TRANSCRIPT)
        from ...assistant.live_qa import LIVE_QA
        from ..window import AssistantQueryThread  # lazy: window.py imports the companion

        thread = AssistantQueryThread(
            assistant_service=service, question=prompt, agent_id=None,
            explicit_scope="current_session", active_session_id=self.session_id,
            selected_session_id=self.session_id, conversation_id=None,
            system_instruction=EXPLAIN_INSTRUCTION, persist=False, use_context=True,
            sources=(SOURCE_TRANSCRIPT, SOURCE_DOCUMENTS, SOURCE_GENERAL),
            model=None,  # Settings > AI > Live answers, else the main model
            stream=True, reasoning_effort=LIVE_QA.get("answer_reasoning_effort"),
            max_tokens=EXPLAIN_MAX_TOKENS, task="live_answer")
        shown = [0]

        def on_delta(so_far):
            if not entry.cancelled:
                entry.append(so_far[shown[0]:])
                shown[0] = len(so_far)

        def on_finished(response):
            if not entry.cancelled:
                entry.finish(response)

        def on_error(message):
            if not entry.cancelled:
                logger.warning("Companion explain failed: %s", message)
                entry.fail("The explanation could not be made. Check your connection and "
                           "Settings → AI, then Retry.")

        thread.delta_signal.connect(on_delta)
        thread.finished_signal.connect(on_finished)
        thread.error_signal.connect(on_error)
        thread.finished.connect(lambda: self._threads.pop(id(thread), None))
        self._threads[id(thread)] = thread
        thread.start()

    def wait_for_answers(self, timeout_ms: int = 5000) -> None:
        """Block until background explanations end (tests and shutdown only)."""
        for thread in list(self._threads.values()):
            thread.wait(timeout_ms)

    # -- sizing -----------------------------------------------------------------

    def eventFilter(self, obj, event):
        if event.type() == QEvent.LayoutRequest and obj is self.current:
            QTimer.singleShot(0, self._fit)
        return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def setMaximumHeight(self, height):  # noqa: N802 - Qt name
        super().setMaximumHeight(height)
        self._fit()

    def _fit(self) -> None:
        """Make the card as tall as its answer, up to the deck's maximum;
        only a longer answer scrolls."""
        entry = self.current
        if entry is None:
            self.scroll.setMinimumHeight(0)
            return
        width = max(120, self.scroll.viewport().width())
        needed = (entry.heightForWidth(width) if entry.hasHeightForWidth()
                  else entry.sizeHint().height())
        chrome = self.height() - self.scroll.height() if self.scroll.height() else 60
        room = max(60, self.maximumHeight() - max(40, chrome))
        self.scroll.setMinimumHeight(min(needed + 2, room))

    # -- browsing ---------------------------------------------------------------

    @property
    def current(self) -> Optional[ChatEntry]:
        return self.entries[self.index] if 0 <= self.index < len(self.entries) else None

    def show_index(self, index: int) -> bool:
        if not self.entries:
            return False
        index = max(0, min(index, len(self.entries) - 1))
        self.index = index
        for i, entry in enumerate(self.entries):
            entry.setVisible(i == index)
        self.scroll.verticalScrollBar().setValue(0)
        self._sync()
        self._fit()
        return True

    def show_entry(self, entry) -> bool:
        if entry not in self.entries:
            return False
        return self.show_index(self.entries.index(entry))

    def previous(self) -> bool:
        if self.index <= 0:
            return False
        return self.show_index(self.index - 1)

    def next(self) -> bool:
        if self.index >= len(self.entries) - 1:
            return False
        return self.show_index(self.index + 1)

    def _sync(self) -> None:
        has = bool(self.entries)
        self.empty.setVisible(not has)
        self.scroll.setVisible(has)
        self.prev_button.setVisible(has)
        self.next_button.setVisible(has)
        self.count.setVisible(has)
        self.prev_button.setEnabled(self.index > 0)
        self.next_button.setEnabled(0 <= self.index < len(self.entries) - 1)
        self.count.setText(f"{self.index + 1}/{len(self.entries)}" if has else "")
