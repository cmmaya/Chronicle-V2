"""Settings > Audio page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QSlider
from .common import (
    MUTED, _SLIDER_QSS, _label, _value_chip, _SettingCard,
)
from .transcription import interface_text, _TranscriptionCard, _ProcessingModeCard


class AudioPageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_audio(self, layout) -> str:
        self.live_toggle = self._action_toggle(self._window.live_transcription_action, "enable_live_transcription")
        layout.addWidget(_SettingCard(
            interface_text("Live transcription"),
            interface_text("Transcribe audio chunks while the session is recording."),
            self.live_toggle))
        engine_card = _TranscriptionCard(self._window, draft=self.draft)
        self.transcription_language = engine_card.language
        layout.addWidget(engine_card)
        layout.addWidget(_ProcessingModeCard(self._window, engine_card, draft=self.draft))

        w = self._window
        self.threshold_slider = QSlider(Qt.Horizontal)
        self.threshold_slider.setRange(5, 100)
        self.threshold_slider.setValue(w._vad_threshold)
        self.threshold_slider.setStyleSheet(_SLIDER_QSS)
        self.threshold_chip = _value_chip(f"{w._vad_threshold}%")
        card = _SettingCard(
            "Speech threshold",
            "Share of audio frames that must contain speech for a chunk to be "
            "kept. Lower values catch shorter utterances.",
            self.threshold_chip)
        card.body.addWidget(self.threshold_slider)
        card.body.addLayout(self._scale("5% sensitive", "100% strict"))
        layout.addWidget(card)

        self.agg_slider = QSlider(Qt.Horizontal)
        self.agg_slider.setRange(0, 3)
        self.agg_slider.setPageStep(1)
        self.agg_slider.setValue(w._vad_aggressiveness)
        self.agg_slider.setStyleSheet(_SLIDER_QSS)
        self.agg_chip = _value_chip(f"Mode {w._vad_aggressiveness}")
        card = _SettingCard(
            "Aggressiveness",
            "How hard the voice detector filters noise. Use higher modes in "
            "noisy rooms.",
            self.agg_chip)
        card.body.addWidget(self.agg_slider)
        card.body.addLayout(self._scale("0 least filtering", "3 most"))
        layout.addWidget(card)

        self.draft._get_preference("vad_threshold", self.threshold_slider.value())
        self.draft._get_preference("vad_aggressiveness", self.agg_slider.value())
        self.threshold_slider.valueChanged.connect(self._on_vad_changed)
        self.agg_slider.valueChanged.connect(self._on_vad_changed)
        from ...audio.playback import SPEED_HELP, SPEED_PREFERENCE
        from ..workspace.playback import fill_speeds

        speed = QComboBox()
        fill_speeds(speed, self.draft._get_preference(SPEED_PREFERENCE, 1.0))
        speed.currentIndexChanged.connect(
            lambda: self.draft._set_preference(SPEED_PREFERENCE, speed.currentData()))
        layout.addWidget(_SettingCard("Playback speed", SPEED_HELP, speed))
        return "Choose how Chronicle records, transcribes and plays audio."

    @staticmethod
    def _scale(left: str, right: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(_label(left, MUTED, 8.5))
        row.addStretch(1)
        row.addWidget(_label(right, MUTED, 8.5))
        return row

    def _on_vad_changed(self, _value=None):
        self.threshold_chip.setText(f"{self.threshold_slider.value()}%")
        self.agg_chip.setText(f"Mode {self.agg_slider.value()}")
        self.draft._update_preferences({
            "vad_threshold": self.threshold_slider.value(),
            "vad_aggressiveness": self.agg_slider.value(),
        })
