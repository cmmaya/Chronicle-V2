"""Settings > Maintenance and About page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from ...config import APP_VERSION
from .common import (
    CREAM, _label, _centered_button, _SettingCard,
)


class AboutPageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_maintenance(self, layout) -> str:
        action = self._window._reindex_action
        self.reindex_button = _centered_button("Reindex...", 140)
        self.reindex_button.setEnabled(action.isEnabled())
        self.reindex_button.clicked.connect(self._window._on_reindex_all_clicked)
        action.changed.connect(self._sync_reindex)
        layout.addWidget(_SettingCard(
            "Reindex all (RAG)",
            "Rebuild chunks, embeddings and session profiles for every session. "
            "Runs in the background; use it if search results look stale.",
            self.reindex_button))
        self.log_folder_button = _centered_button("Open...", 140)
        self.log_folder_button.clicked.connect(self._window._open_log_folder_action.trigger)
        layout.addWidget(_SettingCard(
            "Log folder",
            "Chronicle writes chronicle.log here. Attach it when reporting a problem.",
            self.log_folder_button))
        return "Recovery tools."

    def _sync_reindex(self):
        self.reindex_button.setEnabled(self._window._reindex_action.isEnabled())

    def _build_about(self, layout) -> str:
        card = _SettingCard(f"CHRONICLE {APP_VERSION}")
        card.body.addWidget(_label(
            "Meeting capture and transcription tool. Captures audio and "
            "screenshots, transcribes locally and writes summaries.",
            CREAM, 10.5, wrap=True))
        layout.addWidget(card)
        return "What this is."
