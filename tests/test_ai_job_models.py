"""Settings > AI, "4. Model per job": Answer chat, Live answers (answers and
question spotting) and Image context. Only services with a model list
(OpenRouter, Ollama, LM Studio, Custom) allow it; an OpenAI or Anthropic key
runs every job on the main model.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from unittest import mock

import pytest

from src import config
from src.app import settings_dialog as sd
from tests.test_bu186 import _isolated, keyring, dialog  # noqa: F401 - fixtures


def test_three_jobs_are_offered(dialog):
    assert list(dialog.ai_feature_combos) == ["assistant", "live_answer", "vision"]
    assert dialog.ai_advanced.isAncestorOf(dialog.ai_feature_combos["vision"]) is False


def test_openrouter_pickers_name_their_defaults_and_save(dialog):
    combos = dialog.ai_feature_combos
    assert all(c.isEnabled() for c in combos.values())
    assert all(c.itemText(0) == "Default" for c in combos.values())
    model = config.ALLOWED_MODELS[0]
    combos["live_answer"].setCurrentIndex(combos["live_answer"].findData(model))
    combos["vision"].setCurrentIndex(combos["vision"].findData(model))
    assert dialog._window._prefs["ai_task_models"] == {
        "openrouter": {"live_answer": model, "vision": model}}
    assert config.TASK_MODELS["live_answer"] == model
    assert config.TASK_MODELS["live_detector"] == model
    assert config.TASK_MODELS["vision"] == model
    assert config.TASK_MODELS["assistant"] is None
    assert dialog.ai_feature_lock_label.isHidden()


@pytest.mark.parametrize("service", ["anthropic", "openai"])
def test_single_vendor_key_locks_the_pickers(service):
    sd.apply_ai_preferences({
        "ai_provider": service, "ai_models": {service: "main-model"},
        "ai_task_models": {service: {"vision": "other", "assistant": "other"}}})
    assert set(config.TASK_MODELS.values()) == {"main-model"}


def test_locked_service_disables_the_pickers(dialog):
    dialog._ai["ai_task_models"]["anthropic"] = {"vision": "claude-x"}
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dialog.ai_service_combo.setCurrentIndex(dialog.ai_service_combo.findData("anthropic"))
    for combo in dialog.ai_feature_combos.values():
        assert not combo.isEnabled()
        assert combo.count() == 1 and combo.currentData() == ""
    assert not dialog.ai_feature_lock_label.isHidden()
    assert "main model" in dialog.ai_feature_lock_label.text()


def test_local_service_allows_its_own_list():
    assert sd.ai_allows_feature_models("ollama")
    assert sd.ai_allows_feature_models("lmstudio")
    assert sd.ai_allows_feature_models("custom")
    assert not sd.ai_allows_feature_models("anthropic")


# --- answer modes follow the same lock ---------------------------------------

def test_mode_model_ignored_on_single_vendor_service(monkeypatch):
    from src.assistant import answer_modes as am
    mode = am.AnswerMode("m", "Mine", "Be brief.", list(am.SOURCES), model="openai/gpt-5")
    monkeypatch.setattr(config, "_ai_provider", "openrouter")
    assert am.build_instructions(mode)["model"] == "openai/gpt-5"
    monkeypatch.setattr(config, "_ai_provider", "anthropic")
    assert am.build_instructions(mode)["model"] is None


def test_mode_model_picker_follows_the_service(dialog):
    card = dialog.answer_modes_card
    assert card.model_combo.isEnabled()
    assert card.model_combo.count() == 1 + len(config.ALLOWED_MODELS)
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dialog.ai_service_combo.setCurrentIndex(dialog.ai_service_combo.findData("anthropic"))
    assert not card.model_combo.isEnabled()
    assert card.model_combo.count() == 1 and card.model_combo.currentData() is None
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dialog.ai_service_combo.setCurrentIndex(dialog.ai_service_combo.findData("ollama"))
    dialog._on_ai_tested("ollama", True, "Connected.", ["llama3.2", "qwen3"])
    assert card.model_combo.isEnabled()
    assert [card.model_combo.itemData(i) for i in range(card.model_combo.count())] \
        == [None, "llama3.2", "qwen3"]
