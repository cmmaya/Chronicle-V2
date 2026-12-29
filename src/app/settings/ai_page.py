"""Settings > AI page, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from .. import theme
import os
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget,
)
from ... import config
from ...config import ALLOWED_MODELS, get_selected_model
from ..pixel_theme import asset_path
from .common import (
    MUTED, GOLD, CREAM, _settings_threads, _label, _centered_button, _value_chip, _SettingCard,
)
from .ai_service import (
    AI_SERVICES, AI_SERVICE_LABELS, AI_SERVICE_HINTS, LOCAL_AI_SERVICES, AI_FEATURES, AI_TEMPERATURES, ai_uses_key, ai_uses_url, ai_is_offline, ai_allows_feature_models, AiConnectionThread,
)
from .answer_modes import _AnswerModesCard


class AiPageMixin:
    """Mixed into SettingsDialog; uses its widgets and state."""

    def _build_ai(self, layout) -> str:
        from ... import secrets
        self._secrets = secrets
        self._ai = {
            "ai_provider": self.draft._get_preference("ai_provider", config.get_ai_provider()),
            "ai_base_urls": dict(self.draft._get_preference("ai_base_urls", {}) or {}),
            "ai_models": dict(self.draft._get_preference("ai_models", {}) or {}),
            "ai_task_models": {k: dict(v) for k, v in (self.draft._get_preference("ai_task_models", {}) or {}).items()},
            "ai_temperature": self.draft._get_preference("ai_temperature", None),
            "assistant_custom_instructions": self.draft._get_preference("assistant_custom_instructions", "") or "",
        }
        self._ai_model_lists = {"openrouter": list(ALLOWED_MODELS)}
        self._ai_thread = None
        self._ai_request = None
        self._ai_filling = False

        # Step 1: the service.
        self.ai_offline_badge = _value_chip("OFFLINE")
        self.ai_offline_badge.setToolTip("Every AI feature runs on this computer; nothing is sent online.")
        card = _SettingCard("AI service",
                            "Which service writes summaries and answers questions.",
                            self.ai_offline_badge)
        self.ai_service_combo = self._combo()
        for name in AI_SERVICES:
            self.ai_service_combo.addItem(AI_SERVICE_LABELS[name], name)
        self.ai_service_combo.setCurrentIndex(
            max(0, self.ai_service_combo.findData(self._ai["ai_provider"])))
        card.body.addWidget(self.ai_service_combo)
        self.ai_hint_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.ai_hint_label)
        layout.addWidget(card)

        # Step 2: key or URL, and a connection test.
        card = _SettingCard("Connection",
                            "Keys are stored in the system credential store, never in a "
                            "file. Save key and Remove key take effect immediately.")
        self.ai_url_label = _label("Server address", CREAM, 10)
        self.ai_url_input = QLineEdit()
        self.ai_url_input.setToolTip("Where the model server listens. Leave empty for the usual address.")
        card.body.addWidget(self.ai_url_label)
        card.body.addWidget(self.ai_url_input)
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.Password)
        card.body.addWidget(self.key_input)
        self.key_current_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.key_current_label)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.key_test_button = _centered_button("Test connection", 150)
        self.key_save_button = _centered_button("Save key", 110)
        self.key_remove_button = _centered_button("Remove key", 120)
        for button in (self.key_test_button, self.key_save_button, self.key_remove_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        card.body.addLayout(buttons)
        self.key_result_label = _label("", GOLD, 10, wrap=True)
        card.body.addWidget(self.key_result_label)
        layout.addWidget(card)

        # Step 3: the model.
        self.model_combo = self._combo()
        self.ai_refresh_button = _centered_button("Refresh list", 120)
        self.ai_refresh_button.setToolTip("Ask the service which models it offers.")
        card = _SettingCard("Model",
                            "Used by every AI feature unless you choose one per feature "
                            "under Advanced. Kept across restarts.",
                            self.ai_refresh_button)
        card.body.addWidget(self.model_combo)
        layout.addWidget(card)

        # Step 4: a model per job (services with a model list only).
        card = _SettingCard("4. Model per job",
                            "Give a job its own model, e.g. a cheaper one for images.")
        self.ai_feature_lock_label = _label("", MUTED, 9.5, wrap=True)
        card.body.addWidget(self.ai_feature_lock_label)
        self.ai_feature_combos = {}
        for task, title, detail in AI_FEATURES:
            line = QHBoxLayout()
            text = QVBoxLayout()
            text.setSpacing(theme.px('xs', 2))
            text.addWidget(_label(title, CREAM, 10))
            text.addWidget(_label(detail, MUTED, 9, wrap=True))
            line.addLayout(text, 1)
            combo = self._combo(240)
            combo.currentIndexChanged.connect(lambda _i, t=task: self._on_ai_feature_model_changed(t))
            self.ai_feature_combos[task] = combo
            line.addWidget(combo)
            card.body.addLayout(line)
        layout.addWidget(card)
        layout.addWidget(self._build_companion_auto_answer_card())  # BU225

        self.answer_modes_card = _AnswerModesCard(self._window, draft=self.draft)  # BU228
        layout.addWidget(self.answer_modes_card)

        # Advanced, folded away.
        self.ai_advanced_button = _centered_button("Show advanced", 150)
        self.ai_advanced_button.setCheckable(True)
        row = QHBoxLayout()
        row.addWidget(self.ai_advanced_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.ai_advanced = QWidget()
        advanced = QVBoxLayout(self.ai_advanced)
        advanced.setContentsMargins(0, 0, 0, 0)
        advanced.setSpacing(theme.px('sm', 10))
        self.ai_temperature_combo = self._combo(200)
        for value, text in AI_TEMPERATURES:
            self.ai_temperature_combo.addItem(text, value)
        saved = self._ai["ai_temperature"]
        index = next((i for i, (v, _t) in enumerate(AI_TEMPERATURES)
                      if v is not None and isinstance(saved, (int, float)) and abs(v - saved) < 1e-6), 0)
        self.ai_temperature_combo.setCurrentIndex(index)
        self.ai_temperature_combo.currentIndexChanged.connect(self._on_ai_temperature_changed)
        advanced.addWidget(_SettingCard(
            "Temperature",
            "How free the assistant and live answers are to improvise. Lower stays "
            "closer to what was said.",
            self.ai_temperature_combo))
        card = _SettingCard("Assistant instructions",
                            "Added to every assistant question, e.g. 'Answer in Spanish' "
                            "or 'Keep answers short'.")
        self.ai_instructions_input = QPlainTextEdit()
        self.ai_instructions_input.setPlaceholderText("Optional")
        self.ai_instructions_input.setFixedHeight(80)
        self.ai_instructions_input.setPlainText(self._ai["assistant_custom_instructions"])
        card.body.addWidget(self.ai_instructions_input)
        advanced.addWidget(card)
        self.ai_advanced.setVisible(False)
        layout.addWidget(self.ai_advanced)

        self.ai_instructions_input.textChanged.connect(self._save_ai_instructions)
        self.ai_advanced_button.toggled.connect(self._on_ai_advanced_toggled)
        self.ai_service_combo.currentIndexChanged.connect(self._on_ai_service_changed)
        self.ai_url_input.textEdited.connect(self._on_ai_url_edited)
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        self.key_test_button.clicked.connect(self._on_key_test)
        self.key_save_button.clicked.connect(self._on_key_save)
        self.key_remove_button.clicked.connect(self._on_key_remove)
        self.ai_refresh_button.clicked.connect(self._on_key_test)
        self._refresh_ai()
        return "Choose the AI service and models. Local services keep everything offline."

    @staticmethod
    def _combo(min_width: int = 280) -> QComboBox:
        combo = QComboBox()
        combo.setMinimumWidth(min_width)
        chevron = asset_path("icon_chevron_down_dark.svg").replace(chr(92), "/")
        combo.setStyleSheet(
            f"QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 8px;"
            " border: none; margin-right: 10px; }")
        return combo

    def _ai_service(self) -> str:
        return self.ai_service_combo.currentData() or config.DEFAULT_AI_PROVIDER

    def _save_ai(self, key: str):
        """Stage one AI preference without changing the active service."""
        self.draft._update_preferences({key: self._ai[key]})

    def _refresh_ai(self):
        """Show the fields, key, URL, models and badge for the chosen service."""
        name = self._ai_service()
        spec = config.AI_PROVIDERS[name]
        self.ai_hint_label.setText(AI_SERVICE_HINTS[name])
        uses_url = ai_uses_url(name)
        self.ai_url_label.setVisible(uses_url)
        self.ai_url_input.setVisible(uses_url)
        self.ai_url_input.setText(self._ai["ai_base_urls"].get(name, ""))
        self.ai_url_input.setPlaceholderText(spec["base_url"])
        uses_key = ai_uses_key(name)
        for widget in (self.key_input, self.key_current_label, self.key_save_button,
                       self.key_remove_button):
            widget.setVisible(uses_key)
        self.key_input.clear()
        self.key_input.setPlaceholderText(
            {"openrouter": "sk-or-...", "openai": "sk-...", "anthropic": "sk-ant-..."}.get(
                name, "API key (optional)"))
        self.key_result_label.setText("")
        self._refresh_key()
        self._fill_ai_models()
        self._refresh_ai_badge()
        if name in LOCAL_AI_SERVICES and name not in self._ai_model_lists and ai_is_offline(name, self._draft_ai_url(name)):
            self._start_ai_test(quiet=True)

    def _draft_ai_url(self, name):
        spec = config.AI_PROVIDERS[name]
        address = self._ai["ai_base_urls"].get(name, "") if ai_uses_url(name) else ""
        return address or os.getenv(spec.get("url_env", ""), "").strip() or spec["base_url"]

    def _refresh_ai_badge(self):
        name = self._ai_service()
        self.ai_offline_badge.setVisible(ai_is_offline(name, self._draft_ai_url(name)))

    def _refresh_key(self):
        secrets, name = self._secrets, self._ai_service()
        if not ai_uses_key(name):
            return
        source = secrets.provider_key_source(name)
        current = secrets.get_provider_key(name)
        if source == "environment":
            self.key_current_label.setText(
                f"In use: {secrets.mask(current)} (from {secrets.provider_env_var(name)} / .env, "
                "which takes priority over a saved key).")
        elif source == "keyring":
            self.key_current_label.setText(f"Saved: {secrets.mask(current)}")
        elif name == "custom":
            self.key_current_label.setText("No key saved (fine for servers that need none).")
        else:
            self.key_current_label.setText("No API key is set.")
        self.key_remove_button.setEnabled(secrets.has_saved_provider_key(name))

    def _fill_ai_models(self):
        """Fill the main and per-feature model lists for the chosen service."""
        name = self._ai_service()
        models = list(self._ai_model_lists.get(name) or [])
        if name == "openrouter":
            current = self.draft._get_preference("selected_model", get_selected_model())
        else:
            current = self._ai["ai_models"].get(name) or ""
        allowed = ai_allows_feature_models(name)
        chosen = (self._ai["ai_task_models"].get(name) or {}) if allowed else {}
        for model in [current, *chosen.values()]:
            if model and model not in models:
                models.append(model)  # keep a saved model visible before the list loads
        self._ai_filling = True
        try:
            self.model_combo.clear()
            if not current:
                self.model_combo.addItem("Choose a model" if models else "Test the connection to load models", "")
            for model in models:
                self.model_combo.addItem(model, model)
            self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(current)))
            for task, combo in self.ai_feature_combos.items():
                combo.clear()
                combo.addItem("Default", "")
                if allowed:
                    for model in models:
                        combo.addItem(model, model)
                combo.setCurrentIndex(max(0, combo.findData(chosen.get(task, ""))))
                combo.setEnabled(allowed)
        finally:
            self._ai_filling = False
        label = config.AI_PROVIDERS[name]["label"]
        self.ai_feature_lock_label.setText(
            "" if allowed else f"{label} uses the main model for every job. "
            "Choose it under Model.")
        self.ai_feature_lock_label.setVisible(not allowed)
        self.answer_modes_card.set_model_choices(
            models if name != "openrouter" else list(ALLOWED_MODELS), allowed)

    def _on_ai_service_changed(self, _index):
        name = self._ai_service()
        self._ai["ai_provider"] = name
        self._save_ai("ai_provider")
        self._refresh_ai()

    def _on_ai_url_edited(self):
        name, url = self._ai_service(), self.ai_url_input.text().strip()
        if not ai_uses_url(name) or url == self._ai["ai_base_urls"].get(name, ""):
            return
        if url:
            self._ai["ai_base_urls"][name] = url
        else:
            self._ai["ai_base_urls"].pop(name, None)
        self._save_ai("ai_base_urls")
        self._ai_model_lists.pop(name, None)
        self._refresh_ai_badge()

    def _on_model_changed(self, _index):
        if self._ai_filling:
            return
        model_id = self.model_combo.currentData()
        if not model_id:
            return
        name = self._ai_service()
        if name == "openrouter":
            self.draft._set_preference("selected_model", model_id)
            return
        self._ai["ai_models"][name] = model_id
        self._save_ai("ai_models")

    def _on_ai_feature_model_changed(self, task: str):
        if self._ai_filling:
            return
        name = self._ai_service()
        if not ai_allows_feature_models(name):
            return
        model_id = self.ai_feature_combos[task].currentData()
        chosen = self._ai["ai_task_models"].setdefault(name, {})
        if model_id:
            chosen[task] = model_id
        else:
            chosen.pop(task, None)
        self._save_ai("ai_task_models")

    def _on_ai_temperature_changed(self, _index):
        self._ai["ai_temperature"] = self.ai_temperature_combo.currentData()
        self._save_ai("ai_temperature")

    def _save_ai_instructions(self):
        text = self.ai_instructions_input.toPlainText().strip()
        if text != self._ai["assistant_custom_instructions"]:
            self._ai["assistant_custom_instructions"] = text
            self._save_ai("assistant_custom_instructions")

    def _on_ai_advanced_toggled(self, shown: bool):
        self.ai_advanced.setVisible(shown)
        self.ai_advanced_button.setText("Hide advanced" if shown else "Show advanced")

    def _start_ai_test(self, quiet: bool = False):
        """Test the connection or load models from a local server in the background."""
        if self._ai_thread is not None:
            return
        self._on_ai_url_edited()  # a typed-but-unconfirmed URL counts
        name = self._ai_service()
        self.key_test_button.setEnabled(False)
        self.ai_refresh_button.setEnabled(False)
        self.key_result_label.setText("Loading models..." if quiet else "Testing...")
        address = self._draft_ai_url(name)
        self._ai_request = (address, quiet)
        thread = AiConnectionThread(name, self.key_input.text().strip(), address)
        thread.result_signal.connect(self._on_ai_tested)
        _settings_threads.add(thread)
        thread.finished.connect(lambda: _settings_threads.discard(thread))
        thread.finished.connect(thread.deleteLater)
        self._ai_thread = thread  # keep alive while running
        thread.start()

    def _on_key_test(self):
        self._start_ai_test(quiet=False)

    def _on_ai_tested(self, name: str, ok: bool, message: str, models: list):
        request, self._ai_request = self._ai_request, None
        self._ai_thread = None
        self.key_test_button.setEnabled(True)
        self.ai_refresh_button.setEnabled(True)
        if name != self._ai_service() or (request and request[0] != self._draft_ai_url(name)):
            self.key_result_label.clear()
            return
        quiet = request is not None and request[1]
        self.key_result_label.setText(("✓ " if ok else "✗ ") + message)
        if not ok or not models:
            return
        self._ai_model_lists[name] = list(models)
        if (name != "openrouter" and not self._ai["ai_models"].get(name)
                and (not quiet or "ai_provider" in self.draft.changes)):
            # Friendly default: the first model, so the service works at once.
            self._ai["ai_models"][name] = models[0]
            self._save_ai("ai_models")
        self._fill_ai_models()

    def _on_key_save(self):
        secrets, name = self._secrets, self._ai_service()
        key = self.key_input.text().strip()
        if not key:
            self.key_result_label.setText("Type the new key in the field above, then Save key.")
            return
        try:
            secrets.set_provider_key(name, key)
        except Exception as e:  # noqa: BLE001
            self.key_result_label.setText(f"✗ Could not save the key: {secrets.redact(e, key)}")
            return
        self.key_input.clear()
        self.key_result_label.setText("Saved.")
        self._window._on_status_update("API key saved")
        self._refresh_key()

    def _on_key_remove(self):
        name = self._ai_service()
        try:
            self._secrets.clear_provider_key(name)
        except Exception as e:  # noqa: BLE001
            self.key_result_label.setText(f"✗ Could not remove the key: {type(e).__name__}")
            return
        self.key_result_label.setText("Removed.")
        self._window._on_status_update("API key removed")
        self._refresh_key()
