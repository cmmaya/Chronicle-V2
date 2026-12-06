"""Tests for OpenRouterClient."""
import httpx
import pytest

from src.assistant.openrouter_client import (
    APIRequestError,
    InvalidResponseError,
    MissingAPIKeyError,
    OpenRouterClient,
)


MESSAGES = [{"role": "user", "content": "hello"}]


@pytest.fixture
def mock_http(monkeypatch):
    """Use the real provider with an in-memory HTTP transport."""
    def install(handler):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        monkeypatch.setattr("src.ai.providers.get_shared_client", lambda: client)
        return client

    return install


class TestOpenRouterClient:
    def test_missing_api_key_raises_error(self, monkeypatch):
        monkeypatch.setattr("src.ai.providers.provider_api_key", lambda _name: None)

        with pytest.raises(MissingAPIKeyError, match="Settings > AI"):
            OpenRouterClient(provider="openrouter")

    def test_missing_model_raises_error(self, monkeypatch):
        monkeypatch.setattr("src.assistant.openrouter_client.get_selected_model", lambda: None)
        client = OpenRouterClient(api_key="test-key", provider="openrouter")

        with pytest.raises(InvalidResponseError, match="Model is required"):
            client.chat(MESSAGES)

    def test_empty_messages_raises_error(self):
        client = OpenRouterClient(api_key="test-key", model="test-model", provider="openrouter")

        with pytest.raises(InvalidResponseError, match="Messages list cannot be empty"):
            client.chat([])

    def test_successful_response_parsing(self, mock_http):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx.Response(200, json={
                "choices": [{"message": {"content": "Hello! How can I help you today?"}}],
            })

        with mock_http(respond):
            client = OpenRouterClient(api_key="test-key", model="test-model", provider="openrouter")
            assert client.chat(MESSAGES) == "Hello! How can I help you today?"

        assert len(requests) == 1
        assert requests[0].method == "POST"

    def test_missing_choices_raises_error(self, mock_http):
        with mock_http(lambda _request: httpx.Response(200, json={"error": "some error"})):
            client = OpenRouterClient(api_key="test-key", model="test-model", provider="openrouter")
            with pytest.raises(InvalidResponseError, match="choices"):
                client.chat(MESSAGES)

    def test_http_error_raises_api_error(self, mock_http):
        def respond(_request):
            return httpx.Response(401, json={"error": {"message": "Invalid API key"}})

        with mock_http(respond):
            client = OpenRouterClient(api_key="test-key", model="test-model", provider="openrouter")
            with pytest.raises(APIRequestError, match="401"):
                client.chat(MESSAGES)


class TestClientCanBeImported:
    """Verify client can be imported without side effects."""
    
    def test_import_openrouter_client(self):
        """Test that the module can be imported."""
        from src.assistant import openrouter_client
        assert openrouter_client is not None
    
    def test_import_exceptions(self):
        """Test that exceptions can be imported."""
        from src.assistant import (
            OpenRouterClient,
            OpenRouterClientError,
            MissingAPIKeyError,
            APIRequestError,
            InvalidResponseError,
        )
        assert OpenRouterClient is not None
        assert issubclass(OpenRouterClientError, Exception)
        assert issubclass(MissingAPIKeyError, OpenRouterClientError)
        assert issubclass(APIRequestError, OpenRouterClientError)
        assert issubclass(InvalidResponseError, OpenRouterClientError)
