"""BU186 - Settings > AI: service, key/URL, per-feature models.

No network: HTTP goes through httpx.MockTransport or mocks, the keyring is an
in-memory fake, and preferences never touch the real preferences.json.
"""
import json
import os
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import pytest
from PySide6.QtWidgets import QApplication, QMainWindow

from src import config, secrets
from src.ai import providers
from src.app import settings_dialog as sd
from src.app.window import MainWindow

_app = QApplication.instance() or QApplication([])

KEY = "sk-test-not-a-real-key-1234"


class FakeKeyring:
    def __init__(self):
        self.store = {}
        from keyring.errors import PasswordDeleteError
        self._delete_error = PasswordDeleteError

    def get_password(self, service, user):
        return self.store.get((service, user))

    def set_password(self, service, user, value):
        self.store[(service, user)] = value

    def delete_password(self, service, user):
        if (service, user) not in self.store:
            raise self._delete_error("not found")
        del self.store[(service, user)]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    monkeypatch.setattr(config, "_ai_provider", "openrouter")
    monkeypatch.setattr(config, "_selected_model", config.DEFAULT_MODEL)
    monkeypatch.setattr(config, "TASK_MODELS", {t: None for t in config.AI_TASKS})
    monkeypatch.setattr(config, "AI_BASE_URLS", {})
    monkeypatch.setattr(config, "AI_TEMPERATURE", None)
    monkeypatch.setattr(config, "ASSISTANT_CUSTOM_INSTRUCTIONS", "")
    for var in ("OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CHRONICLE_AI_KEY",
                "OLLAMA_BASE_URL", "LMSTUDIO_BASE_URL", "OPENAI_BASE_URL", "CHRONICLE_AI_BASE_URL",
                "OPENROUTER_API_URL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    keyring = FakeKeyring()
    monkeypatch.setitem(__import__("sys").modules, "keyring", keyring)
    return keyring


@pytest.fixture
def keyring(_isolated):
    return _isolated


# --- keys per service -------------------------------------------------------

def test_openrouter_key_keeps_its_original_entry(keyring):
    keyring.set_password("Chronicle", "openrouter", KEY)  # saved before BU186
    assert secrets.get_provider_key("openrouter") == KEY
    assert providers.provider_api_key("openrouter") == KEY
    assert secrets.provider_key_source("openrouter") == "keyring"


def test_each_service_has_its_own_key(keyring):
    secrets.set_provider_key("openai", "sk-openai-test")
    secrets.set_provider_key("anthropic", "sk-ant-test")
    assert keyring.store[("Chronicle", "openai")] == "sk-openai-test"
    assert secrets.get_provider_key("anthropic") == "sk-ant-test"
    assert secrets.get_provider_key("openrouter") is None
    assert providers.get_provider("openai").api_key == "sk-openai-test"
    secrets.clear_provider_key("openai")
    secrets.clear_provider_key("openai")  # twice is not an error
    assert secrets.get_provider_key("openai") is None


def test_environment_key_wins(keyring, monkeypatch):
    secrets.set_provider_key("openai", "from-keyring")
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    assert secrets.get_provider_key("openai") == "from-env"
    assert secrets.provider_key_source("openai") == "environment"


def test_missing_key_points_to_settings_ai():
    with pytest.raises(providers.MissingAPIKeyError, match="Settings > AI"):
        providers.get_provider("anthropic")


# --- applying preferences ---------------------------------------------------

def test_old_preferences_keep_openrouter_and_model(keyring):
    """Upgrade: a pre-BU186 preferences.json has only selected_model."""
    keyring.set_password("Chronicle", "openrouter", KEY)
    model = config.ALLOWED_MODELS[0]
    prefs = {"selected_model": model, "enable_live_transcription": True}
    config.set_selected_model(prefs["selected_model"])
    sd.apply_ai_preferences(prefs)
    assert config.get_ai_provider() == "openrouter"
    assert all(v is None for v in config.TASK_MODELS.values())
    client_cls = __import__("src.assistant.openrouter_client", fromlist=["x"]).OpenRouterClient
    client = client_cls(task="assistant")
    assert client.api_key == KEY
    assert client._model(None) == model


def test_local_service_uses_its_model_for_every_task():
    sd.apply_ai_preferences({
        "ai_provider": "ollama",
        "ai_base_urls": {"ollama": "http://127.0.0.1:9999/v1"},
        "ai_models": {"ollama": "llama3.2", "openai": "gpt-x"},
        "ai_task_models": {"ollama": {"vision": "llava"}, "openrouter": {"summary": "zzz"}},
        "ai_temperature": 0.4,
        "assistant_custom_instructions": "Answer in Spanish",
    })
    assert config.get_ai_provider() == "ollama"
    assert config.TASK_MODELS == {"summary": "llama3.2", "assistant": "llama3.2",
                                  "live_answer": "llama3.2", "live_detector": "llama3.2",
                                  "vision": "llava"}
    assert config.get_ai_base_url("ollama") == "http://127.0.0.1:9999/v1"
    assert providers.get_provider().base_url == "http://127.0.0.1:9999/v1"
    assert config.AI_TEMPERATURE == 0.4
    assert config.ASSISTANT_CUSTOM_INSTRUCTIONS == "Answer in Spanish"


def test_openrouter_live_answers_model_also_spots_questions():
    sd.apply_ai_preferences({"ai_provider": "openrouter",
                             "ai_task_models": {"openrouter": {"live_answer": "openai/gpt-5"}}})
    assert config.TASK_MODELS["live_answer"] == "openai/gpt-5"
    assert config.TASK_MODELS["live_detector"] == "openai/gpt-5"
    assert config.TASK_MODELS["summary"] is None
    assert config.TASK_MODELS["assistant"] is None


def test_unknown_provider_falls_back_to_openrouter():
    sd.apply_ai_preferences({"ai_provider": "nope"})
    assert config.get_ai_provider() == "openrouter"


def test_url_setting_beats_environment(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://env:1/v1")
    assert config.get_ai_base_url("ollama") == "http://env:1/v1"
    config.AI_BASE_URLS["ollama"] = "http://pref:2/v1"
    assert config.get_ai_base_url("ollama") == "http://pref:2/v1"


def test_offline_badge_rule():
    assert sd.ai_is_offline("ollama")
    assert sd.ai_is_offline("lmstudio")
    assert sd.ai_is_offline("custom", "http://localhost:8080/v1")
    assert not sd.ai_is_offline("custom", "https://gateway.example.com/v1")
    assert not sd.ai_is_offline("openrouter")


# --- connection test --------------------------------------------------------

def _mock_get(response=None, error=None):
    def get(self, url, **kwargs):
        if error is not None:
            raise error
        return httpx.Response(response[0], json=response[1], request=httpx.Request("GET", url))
    return mock.patch("httpx.Client.get", get)


def test_connection_lists_local_models():
    with _mock_get((200, {"data": [{"id": "qwen3"}, {"id": "llama3.2"}]})):
        ok, message, models = sd.check_ai_connection("ollama")
    assert ok and models == ["llama3.2", "qwen3"]
    assert "2 models" in message


def test_ollama_not_running_is_plain():
    with _mock_get(error=httpx.ConnectError("refused")):
        ok, message, models = sd.check_ai_connection("ollama")
    assert not ok and models == []
    assert message == "Ollama is not running - start it and try again."


def test_rejected_key_is_plain_and_redacted():
    with _mock_get((401, {"error": {"message": f"bad key {KEY}"}})):
        ok, message, _ = sd.check_ai_connection("openai", key=KEY)
    assert not ok
    assert message.startswith("Key rejected")
    assert KEY not in message


def test_missing_key_needs_no_request():
    with mock.patch("httpx.Client.get") as get:
        ok, message, _ = sd.check_ai_connection("anthropic")
    assert not ok and "Enter an API key" in message
    get.assert_not_called()


def test_openrouter_test_checks_the_key():
    with mock.patch.object(secrets, "check_api_key", return_value=(True, "The API key works.")) as check:
        ok, _message, models = sd.check_ai_connection("openrouter", key=KEY)
    check.assert_called_once_with(KEY)
    assert ok and models == list(config.ALLOWED_MODELS)


def test_custom_url_unreachable_names_the_address():
    with _mock_get(error=httpx.ConnectError("refused")):
        ok, message, _ = sd.check_ai_connection("custom", url="http://10.0.0.5:8000/v1")
    assert not ok and "http://10.0.0.5:8000/v1" in message


# --- routing: callers pass task= --------------------------------------------

class Recorder:
    def __init__(self, body):
        self.requests, self.body = [], body

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(200, json=self.body)


def test_summary_generator_uses_provider_and_summary_model(monkeypatch):
    from src.summarization.generator import SummaryGenerator
    rec = Recorder({"choices": [{"message": {"content": "the summary"}}]})
    monkeypatch.setattr(providers, "_shared_client",
                        httpx.Client(transport=httpx.MockTransport(rec)))
    # Summaries always use the main model; a saved summary override is ignored.
    sd.apply_ai_preferences({"ai_provider": "ollama", "ai_models": {"ollama": "qwen3"},
                             "ai_task_models": {"ollama": {"summary": "llama3.2"}}})
    content, model = SummaryGenerator()._call_api([{"role": "user", "content": "hi"}])
    assert (content, model) == ("the summary", "qwen3")
    assert str(rec.requests[0].url) == "http://localhost:11434/v1/chat/completions"
    payload = json.loads(rec.requests[0].content)
    assert payload["model"] == "qwen3" and payload["max_tokens"] == SummaryGenerator.DEFAULT_MAX_TOKENS
    assert "reasoning" not in payload  # OpenRouter-only field


def test_summary_generator_openrouter_default_unchanged(monkeypatch, keyring):
    from src.summarization.generator import SummaryGenerator
    keyring.set_password("Chronicle", "openrouter", KEY)
    rec = Recorder({"choices": [{"message": {"content": "ok"}}]})
    monkeypatch.setattr(providers, "_shared_client",
                        httpx.Client(transport=httpx.MockTransport(rec)))
    _content, model = SummaryGenerator()._call_api([{"role": "user", "content": "hi"}])
    assert model == SummaryGenerator.DEFAULT_MODEL.value
    payload = json.loads(rec.requests[0].content)
    assert payload["reasoning"] == {"effort": "low"}
    assert rec.requests[0].headers["Authorization"] == f"Bearer {KEY}"


def test_assistant_service_passes_task_temperature_and_instructions(monkeypatch):
    from src.assistant import service as svc
    seen = {}

    class FakeClient:
        def __init__(self, **kwargs):
            seen.update(kwargs)

        def chat(self, messages):
            seen["messages"] = messages
            return "answer"

    monkeypatch.setattr(svc, "OpenRouterClient", FakeClient)
    config.AI_TEMPERATURE = 0.7
    instance = svc.AssistantAnswerService(db=mock.Mock())
    assert instance._answer_temperature(False) == 0.7
    config.AI_TEMPERATURE = None
    assert instance._answer_temperature(False) == config.ANSWER_TEMPERATURE
    instance._call_openrouter([{"role": "user", "content": "q"}], task="live_answer")
    assert seen["task"] == "live_answer"


def test_custom_instructions_reach_the_system_prompt():
    from src.assistant import service as svc
    config.ASSISTANT_CUSTOM_INSTRUCTIONS = "Answer in Spanish"
    instance = svc.AssistantAnswerService.__new__(svc.AssistantAnswerService)
    instance._last_documents = {}
    instance._last_screenshot_ids = []
    messages = instance._build_messages({"system_instruction": "Be helpful."}, "", "q", None, False)
    assert messages[0]["role"] == "system"
    assert messages[0]["content"].endswith("Answer in Spanish")


def test_vision_calls_use_the_vision_task():
    import inspect
    from src.screenshots import context_generator
    assert inspect.getsource(context_generator).count('task="vision"') == 2


# --- the Settings page ------------------------------------------------------

class Harness(MainWindow):
    def __init__(self, prefs=None):
        QMainWindow.__init__(self)
        self.session_manager = None
        self._vad_threshold = 30
        self._vad_aggressiveness = 2
        self.status, self.saved = [], []
        self._prefs = dict(prefs or {})
        self._create_settings_actions()

    def _on_status_update(self, message, is_error=False):
        self.status.append(message)

    def _read_preferences(self):
        return dict(self._prefs)

    def _update_preferences(self, values):
        self.saved.append(values)
        self._prefs.update(values)

    def _on_reindex_all_clicked(self):
        pass


@pytest.fixture
def dialog(keyring):
    win = Harness()
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dlg = sd.SettingsDialog(win)
    yield dlg
    dlg.deleteLater()
    win.deleteLater()


def test_one_ai_page_replaces_model_and_api_key():
    assert "AI" in sd.SettingsDialog.PAGES
    assert "Model" not in sd.SettingsDialog.PAGES
    assert "API Key" not in sd.SettingsDialog.PAGES


def test_page_defaults_to_openrouter(dialog):
    dialog.select_page("AI")
    assert dialog.ai_service_combo.currentData() == "openrouter"
    assert dialog.model_combo.currentData() == config.get_selected_model()
    assert not dialog.key_input.isHidden()
    assert dialog.ai_url_input.isHidden()
    assert dialog.ai_offline_badge.isHidden()
    assert dialog.ai_advanced.isHidden()
    assert [dialog.ai_service_combo.itemData(i) for i in range(dialog.ai_service_combo.count())] \
        == list(sd.AI_SERVICES)


def test_switching_to_ollama_saves_and_shows_offline(dialog):
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test") as start:
        dialog.ai_service_combo.setCurrentIndex(dialog.ai_service_combo.findData("ollama"))
    start.assert_called_once_with(quiet=True)  # model list loads in the background
    assert {"ai_provider": "ollama"} in dialog._window.saved
    assert config.get_ai_provider() == "ollama"
    assert not dialog.ai_url_input.isHidden()
    assert dialog.key_input.isHidden()
    assert not dialog.ai_offline_badge.isHidden()


def test_models_load_and_first_becomes_default(dialog):
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dialog.ai_service_combo.setCurrentIndex(dialog.ai_service_combo.findData("ollama"))
    dialog._on_ai_tested("ollama", True, "Connected. 2 models available.", ["llama3.2", "qwen3"])
    assert dialog.model_combo.currentData() == "llama3.2"
    assert dialog._window._prefs["ai_models"] == {"ollama": "llama3.2"}
    assert config.TASK_MODELS["assistant"] == "llama3.2"
    assert dialog.key_result_label.text().startswith("✓")

    dialog.model_combo.setCurrentIndex(dialog.model_combo.findData("qwen3"))
    assert config.TASK_MODELS["summary"] == "qwen3"

    combo = dialog.ai_feature_combos["vision"]
    assert combo.itemData(0) == ""  # "Default"
    combo.setCurrentIndex(combo.findData("llama3.2"))
    assert dialog._window._prefs["ai_task_models"] == {"ollama": {"vision": "llama3.2"}}
    assert config.TASK_MODELS["vision"] == "llama3.2"
    combo.setCurrentIndex(0)
    assert config.TASK_MODELS["vision"] == "qwen3"


def test_openrouter_model_change_keeps_selected_model_pref(dialog):
    combo = dialog.model_combo
    target = combo.itemData((combo.currentIndex() + 1) % combo.count())
    combo.setCurrentIndex(combo.findData(target))
    assert {"selected_model": target} in dialog._window.saved
    assert config.get_selected_model() == target


def test_failed_test_shows_plain_error(dialog):
    dialog._on_ai_tested("openrouter", False, "Key rejected. Check that it was copied completely.", [])
    assert dialog.key_result_label.text() == "✗ Key rejected. Check that it was copied completely."


def test_stale_result_for_another_service_is_ignored(dialog):
    dialog._on_ai_tested("ollama", True, "Connected.", ["x"])
    assert dialog.key_result_label.text() == ""
    assert "ollama" not in dialog._ai_model_lists


def test_key_save_and_remove_per_service(dialog, keyring):
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dialog.ai_service_combo.setCurrentIndex(dialog.ai_service_combo.findData("anthropic"))
    dialog.key_input.setText(KEY)
    dialog._on_key_save()
    assert keyring.store[("Chronicle", "anthropic")] == KEY
    assert ("Chronicle", "openrouter") not in keyring.store
    assert dialog.key_current_label.text() == f"Saved: {secrets.mask(KEY)}"
    assert dialog.key_input.text() == ""
    dialog._on_key_remove()
    assert ("Chronicle", "anthropic") not in keyring.store


def test_url_is_saved_in_preferences(dialog):
    with mock.patch.object(sd.SettingsDialog, "_start_ai_test"):
        dialog.ai_service_combo.setCurrentIndex(dialog.ai_service_combo.findData("custom"))
    dialog.ai_url_input.setText("http://localhost:8000/v1")
    dialog._on_ai_url_edited()
    assert dialog._window._prefs["ai_base_urls"] == {"custom": "http://localhost:8000/v1"}
    assert config.get_ai_base_url("custom") == "http://localhost:8000/v1"
    assert not dialog.ai_offline_badge.isHidden()


def test_advanced_temperature_and_instructions(dialog):
    dialog.ai_advanced_button.click()
    assert not dialog.ai_advanced.isHidden()
    dialog.ai_temperature_combo.setCurrentIndex(dialog.ai_temperature_combo.findData(0.4))
    assert config.AI_TEMPERATURE == 0.4
    assert dialog._window._prefs["ai_temperature"] == 0.4
    dialog.ai_instructions_input.setPlainText("  Keep answers short ")
    dialog._save_ai_instructions()
    assert config.ASSISTANT_CUSTOM_INSTRUCTIONS == "Keep answers short"
    assert dialog._window._prefs["assistant_custom_instructions"] == "Keep answers short"
