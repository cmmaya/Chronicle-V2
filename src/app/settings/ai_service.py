"""AI service helpers for Settings > AI, moved verbatim from settings_dialog.py (BU273)."""
from __future__ import annotations
from PySide6.QtCore import QThread, Signal
from ... import config
from ...config import ALLOWED_MODELS


# Services in the order the AI page lists them.
AI_SERVICES = ("openrouter", "openai", "anthropic", "ollama", "lmstudio", "custom")


AI_SERVICE_LABELS = {
    "openrouter": "OpenRouter (recommended)",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "ollama": "Ollama (local, offline)",
    "lmstudio": "LM Studio (local, offline)",
    "custom": "Custom URL",
}


AI_SERVICE_HINTS = {
    "openrouter": "One key for hundreds of models. Get one at openrouter.ai/keys.",
    "openai": "Use your OpenAI account. Get a key at platform.openai.com/api-keys.",
    "anthropic": "Use your Anthropic account. Get a key at console.anthropic.com.",
    "ollama": "Runs models on this computer; nothing leaves it. Install Ollama, "
              "then run 'ollama pull llama3.2'.",
    "lmstudio": "Runs models on this computer; nothing leaves it. Start the server "
                "in LM Studio's Developer tab.",
    "custom": "Any OpenAI-compatible server (vLLM, llama.cpp, a company gateway...).",
}


LOCAL_AI_SERVICES = ("ollama", "lmstudio")


# The jobs a user can give their own model: (task, title, one-line explanation).
# "live_answer" covers both the live answers and the question detector.
# Summaries always use the main model.
AI_FEATURES = (
    ("assistant", "Answer chat",
     "Answers to questions you type. An answer mode with its own model uses that."),
    ("live_answer", "Live answers",
     "Spots questions during a session and answers them."),
    ("vision", "Image context", "Describes screenshots and attached images."),
)


# The task each feature choice drives (the detector follows live answers).
AI_FEATURE_OF_TASK = {"assistant": "assistant", "live_answer": "live_answer",
                      "live_detector": "live_answer", "vision": "vision"}


AI_FEATURE_MODEL_SERVICES = config.AI_TASK_MODEL_PROVIDERS


# "Default" is the main model (3. Model); image context keeps its built-in
# vision model, since the main model may not read images.
AI_TEMPERATURES = ((None, "Automatic (recommended)"), (0.0, "0.0 - precise"), (0.2, "0.2"),
                   (0.4, "0.4"), (0.7, "0.7"), (1.0, "1.0 - creative"))


def ai_uses_key(name: str) -> bool:
    """Does the service take an API key? (Custom URL: optional.)"""
    return name not in LOCAL_AI_SERVICES


def ai_uses_url(name: str) -> bool:
    return name in LOCAL_AI_SERVICES or name == "custom"


def is_local_url(url: str) -> bool:
    from urllib.parse import urlparse
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".localhost")


def ai_is_offline(name: str, url: str = "") -> bool:
    """True when every AI feature runs on this computer (the "Offline" badge)."""
    return ((name in LOCAL_AI_SERVICES and not url)
            or (name in (*LOCAL_AI_SERVICES, "custom") and is_local_url(url)))


def ai_allows_feature_models(name: str) -> bool:
    """Can each job get its own model on this service?"""
    return config.ai_allows_task_models(name)


