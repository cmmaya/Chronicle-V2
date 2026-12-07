"""Companion Transcript view - placeholder until BU225.

Lists the session's transcript as plain lines so the plumbing shows; BU225
replaces it with bubbles, "Explain" on selected text and auto-answers.
"""
from PySide6.QtWidgets import QPlainTextEdit, QVBoxLayout

from .views import CompanionView


class TranscriptView(CompanionView):
    name = "transcript"
    title = "Transcript"
    icon = "transcript"

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.document().setDocumentMargin(0)
        self.text.setObjectName("CompanionTranscriptText")
        self.text.setPlaceholderText("The transcript appears here as people speak.")
        self.text.setStyleSheet(
            "QPlainTextEdit#CompanionTranscriptText { background: transparent; border: none;"
            " color: #FFF0BF; font-family: 'Courier New'; font-size: 14px; padding: 0px; }")
        layout.addWidget(self.text)

    def attach(self, bridge, shell):
        super().attach(bridge, shell)
        bridge.transcript_record.connect(self._on_record)

    def set_session(self, session_id):
        super().set_session(session_id)
        self.text.setPlainText("\n".join(r.display_text for r in self.bridge.transcript_records()))

    def clear(self):
        super().clear()
        self.text.clear()

    def _on_record(self, record, _index):
        if self.session_id is not None:
            self.text.appendPlainText(record.display_text)


VIEW_CLASS = TranscriptView
