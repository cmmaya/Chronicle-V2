"""Companion Notes view - placeholder until BU226 (Enhance notes)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout

from .views import CompanionView, placeholder_label


class NotesView(CompanionView):
    name = "notes"
    title = "Notes"
    icon = "notes"

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(placeholder_label("Your notes for this session will appear here."),
                         0, Qt.AlignTop)
        layout.addStretch(1)


VIEW_CLASS = NotesView
