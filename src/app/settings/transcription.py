"""Settings > Transcription cards, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
import os
import threading
from PySide6.QtCore import (
    QCoreApplication, QSignalBlocker, Qt, Signal, Slot,
)
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QLineEdit, QRadioButton, QSpinBox, QVBoxLayout, QWidget,
)
from ... import paths
from ...transcription.engines import LANGUAGES
from .common import (
    MUTED, CREAM, PixelToggle, _label, _centered_button, _SettingCard,
)

# Looked up on settings_dialog.py at each use, so patches of src.app.settings_dialog.<name> apply (BU273).
from . import SettingsName
on_battery = SettingsName("on_battery")


# Models and approximate USD per audio hour. Providers can change their rates.
TRANSCRIPTION_SERVICES = {
    "groq": ("Groq", (("whisper-large-v3-turbo", "$0.04"), ("whisper-large-v3", "$0.11"))),
    "openai": ("OpenAI", (("gpt-4o-transcribe", "$0.36"), ("gpt-4o-mini-transcribe", "$0.18"),
                         ("whisper-1", "$0.36"))),
    "deepgram": ("Deepgram", (("nova-3", "$0.26–$0.35"),)),
}


def interface_text(source):
    return QCoreApplication.translate("Chronicle", source)


def fill_language_combo(combo, first, default=None, *, names=False):
    combo.addItem(interface_text(first), default)
    for code, name in LANGUAGES.items():
        combo.addItem(interface_text(name), name if names else code)


class _TranscriptionCard(_SettingCard):
    _operation_done = Signal(str)

    def __init__(self, window, *, draft=None):
        self._draft = draft if draft is not None else window
        super().__init__("Transcription engine",
                         "Choose where live transcription runs. Changes apply the next time you start recording a session.")
        self._window = window
        saved = self._draft._get_preference("transcription_engine", "parakeet")
        self.local = QRadioButton("On this computer (private, uses more memory)")
        self.cloud = QRadioButton("Cloud service (uses less memory)")
        group = QButtonGroup(self)
        group.addButton(self.local)
        group.addButton(self.cloud)
        self.body.addWidget(self.local)
        self.body.addWidget(self.cloud)

        self.details = QWidget(self)
        details = QVBoxLayout(self.details)
        details.setContentsMargins(0, 0, 0, 0)
        self.provider = QComboBox()
        for name, (label, _models) in TRANSCRIPTION_SERVICES.items():
            self.provider.addItem(label, name)
        provider = saved if saved in TRANSCRIPTION_SERVICES else self._draft._get_preference(
            "transcription_cloud_provider", "groq")
        self.provider.setCurrentIndex(max(self.provider.findData(provider), 0))
        self.model = QComboBox()
        self.language = QComboBox()
        fill_language_combo(self.language, "Auto-detect")
        self.language.setMinimumContentsLength(10)
        self.language.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.language.setCurrentIndex(max(self.language.findData(
            self._draft._get_preference("transcription_language")), 0))
        for label, widget in (("Provider", self.provider), ("Speech recognition model", self.model)):
            caption = _label(label, CREAM, 9.5)
            widget.setAccessibleName(label)
            details.addWidget(caption)
            details.addWidget(widget)
        self.notice = _label("", MUTED, 9.5, wrap=True)
        details.addWidget(self.notice)

        self.key = QLineEdit(placeholderText="Enter a transcription API key")
        self.key.setAccessibleName("Transcription API key")
        self.key.setEchoMode(QLineEdit.Password)
        details.addWidget(_label("API keys are stored in your system credential store.", MUTED, 9.5, wrap=True))
        details.addWidget(self.key)
        actions = QHBoxLayout()
        self.save_key = _centered_button("Save key", 96)
        self.remove_key = _centered_button("Remove key", 107)
        actions.addWidget(self.save_key)
        actions.addWidget(self.remove_key)
        actions.addStretch(1)
        details.addLayout(actions)

        self.battery = QCheckBox("Use cloud only when on battery")
        self.battery.setToolTip("On external power, live transcription starts on this computer.")
        self.battery.setChecked(self._draft._get_preference("transcription_battery_only", False))
        self.battery.setVisible(on_battery() is not None)
        details.addWidget(self.battery)
        self.body.addWidget(self.details)
        self.body.addWidget(_SettingCard("Transcription language",
                                        "Hint for cloud transcription. Parakeet detects the spoken language.",
                                        self.language))
        self.test = _centered_button("Test", 84)
        self.body.addWidget(self.test, alignment=Qt.AlignLeft)
        self.test_hint = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.test_hint)
        self.result = _label("", MUTED, 9.5, wrap=True)
        self.result.setTextFormat(Qt.PlainText)
        self.body.addWidget(self.result)

        self.cloud.setChecked(saved in TRANSCRIPTION_SERVICES)
        self.local.setChecked(not self.cloud.isChecked())
        self._load_models()
        self._refresh()
        self.cloud.toggled.connect(self._selection_changed)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        self.model.currentIndexChanged.connect(self._selection_changed)
        self.language.currentIndexChanged.connect(self._selection_changed)
        self.battery.toggled.connect(self._selection_changed)
        self.save_key.clicked.connect(lambda: self._run_operation("save"))
        self.remove_key.clicked.connect(lambda: self._run_operation("remove"))
        self.test.clicked.connect(lambda: self._run_operation("test"))
        self._operation_done.connect(self._show_result, Qt.QueuedConnection)

    def _load_models(self):
        provider = self.provider.currentData()
        saved = (self._draft._get_preference("transcription_models", {}) or {}).get(provider)
        if saved is None and provider == self._draft._get_preference("transcription_engine"):
            saved = self._draft._get_preference("transcription_model")
        self.model.blockSignals(True)
        self.model.clear()
        for model, cost in TRANSCRIPTION_SERVICES[provider][1]:
            self.model.addItem(model, cost)
        self.model.setCurrentIndex(max(self.model.findText(saved or ""), 0))
        self.model.blockSignals(False)

    def _provider_changed(self):
        self.key.clear()
        self._load_models()
        self._selection_changed()

    def _selection_changed(self):
        provider = self.provider.currentData()
        model = self.model.currentText()
        models = dict(self._draft._get_preference("transcription_models", {}) or {})
        models[provider] = model
        self._draft._update_preferences({
            "transcription_engine": provider if self.cloud.isChecked() else "parakeet",
            "transcription_cloud_provider": provider,
            "transcription_model": model if self.cloud.isChecked() else None,
            "transcription_models": models,
            "transcription_language": self.language.currentData(),
            "transcription_battery_only": self.battery.isChecked(),
        })
        self.result.clear()
        self._refresh()

    def _refresh(self):
        cloud = self.cloud.isChecked()
        label = self.provider.currentText()
        self.details.setVisible(cloud)
        self.notice.setText(
            f"Only audio is sent to {label} for live transcription. "
            f"Estimated cost: {self.model.currentData()} USD per hour of audio. "
            "Chronicle fills gaps on this computer after recording. Check your provider’s current rates."
        )
        self.test_hint.setText(
            f"Test sends a short built-in English sample to {label} using your saved key, even on external power."
            if cloud else "Test runs a short built-in sample on this computer with Parakeet. "
                          "Parakeet detects the language automatically."
        )

    def _run_operation(self, operation):
        provider = self.provider.currentData()
        cloud = self.cloud.isChecked()
        key = self.key.text().strip()
        if operation == "save" and not key:
            self.result.setText("Enter a transcription API key, then click Save key.")
            return
        if operation == "test" and cloud and key:
            self.result.setText("Save the entered key or clear the field to test the saved key.")
            return
        preferences = {
            "transcription_engine": provider if cloud else "parakeet",
            "transcription_model": self.model.currentText(),
        }
        for widget in (self.local, self.cloud, self.details, self.test):
            widget.setEnabled(False)
        self.result.setText("Transcribing sample…" if operation == "test" else "Updating API key…")

        def work():
            message = _transcription_operation(operation, preferences, provider, key)
            try:
                self._operation_done.emit(message)
            except RuntimeError:
                pass  # Settings was closed while the operation was running.

        threading.Thread(target=work, name="transcription-settings", daemon=True).start()

    def _show_result(self, message):
        for widget in (self.local, self.cloud, self.details, self.test):
            widget.setEnabled(True)
        if message in ("API key saved.", "API key removed."):
            self.key.clear()
        self.result.setText(message)


class _HardwareCard(_SettingCard):
    def __init__(self):
        self.check_button = _centered_button("Check my computer again", 210)
        super().__init__("Recommended setup", "Suggests a processing mode based on your computer.",
                         self.check_button)
        self.result = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.result)
        self.check_button.clicked.connect(self._check)

    def _check(self):
        from ..setup_wizard import HardwareCheck

        self.check_button.setEnabled(False)
        self.result.setText("Checking your computer…")
        HardwareCheck.start(self._show_recommendation)

    @Slot(object)
    def _show_recommendation(self, recommendation):
        self.result.setText(f"{recommendation.reason} You can change your default under Processing mode.")
        self.check_button.setEnabled(True)


class _ProcessingModeCard(_SettingCard):
    """Default processing mode and when Light sessions are transcribed (BU180).

    Live and Live (cloud) follow the Transcription engine card, so the two
    never disagree: picking one here flips that card's choice and back.
    """

    def __init__(self, window, transcription_card=None, *, draft=None):
        self._draft = draft if draft is not None else window
        from .. import session_manager as sm

        self.mode = QComboBox()
        super().__init__("Processing mode",
                         "The mode new sessions start in. You can change it for one session in the start pop-up.",
                         self.mode)
        self._window = window
        self._sm = sm
        self._engine_card = transcription_card
        self.mode.setAccessibleName("Default processing mode")
        for mode, (label, explanation) in sm.PROCESSING_MODES.items():
            self.mode.addItem(label, mode)
            self.mode.setItemData(self.mode.count() - 1, explanation, Qt.ToolTipRole)
        prefs = {key: self._draft._get_preference(key) for key in (
            sm.PROCESSING_MODE_PREFERENCE, "transcription_engine")}
        self.mode.setCurrentIndex(max(self.mode.findData(sm.default_processing_mode(prefs)), 0))
        self.explanation = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.explanation)

        self.trigger = QComboBox()
        self.trigger.setAccessibleName("Transcribe Light sessions")
        for key, label in sm.LIGHT_TRIGGERS.items():
            self.trigger.addItem(label, key)
        self.trigger.setCurrentIndex(max(self.trigger.findData(
            self._draft._get_preference(sm.LIGHT_TRIGGER_PREFERENCE, sm.LIGHT_AFTER_MEETING)), 0))
        self.body.addWidget(_label("Transcribe Light sessions", CREAM, 9.5))
        self.body.addWidget(self.trigger)
        self.idle_minutes = QSpinBox()
        self.idle_minutes.setAccessibleName("Idle minutes before transcribing")
        self.idle_minutes.setRange(1, 240)
        self.idle_minutes.setSuffix(" min idle")
        self.idle_minutes.setValue(int(self._draft._get_preference(
            sm.LIGHT_IDLE_MINUTES_PREFERENCE, sm.DEFAULT_LIGHT_IDLE_MINUTES) or sm.DEFAULT_LIGHT_IDLE_MINUTES))
        self.body.addWidget(self.idle_minutes)
        self.trigger_hint = _label("", MUTED, 9.5, wrap=True)
        self.body.addWidget(self.trigger_hint)
        self._refresh()

        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.trigger.currentIndexChanged.connect(self._trigger_changed)
        self.idle_minutes.valueChanged.connect(
            lambda value: self._draft._set_preference(sm.LIGHT_IDLE_MINUTES_PREFERENCE, value))
        if transcription_card is not None:
            transcription_card.cloud.toggled.connect(self._engine_changed)

    def _mode_changed(self):
        sm, mode = self._sm, self.mode.currentData()
        self._draft._set_preference(
            sm.PROCESSING_MODE_PREFERENCE, sm.PROCESSING_LIGHT if mode == sm.PROCESSING_LIGHT else sm.PROCESSING_LIVE)
        if mode != sm.PROCESSING_LIGHT and self._engine_card is not None:
            cloud = mode == sm.PROCESSING_LIVE_CLOUD
            (self._engine_card.cloud if cloud else self._engine_card.local).setChecked(True)
        self._refresh()

    def _engine_changed(self, cloud):
        sm = self._sm
        if self.mode.currentData() == sm.PROCESSING_LIGHT:
            return
        with QSignalBlocker(self.mode):
            self.mode.setCurrentIndex(self.mode.findData(sm.PROCESSING_LIVE_CLOUD if cloud else sm.PROCESSING_LIVE))
        self._refresh()

    def _trigger_changed(self):
        self._draft._set_preference(self._sm.LIGHT_TRIGGER_PREFERENCE, self.trigger.currentData())
        self._refresh()

    def _refresh(self):
        sm = self._sm
        self.explanation.setText(sm.PROCESSING_MODES[self.mode.currentData()][1])
        trigger = self.trigger.currentData()
        self.idle_minutes.setVisible(trigger == sm.LIGHT_IDLE)
        self.trigger_hint.setText({
            sm.LIGHT_AFTER_MEETING: "Transcription starts as soon as you stop recording.",
            sm.LIGHT_PLUGGED_IN: "Waits until the laptop runs on external power. Desktops start right away.",
            sm.LIGHT_IDLE: "Waits until you have not used the computer for this long (low CPU use on macOS and Linux).",
        }[trigger])


class _BackgroundWorkCard(_SettingCard):
    """CPU and memory limits while Chronicle works (BU182)."""

    def __init__(self, window, *, draft=None):
        self._draft = draft if draft is not None else window
        super().__init__("Background work",
                         "Keep Chronicle light so your meeting app and other programs stay smooth.")
        self._window = window
        cores = max(os.cpu_count() or 1, 1)
        self.threads = QComboBox()
        self.threads.addItem("Auto", "auto")
        for count in range(1, cores + 1):
            self.threads.addItem(str(count), count)
        self._row("CPU threads for transcription", self.threads,
                  "Auto leaves cores free for the meeting. Fewer threads are gentler but slower. Applies the next time the speech model loads.",
                  "transcription_threads", "auto")
        self.priority = PixelToggle(bool(self._draft._get_preference("lower_priority_during_meetings", True)))
        self.priority.setAccessibleName("Lower priority during meetings")
        self._toggle_row("Lower priority during meetings", self.priority,
                         "While recording, Chronicle asks the system to favour your meeting app.",
                         "lower_priority_during_meetings")
        self.idle = QComboBox()
        for key, label in (("1", "1 minute"), ("5", "5 minutes"), ("15", "15 minutes"), ("never", "Never")):
            self.idle.addItem(label, key)
        self._row("Unload speech model after idle", self.idle,
                  "Frees about 1-3 GB of memory when nothing is recording or transcribing. It reloads when needed.",
                  "model_idle_unload_minutes", "5")
        self.compact = QComboBox()
        self.compact.addItem("Auto", "auto")
        self.compact.addItem("Off", "off")
        self._row("Use compact model when accurate on this CPU", self.compact,
                  "Auto tests the smaller model on this computer once and uses it only if its transcripts match the full model.",
                  "compact_model", "auto")
        self._add_gpu_row(window)
        self.readout = PixelToggle(bool(self._draft._get_preference("show_performance_readout", False)))
        self.readout.setAccessibleName("Show performance readout")
        self._toggle_row("Show memory and CPU in the status bar", self.readout,
                         "A small readout of Chronicle's own memory and processor use.",
                         "show_performance_readout")

    def _add_gpu_row(self, window):
        """Use graphics card: Auto / Off, with what it means on this computer (BU183)."""
        from ...transcription import parakeet

        self.gpu = QComboBox()
        self.gpu.addItem("Auto", "auto")
        self.gpu.addItem("Off", "off")
        self._row("Use graphics card (faster)", self.gpu,
                  "Auto transcribes on a supported graphics card and leaves the CPU free. Applies the next time the speech model loads.",
                  "use_gpu", "auto")
        self.gpu_status = _label(parakeet.gpu_status(self.gpu.currentData()), MUTED, 9.5, wrap=True)
        self.body.addWidget(self.gpu_status)
        self.gpu.currentIndexChanged.connect(
            lambda _=None: self.gpu_status.setText(parakeet.gpu_status(self.gpu.currentData())))

    def _row(self, title, combo, hint, key, default):
        combo.setAccessibleName(title)
        combo.setToolTip(hint)
        value = self._draft._get_preference(key, default)
        combo.setCurrentIndex(max(combo.findData(value if combo.findData(value) >= 0 else str(value)), 0))
        self.body.addWidget(_label(title, CREAM, 9.5))
        self.body.addWidget(combo)
        self.body.addWidget(_label(hint, MUTED, 9.5, wrap=True))
        combo.currentIndexChanged.connect(lambda _=None: self._save(key, combo.currentData()))

    def _toggle_row(self, title, toggle, hint, key):
        row = QHBoxLayout()
        row.addWidget(_label(title, CREAM, 9.5), 1)
        row.addWidget(toggle, 0, Qt.AlignRight)
        self.body.addLayout(row)
        self.body.addWidget(_label(hint, MUTED, 9.5, wrap=True))
        toggle.toggled.connect(lambda enabled: self._save(key, bool(enabled)))

    def _save(self, key, value):
        self._draft._set_preference(key, value)
        if self._draft is self._window:
            self._window.apply_performance_settings()


def _transcription_operation(operation, prefs, provider, key):
    from ... import secrets
    from ...transcription.engines import get_engine

    try:
        if operation == "save":
            secrets.set_transcription_key(provider, key)
            return "API key saved."
        if operation == "remove":
            secrets.delete_transcription_key(provider)
            return "API key removed."

        engine = get_engine(prefs)
        if not engine.is_local and not secrets.get_transcription_key(provider):
            return "Save a transcription API key, then try the sample again."
        sample = paths.resource_dir() / "assets" / "samples" / "test_speech.opus"
        if not sample.exists():
            return "The test sample is not included in this build yet. Record a short session to try the engine."
        try:
            # Decode to PCM so providers that expect a WAV accept the same sample.
            import soundfile

            samples, rate = soundfile.read(sample, dtype="float32")
            transcript = engine.transcribe(samples, rate, language="en")
        finally:
            if not engine.is_local:
                engine.unload()
        return (f"Sample transcript: {secrets.redact(transcript)}" if transcript
                else "No speech was recognized. Try another model and test again.")
    except Exception:
        if operation != "test":
            return "Could not update the key. Unlock your system credential store and try again."
        if prefs.get("transcription_engine") == "parakeet":
            return "Could not transcribe the sample. Check the local speech model setup and try again."
        return "Could not transcribe the sample. Check your API key, model, and connection, then try again."
