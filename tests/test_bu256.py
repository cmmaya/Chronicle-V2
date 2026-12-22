"""BU256: bound OpenRouter credit reservations without changing other services."""
import pytest
from src.ai.providers import OpenAICompatibleProvider


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("limit,expected", [(None, 4096), (500, 500), (8000, 8000)])
def test_openrouter_reply_budget(stream, limit, expected):
    provider = OpenAICompatibleProvider("https://openrouter.ai/api/v1", name="openrouter")
    payload = provider.build_payload([{"role": "user", "content": "het"}], "model",
                                     stream=stream, max_tokens=limit)
    assert payload["max_tokens"] == expected


@pytest.mark.parametrize("name", ["openai", "ollama", "lmstudio", "custom"])
def test_other_services_keep_server_default(name):
    provider = OpenAICompatibleProvider("http://localhost/v1", name=name)
    assert "max_tokens" not in provider.build_payload([{"role": "user", "content": "hi"}], "model")
