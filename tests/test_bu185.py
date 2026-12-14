"""BU185: AI provider layer. All HTTP goes through httpx.MockTransport - no network."""
import json

import httpx
import pytest

from src import config
from src.ai import providers
from src.ai.providers import AnthropicProvider, OpenAICompatibleProvider

KEY = "sk-test-not-a-real-key"


class Recorder:
    """httpx transport that records requests and replies with canned bodies."""

    def __init__(self, body=None, sse=None, status=200):
        self.requests = []
        self.body, self.sse, self.status = body, sse, status

    def __call__(self, request):
        self.requests.append(request)
        if self.sse is not None:
            text = "".join(f"data: {json.dumps(e) if not isinstance(e, str) else e}\n\n"
                           for e in self.sse)
            return httpx.Response(self.status, text=text,
                                  headers={"content-type": "text/event-stream"})
        return httpx.Response(self.status, json=self.body)

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))

    @property
    def last(self):
        return self.requests[-1]

    @property
    def payload(self):
        return json.loads(self.last.content)


OPENAI_REPLY = {"choices": [{"message": {"content": "hi there"}}]}
MSGS = [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hello"}]


@pytest.fixture(autouse=True)
def _reset_config(monkeypatch):
    monkeypatch.setattr(config, "_ai_provider", "openrouter")
    monkeypatch.setattr(config, "TASK_MODELS", {t: None for t in config.AI_TASKS})
    for var in ("OPENROUTER_API_URL", "OLLAMA_BASE_URL", "LMSTUDIO_BASE_URL", "OPENAI_BASE_URL"):
        monkeypatch.delenv(var, raising=False)


@pytest.mark.parametrize("name,url,auth", [
    ("openrouter", "https://openrouter.ai/api/v1/chat/completions", True),
    ("openai", "https://api.openai.com/v1/chat/completions", True),
    ("ollama", "http://localhost:11434/v1/chat/completions", False),
    ("lmstudio", "http://localhost:1234/v1/chat/completions", False),
])
def test_openai_compatible_request_shape(name, url, auth):
    rec = Recorder(OPENAI_REPLY)
    p = providers.get_provider(name, api_key=KEY if auth else None, client=rec.client())
    assert isinstance(p, OpenAICompatibleProvider)
    assert p.chat(MSGS, "some-model", temperature=0.2) == "hi there"
    assert str(rec.last.url) == url
    assert rec.last.method == "POST"
    expected = {"model": "some-model", "messages": MSGS, "temperature": 0.2}
    if name == "openrouter":
        expected["max_tokens"] = 4096
    assert rec.payload == expected
    assert ("authorization" in rec.last.headers) == auth
    if auth:
        assert rec.last.headers["authorization"] == f"Bearer {KEY}"
    assert ("x-title" in rec.last.headers) == (name == "openrouter")


def test_custom_base_url_from_env(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://gpu-box:11434/v1/")
    rec = Recorder(OPENAI_REPLY)
    providers.get_provider("ollama", client=rec.client()).chat(MSGS, "llama3.2")
    assert str(rec.last.url) == "http://gpu-box:11434/v1/chat/completions"


def test_openrouter_keeps_routing_and_reasoning():
    rec = Recorder(sse=[{"choices": [{"delta": {"content": "ok"}}]}, "[DONE]"])
    p = providers.get_provider("openrouter", api_key=KEY, client=rec.client())
    p.chat(MSGS, "anthropic/claude-haiku-5.5", stream=True, reasoning_effort="low")
    assert rec.payload["provider"] == config.MODEL_PROVIDER_ROUTING["anthropic/claude-haiku-5.5"]
    assert "reasoning" not in rec.payload  # never for Claude
    p.chat(MSGS, "google/gemini-3.8-flash", stream=True, reasoning_effort="low")
    assert rec.payload["reasoning"] == {"effort": "low"}
    # Not sent to plain OpenAI-compatible servers.
    rec2 = Recorder(sse=[{"choices": [{"delta": {"content": "ok"}}]}])
    providers.get_provider("ollama", client=rec2.client()).chat(
        MSGS, "m", stream=True, reasoning_effort="low")
    assert "reasoning" not in rec2.payload


def test_openai_streaming_calls_on_delta():
    rec = Recorder(sse=[": OPENROUTER PROCESSING", {"choices": [{"delta": {"content": "Hel"}}]},
                        {"choices": [{"delta": {"content": "lo"}}]}, "[DONE]"])
    deltas = []
    p = OpenAICompatibleProvider("http://x/v1", client=rec.client())
    assert p.chat(MSGS, "m", stream=True, on_delta=deltas.append, max_tokens=50) == "Hello"
    assert deltas == ["Hel", "lo"]
    assert rec.payload["stream"] is True and rec.payload["max_tokens"] == 50


def test_anthropic_request_shape():
    rec = Recorder({"content": [{"type": "text", "text": "hey"}]})
    p = providers.get_provider("anthropic", api_key=KEY, client=rec.client())
    assert isinstance(p, AnthropicProvider)
    assert p.chat(MSGS + [{"role": "assistant", "content": "prev"}], "claude-haiku", 0.3) == "hey"
    assert str(rec.last.url) == "https://api.anthropic.com/v1/messages"
    assert rec.last.headers["x-api-key"] == KEY
    assert rec.last.headers["anthropic-version"] == AnthropicProvider.API_VERSION
    assert "authorization" not in rec.last.headers
    assert rec.payload == {
        "model": "claude-haiku", "system": "Be brief.", "max_tokens": 4096, "temperature": 0.3,
        "messages": [{"role": "user", "content": "Hello"},
                     {"role": "assistant", "content": "prev"}],
    }


def test_anthropic_streaming():
    rec = Recorder(sse=[{"type": "message_start", "message": {}},
                        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi "}},
                        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "you"}},
                        {"type": "message_stop"}])
    deltas = []
    p = AnthropicProvider(KEY, client=rec.client())
    assert p.chat(MSGS, "c", stream=True, on_delta=deltas.append) == "Hi you"
    assert deltas == ["Hi ", "you"] and rec.payload["stream"] is True


