"""Settings > Privacy page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from .. import theme
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QVBoxLayout
from .common import (
    MUTED, CREAM, PixelToggle, _label, _centered_button, _SettingCard,
)


class PrivacyPageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_privacy(self, layout) -> str:
        """BU197: remembered voices. Off by default; everything stays on this computer."""
        from ...diarization import voiceprints

        w = self._window
        self._voice_store = voiceprints.VoiceStore()
        toggle = PixelToggle(self.draft._get_preference(voiceprints.ENABLED_PREF, False))
        toggle.toggled.connect(lambda on: self.draft._set_preference(voiceprints.ENABLED_PREF, on))
        layout.addWidget(_SettingCard(
            "Remember voices",
            "Recognise people you have named before and suggest their name in new sessions "
            "(you confirm each one). Voice data stays on this computer and is never uploaded. "
            "Turning this off keeps what is stored until you forget it below.",
            toggle))

        self.voice_strictness_combo = self._combo(180)
        self.voice_strictness_combo.addItem("Normal", "normal")
        self.voice_strictness_combo.addItem("Strict", "strict")
        saved = self.draft._get_preference(voiceprints.STRICTNESS_PREF, voiceprints.DEFAULT_STRICTNESS)
        self.voice_strictness_combo.setCurrentIndex(max(0, self.voice_strictness_combo.findData(saved)))
        self.voice_strictness_combo.currentIndexChanged.connect(
            lambda _i: self.draft._set_preference(voiceprints.STRICTNESS_PREF,
                                         self.voice_strictness_combo.currentData()))
        layout.addWidget(_SettingCard(
            "Match strictness",
            "Normal suggests names more often. Strict suggests only when the voice is a very "
            "close match, so you see fewer wrong suggestions.",
            self.voice_strictness_combo))

        self.voices_card = _SettingCard(
            "Remembered voices",
            "People Chronicle can recognise. Forget a person to remove their voice data.")
        self.forget_all_voices_button = _centered_button("Forget all voices", 160)
        self.forget_all_voices_button.clicked.connect(self._forget_all_voices)
        self.voices_card.body.addWidget(self.forget_all_voices_button)
        self.voices_rows = QVBoxLayout()
        self.voices_rows.setSpacing(theme.px('sm', 6))
        self.voices_card.body.addLayout(self.voices_rows)
        layout.addWidget(self.voices_card)
        self._refresh_voices()
        return "Control the voice data Chronicle keeps about the people you name."

    def _refresh_voices(self) -> None:
        while self.voices_rows.count():
            item = self.voices_rows.takeAt(0)
            if item.layout():
                while item.layout().count():
                    child = item.layout().takeAt(0).widget()
                    if child:
                        child.deleteLater()
            elif item.widget():
                item.widget().deleteLater()
        people = self._voice_store.people()
        self.forget_all_voices_button.setEnabled(bool(people))
        if not people:
            self.voices_rows.addWidget(_label("No voices are remembered yet. Name a speaker "
                                              "while this is on and it will appear here.", MUTED, 9.5, wrap=True))
        for name, count in people:
            row = QHBoxLayout()
            row.addWidget(_label(name, CREAM, 10.5), 1)
            row.addWidget(_label(f"{count} session{'s' if count != 1 else ''}", MUTED, 9.5))
            button = _centered_button("Forget", 90)
            button.setAccessibleName(f"Forget the voice of {name}")
            button.clicked.connect(lambda _=False, n=name: self._forget_voice(n))
            row.addWidget(button)
            self.voices_rows.addLayout(row)

    def _forget_voice(self, name: str) -> None:
        answer = QMessageBox.question(
            self, "Forget voice", f"Forget the voice of {name}? Chronicle will stop suggesting "
            "this name. Names already saved in your sessions stay. This cannot be undone.")
        if answer == QMessageBox.Yes:
            self._voice_store.forget(name)
            self._refresh_voices()

    def _forget_all_voices(self) -> None:
        answer = QMessageBox.question(
            self, "Forget all voices", "Forget every remembered voice? Chronicle will stop "
            "suggesting names. Names already saved in your sessions stay. This cannot be undone.")
        if answer == QMessageBox.Yes:
            self._voice_store.forget_all()
            self._refresh_voices()
