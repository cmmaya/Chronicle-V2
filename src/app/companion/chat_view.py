"""Companion Chat view - placeholder until BU227.

The public API below is the contract BU225 (transcript) and the shell code
against; BU227 fills it in without changing the signatures:

- ``ask(text)``: a question typed in the shell's "Ask anything" box.
- ``explain(quote, context_records)``: "Explain" on text selected in the
  transcript; ``context_records`` are the ``TranscriptRecord``s around it.
- ``post_auto_answer(question, time_label) -> ChatEntry``: a spoken question
  the detector answers on its own; the caller streams into the entry.
- ``ChatEntry.append(delta)``, ``.finish(response)``, ``.fail(message)``.
- ``unread_changed(int)``: entries the user has not seen (inherited signal).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout

from .views import CompanionView, placeholder_label


class ChatEntry:
    """One question and its answer as it streams in.

    The placeholder only keeps the text; BU227 renders it."""

    def __init__(self, question: str, time_label: str = ""):
        self.question = question
        self.time_label = time_label
        self.text = ""
        self.response = None
        self.error = None
        self.done = False

    def append(self, delta: str) -> None:
        """Add streamed answer text."""
        self.text += delta or ""

    def finish(self, response) -> None:
        """The answer is complete; ``response`` is the assistant's AnswerResponse."""
        self.response = response
        self.done = True

    def fail(self, message: str) -> None:
        """The answer could not be made; ``message`` is plain language."""
        self.error = message
        self.done = True


class ChatView(CompanionView):
    name = "chat"
    title = "Chat"
    icon = "chat"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries: list = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.hint = placeholder_label("Ask anything about this session from the box below.")
        layout.addWidget(self.hint, 0, Qt.AlignTop)
        self.last_question = QLabel()
        self.last_question.setWordWrap(True)
        self.last_question.setObjectName("CompanionChatQuestion")
        self.last_question.setStyleSheet(
            "QLabel#CompanionChatQuestion { color: #FFF0BF; background: transparent; border: none;"
            " font-family: 'Courier New'; font-size: 14px; font-weight: 700; }")
        self.last_question.hide()
        layout.addWidget(self.last_question, 0, Qt.AlignTop)
        layout.addStretch(1)

    def ask(self, text: str) -> ChatEntry:
        entry = self._add(ChatEntry(text))
        self.last_question.setText(f"> {text}")
        self.last_question.show()
        self.hint.setText("Answers arrive here in a coming update.")
        return entry

    def explain(self, quote: str, context_records=()) -> ChatEntry:
        return self._add(ChatEntry(f"Explain: {quote}"))

    def post_auto_answer(self, question: str, time_label: str = "") -> ChatEntry:
        return self._add(ChatEntry(question, time_label))

    def clear(self):
        super().clear()
        self.entries = []
        self.last_question.hide()
        self.hint.setText("Ask anything about this session from the box below.")

    def _add(self, entry: ChatEntry) -> ChatEntry:
        self.entries.append(entry)
        return entry


VIEW_CLASS = ChatView