def test_vision_messages_openai_and_anthropic(tmp_path):
    img = tmp_path / "shot.png"
    img.write_bytes(b"\x89PNGfake")
    rec = Recorder(OPENAI_REPLY)
    OpenAICompatibleProvider("http://x/v1", client=rec.client()).chat(
        [{"role": "user", "content": "What is this?"}], "m", images=[str(img)])
    parts = rec.payload["messages"][0]["content"]
    assert parts[0] == {"type": "text", "text": "What is this?"}
    assert parts[1]["type"] == "image_url"
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")

    # Existing callers already build image_url parts; Anthropic converts them.
    data = parts[1]["image_url"]["url"].split(",", 1)[1]
    rec = Recorder({"content": [{"type": "text", "text": "a cat"}]})
    AnthropicProvider(KEY, client=rec.client()).chat(
        [{"role": "user", "content": parts + [
            {"type": "image_url", "image_url": {"url": "https://e.com/a.jpg"}}]}], "c")
    content = rec.payload["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "What is this?"}
    assert content[1] == {"type": "image", "source": {"type": "base64",
                                                      "media_type": "image/png", "data": data}}
    assert content[2] == {"type": "image", "source": {"type": "url", "url": "https://e.com/a.jpg"}}


def test_per_task_model_lookup(monkeypatch):
    monkeypatch.setattr(config, "_selected_model", "google/gemini-3.8-flash")
    assert config.get_task_model("summary") == "google/gemini-3.8-flash"
    assert config.get_task_model("vision", default="v-default") == "v-default"
    config.set_task_model("vision", "llava")
    assert config.get_task_model("vision", default="v-default") == "llava"
    with pytest.raises(ValueError):
        config.get_task_model("nope")

    from src.assistant.openrouter_client import OpenRouterClient
    rec = Recorder(OPENAI_REPLY)
    monkeypatch.setattr(providers, "get_shared_client", rec.client)
    monkeypatch.setattr(config, "_ai_provider", "ollama")
    OpenRouterClient(model="google/gemini-2.5-flash", task="vision").chat(MSGS)
    assert rec.payload["model"] == "llava"
    assert str(rec.last.url).startswith("http://localhost:11434/")
    OpenRouterClient(model="google/gemini-2.5-flash", task="summary").chat(MSGS)
    assert rec.payload["model"] == "google/gemini-2.5-flash"


def test_openrouter_is_default_and_client_delegates(monkeypatch):
    assert config.get_ai_provider() == "openrouter"
    from src.assistant.openrouter_client import OpenRouterClient
    rec = Recorder(OPENAI_REPLY)
    monkeypatch.setattr(providers, "get_shared_client", rec.client)
    client = OpenRouterClient(api_key=KEY, model="google/gemini-2.5-flash")
    assert client.chat(MSGS) == "hi there"
    assert str(rec.last.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert rec.payload["temperature"] == 0.7


def test_missing_keys_and_errors(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(providers.MissingAPIKeyError, match="Settings > AI"):  # BU186
        providers.get_provider("anthropic")
    providers.get_provider("ollama")  # local: no key needed
    with pytest.raises(providers.ProviderError):
        providers.get_provider("nope")
    rec = Recorder({"error": {"message": "bad model"}}, status=400)
    p = OpenAICompatibleProvider("http://x/v1", api_key=KEY, client=rec.client())
    with pytest.raises(providers.APIRequestError, match="HTTP 400: bad model"):
        p.chat(MSGS, "m")
    with pytest.raises(providers.InvalidResponseError, match="Model is required"):
        p.chat(MSGS, None)


def test_list_models_and_test():
    rec = Recorder({"data": [{"id": "llama3.2"}, {"id": "qwen3"}]})
    p = providers.get_provider("lmstudio", client=rec.client())
    assert p.list_models() == ["llama3.2", "qwen3"]
    assert str(rec.last.url) == "http://localhost:1234/v1/models"
    ok, msg = p.test()
    assert ok and "2 models" in msg

    def down(request):
        raise httpx.ConnectError("refused")
    p = AnthropicProvider(KEY, client=httpx.Client(transport=httpx.MockTransport(down)))
    ok, msg = p.test()
    assert not ok and KEY not in msg