def apply_ai_preferences(prefs: dict) -> None:
    """Put the Settings > AI choices from ``prefs`` in force (startup and
    every change). Missing keys mean the defaults, so a preferences.json from
    before BU186 keeps OpenRouter, its saved key and ``selected_model``."""
    provider = prefs.get("ai_provider") or config.DEFAULT_AI_PROVIDER
    if not config.set_ai_provider(provider):
        provider = config.DEFAULT_AI_PROVIDER
        config.set_ai_provider(provider)
    config.AI_BASE_URLS.clear()
    config.AI_BASE_URLS.update({k: v for k, v in (prefs.get("ai_base_urls") or {}).items()
                                if k in config.AI_PROVIDERS and isinstance(v, str) and v.strip()})
    # OpenRouter's main model is selected_model; other services keep their own.
    main = None if provider == "openrouter" else (prefs.get("ai_models") or {}).get(provider)
    chosen = ((prefs.get("ai_task_models") or {}).get(provider) or {}) \
        if ai_allows_feature_models(provider) else {}
    for task in config.AI_TASKS:
        feature = AI_FEATURE_OF_TASK.get(task)
        model = (chosen.get(feature) if feature else None) or main
        config.set_task_model(task, model or None)
    temperature = prefs.get("ai_temperature")
    config.AI_TEMPERATURE = float(temperature) if isinstance(temperature, (int, float)) else None
    config.ASSISTANT_CUSTOM_INSTRUCTIONS = str(prefs.get("assistant_custom_instructions") or "")


def _friendly_ai_error(name: str, url: str, error) -> str:
    """A provider error as a plain sentence with a next step."""
    from ... import secrets
    label = config.AI_PROVIDERS[name]["label"].replace(" (local)", "")
    text = secrets.redact(error)
    if text.startswith(("HTTP 401", "HTTP 403")):
        return "Key rejected. Check that it was copied completely."
    if text.startswith("HTTP 402"):
        return "The key works but the account has no credits left."
    if "timed out" in text:
        return f"{label} did not answer in time. Try again."
    if text.startswith("API request failed"):
        if name == "ollama":
            return "Ollama is not running - start it and try again."
        if name == "lmstudio":
            return "LM Studio's server is not running - start it in LM Studio and try again."
        if name == "custom":
            return f"Nothing answered at {url}. Check the address and that the server is running."
        return f"Could not reach {label}. Check your internet connection and try again."
    if text.startswith("HTTP 404"):
        return f"{url} does not look like an AI server. Check the address (it usually ends in /v1)."
    return f"{label} gave an unexpected answer ({text[:120]}). Try again later."


def check_ai_connection(name: str, key: str = "", url: str = ""):
    """Check that service ``name`` answers with this key / URL.

    Returns ``(ok, message, models)``; blocking, so run it on a thread.
    """
    from ... import secrets
    from ...ai import providers
    spec = config.AI_PROVIDERS[name]
    url = (url or "").strip() or config.get_ai_base_url(name)
    key = (key or "").strip() or (secrets.get_provider_key(name) or "")
    if spec.get("needs_key", True) and not key:
        return False, "Enter an API key first.", []
    if name == "openrouter":
        # OpenRouter lists models without a key, so check the key itself.
        ok, message = secrets.check_api_key(key)
        if ok:
            message = "Connected. The key works."
        return ok, message, list(ALLOWED_MODELS) if ok else []
    if spec["kind"] == "anthropic":
        provider = providers.AnthropicProvider(key or None, base_url=url, name=name)
    else:
        provider = providers.OpenAICompatibleProvider(url, key or None, name=name)
    try:
        models = sorted(provider.list_models())
    except providers.ProviderError as e:
        return False, _friendly_ai_error(name, url, e), []
    except Exception as e:  # noqa: BLE001 - never show a traceback
        return False, _friendly_ai_error(name, url, f"unexpected error: {type(e).__name__}"), []
    if not models:
        if name == "ollama":
            return True, "Connected, but no models are installed. Run 'ollama pull llama3.2'.", []
        return True, "Connected, but the server lists no models. Load one, then test again.", []
    return True, f"Connected. {len(models)} models available.", models


class AiConnectionThread(QThread):
    """Runs check_ai_connection off the UI thread (BU186)."""

    result_signal = Signal(str, bool, str, list)  # (service, ok, message, models)

    def __init__(self, name: str, key: str = "", url: str = ""):
        super().__init__()
        self._args = (name, key, url)

    def run(self):
        from ... import secrets
        key = self._args[1]
        try:
            ok, message, models = check_ai_connection(*self._args)
        except Exception as e:  # noqa: BLE001
            ok, message, models = False, f"Could not test the connection: {secrets.redact(e, key)}", []
        self.result_signal.emit(self._args[0], ok, message, models)
