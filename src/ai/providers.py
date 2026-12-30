"""AI provider layer (BU185).

Every AI call in Chronicle (summaries, assistant answers, live answers, the
question detector, screenshot descriptions) goes through one ``Provider``:

- ``OpenAICompatibleProvider`` speaks the OpenAI chat-completions format, which
  OpenRouter, OpenAI, Ollama, LM Studio and most self-hosted servers share; it
  only needs a base URL and (usually) a key.
- ``AnthropicProvider`` speaks Anthropic's Messages API.

``get_provider()`` builds the configured one (``config.AI_PROVIDER``, OpenRouter
by default). Messages are always passed in the OpenAI shape; the Anthropic
provider converts them.
"""
import base64
import json
import logging
import mimetypes
import os
import threading
from typing import Callable, Dict, List, Optional, Protocol, Sequence, Tuple

logger = logging.getLogger(__name__)

Messages = List[Dict]
OnDelta = Optional[Callable[[str], None]]


class ProviderError(Exception):
    """Base error for every provider."""


class MissingAPIKeyError(ProviderError):
    """The provider needs a key and none is configured."""


class APIRequestError(ProviderError):
    """The request failed (network, HTTP status, stream error)."""


class InvalidResponseError(ProviderError):
    """Bad input, or a response the provider could not parse."""


class Provider(Protocol):
    name: str

    def chat(self, messages: Messages, model: str, temperature: Optional[float] = None,
             images: Optional[Sequence[str]] = None, stream: bool = False,
             on_delta: OnDelta = None, max_tokens: Optional[int] = None,
             reasoning_effort: Optional[str] = None) -> str: ...

    def list_models(self) -> List[str]: ...

    def test(self) -> Tuple[bool, str]: ...


# One pooled HTTP client for the whole process: keeps connections alive across
# answers. httpx.Client is thread-safe, so every answer thread can share it.
_shared_client = None
_shared_client_lock = threading.Lock()


def get_shared_client():
    global _shared_client
    with _shared_client_lock:
        if _shared_client is None:
            import httpx
            _shared_client = httpx.Client(
                timeout=httpx.Timeout(60.0, connect=10.0),
                limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120.0),
            )
        return _shared_client


# --- images ---------------------------------------------------------------

def image_url(image: str) -> str:
    """A data URI or http(s) URL for ``image`` (a URL, data URI or file path)."""
    if image.startswith(("data:", "http://", "https://")):
        return image
    mime = mimetypes.guess_type(image)[0] or "image/png"
    with open(image, "rb") as f:
        return f"data:{mime};base64,{base64.b64encode(f.read()).decode('ascii')}"


def attach_images(messages: Messages, images: Optional[Sequence[str]]) -> Messages:
    """Copy of ``messages`` with ``images`` added to the last user message as
    OpenAI ``image_url`` content parts."""
    messages = [dict(m) for m in messages]
    if not images:
        return messages
    for message in reversed(messages):
        if message.get("role") == "user":
            content = message.get("content")
            parts = list(content) if isinstance(content, list) else (
                [{"type": "text", "text": content}] if content else [])
            parts += [{"type": "image_url", "image_url": {"url": image_url(i)}} for i in images]
            message["content"] = parts
            return messages
    messages.append({"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": image_url(i)}} for i in images]})
    return messages


def _redact(text, key: Optional[str]) -> str:
    from ..secrets import redact
    return redact(text, key)


def _http_error(e, key: Optional[str]) -> APIRequestError:
    msg = f"HTTP {e.response.status_code}"
    try:
        err = e.response.json().get("error", {})
        msg += f": {err.get('message', '') if isinstance(err, dict) else err}"
    except Exception:  # noqa: BLE001 - body not JSON
        msg += f": {_redact(e, key)}"
    return APIRequestError(msg)


class _HTTPProvider:
    """Shared request plumbing: POST JSON, or stream server-sent events."""

    name = "custom"
    api_key: Optional[str] = None

    def __init__(self, client=None):
        self._client = client

    @property
    def client(self):
        return self._client or get_shared_client()

    def _headers(self) -> Dict[str, str]:
        raise NotImplementedError

    def _post(self, url: str, payload: dict) -> dict:
        import httpx
        try:
            response = self.client.post(url, headers=self._headers(), json=payload, timeout=60)
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException:
            raise APIRequestError("API request timed out")
        except httpx.HTTPStatusError as e:
            raise _http_error(e, self.api_key)
        except httpx.RequestError as e:
            raise APIRequestError(f"API request failed: {_redact(e, self.api_key)}")
        except ValueError as e:
            raise InvalidResponseError(f"Failed to parse API response: {e}")

    def _get(self, url: str) -> dict:
        import httpx
        try:
            response = self.client.get(url, headers=self._headers(), timeout=15)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            raise _http_error(e, self.api_key)
        except httpx.RequestError as e:
            raise APIRequestError(f"API request failed: {_redact(e, self.api_key)}")
        except ValueError as e:
            raise InvalidResponseError(f"Failed to parse API response: {e}")

    def _stream(self, url: str, payload: dict, extract: Callable[[dict], Optional[str]],
                on_delta: OnDelta) -> str:
        import httpx
        parts: List[str] = []
        try:
            with self.client.stream("POST", url, headers=self._headers(), json=payload,
                                    timeout=60) as response:
                if response.status_code >= 400:
                    response.read()
                response.raise_for_status()
                for line in response.iter_lines():
                    # Blank lines, "event:" lines and keep-alive comments.
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if chunk.get("error"):
                        err = chunk["error"]
                        raise APIRequestError(
                            f"Stream error: {err.get('message', '') if isinstance(err, dict) else err}")
                    text = extract(chunk)
                    if text:
                        parts.append(text)
                        if on_delta is not None:
                            try:
                                on_delta(text)
                            except Exception as e:  # noqa: BLE001
                                logger.debug("on_delta raised: %s", e)
        except httpx.TimeoutException:
            raise APIRequestError("API request timed out")
        except httpx.HTTPStatusError as e:
            raise _http_error(e, self.api_key)
        except httpx.RequestError as e:
            raise APIRequestError(f"API request failed: {_redact(e, self.api_key)}")
        text = "".join(parts)
        if not text:
            raise InvalidResponseError("Invalid API response: empty stream")
        return text

    def test(self) -> Tuple[bool, str]:
        """Can we reach the server with this key? ``(ok, plain-language message)``."""
        try:
            models = self.list_models()
        except ProviderError as e:
            return False, f"Could not reach {self.name}: {e}"
        return True, f"Connected to {self.name} ({len(models)} models available)."

    def list_models(self) -> List[str]:  # pragma: no cover - overridden
        raise NotImplementedError


def _check(messages: Messages, model: Optional[str]) -> None:
    if not messages:
        raise InvalidResponseError("Messages list cannot be empty")
    if not model:
        raise InvalidResponseError(
            "Model is required. Pass model parameter, set at initialization, "
            "or ensure a model is selected in settings.")


class OpenAICompatibleProvider(_HTTPProvider):
    """OpenAI chat-completions over any base URL (OpenRouter, OpenAI, Ollama,
    LM Studio, custom). ``chat_url`` overrides ``base_url + /chat/completions``."""

    def __init__(self, base_url: str, api_key: Optional[str] = None, name: str = "custom",
                 chat_url: Optional[str] = None, extra_headers: Optional[Dict[str, str]] = None,
                 provider_routing: Optional[Dict[str, dict]] = None, client=None):
        super().__init__(client)
        self.base_url = base_url.rstrip("/")
        self.chat_url = chat_url or f"{self.base_url}/chat/completions"
        self.api_key = api_key
        self.name = name
        self.extra_headers = dict(extra_headers or {})
        self.provider_routing = provider_routing or {}

    @property
    def is_openrouter(self) -> bool:
        return self.name == "openrouter"

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json", **self.extra_headers}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def build_payload(self, messages: Messages, model: str, temperature: Optional[float] = None,
                      images: Optional[Sequence[str]] = None, stream: bool = False,
                      max_tokens: Optional[int] = None,
                      reasoning_effort: Optional[str] = None) -> dict:
        payload = {"model": model, "messages": attach_images(messages, images)}
        if temperature is not None:
            payload["temperature"] = temperature
        if stream:
            payload["stream"] = True
        # OpenRouter checks the maximum possible cost before accepting a call.
        # Without a cap it can reserve the model's entire output window,
        # rejecting even a short chat while the account still has credits.
        if max_tokens is None and self.is_openrouter:
            max_tokens = 4096
        if max_tokens:
            payload["max_tokens"] = int(max_tokens)
        if model in self.provider_routing:
            payload["provider"] = self.provider_routing[model]
        # OpenRouter only; not for Claude, where the field turns extended thinking *on*.
        if reasoning_effort and self.is_openrouter and not model.startswith("anthropic/"):
            payload["reasoning"] = {"effort": reasoning_effort}
        return payload

    def chat(self, messages, model, temperature=None, images=None, stream=False,
             on_delta=None, max_tokens=None, reasoning_effort=None) -> str:
        _check(messages, model)
        payload = self.build_payload(messages, model, temperature, images, stream,
                                     max_tokens, reasoning_effort)
        if stream:
            def extract(chunk):
                return "".join((c.get("delta") or {}).get("content") or ""
                               for c in chunk.get("choices") or [])
            return self._stream(self.chat_url, payload, extract, on_delta)

        data = self._post(self.chat_url, payload)
        if "choices" not in data:
            raise InvalidResponseError("Invalid API response: missing 'choices' field")
        if not data["choices"]:
            raise InvalidResponseError("Invalid API response: no choices returned")
        choice = data["choices"][0]
        if "message" not in choice:
            raise InvalidResponseError("Invalid API response: missing 'message' in choice")
        if "content" not in choice["message"]:
            raise InvalidResponseError("Invalid API response: missing 'content' in message")
        return choice["message"]["content"]

    def list_models(self) -> List[str]:
        return [m["id"] for m in self._get(f"{self.base_url}/models").get("data", []) if "id" in m]


class AnthropicProvider(_HTTPProvider):
    """Anthropic Messages API."""

    API_VERSION = "2023-06-01"
    DEFAULT_MAX_TOKENS = 4096

    def __init__(self, api_key: Optional[str], base_url: str = "https://api.anthropic.com/v1",
                 name: str = "anthropic", client=None):
        super().__init__(client)
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.name = name

    def _headers(self) -> Dict[str, str]:
        return {"Content-Type": "application/json", "x-api-key": self.api_key or "",
                "anthropic-version": self.API_VERSION}

    @staticmethod
    def _part(part) -> dict:
        if isinstance(part, str):
            return {"type": "text", "text": part}
        if part.get("type") == "image_url":
            url = part["image_url"]["url"] if isinstance(part["image_url"], dict) else part["image_url"]
            if url.startswith("data:"):
                header, data = url.split(",", 1)
                media_type = header[5:].split(";")[0] or "image/png"
                return {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                                    "data": data}}
            return {"type": "image", "source": {"type": "url", "url": url}}
        return part

    @classmethod
    def convert_messages(cls, messages: Messages) -> Tuple[str, Messages]:
        """OpenAI-shape messages -> (system prompt, Anthropic messages)."""
        system: List[str] = []
        out: Messages = []
        for m in messages:
            content = m.get("content")
            if m.get("role") == "system":
                system.append(content if isinstance(content, str) else
                              "".join(p.get("text", "") for p in content))
                continue
            role = "assistant" if m.get("role") == "assistant" else "user"
            if isinstance(content, list):
                content = [cls._part(p) for p in content]
            out.append({"role": role, "content": content})
        return "\n\n".join(system), out

    def build_payload(self, messages: Messages, model: str, temperature: Optional[float] = None,
                      images: Optional[Sequence[str]] = None, stream: bool = False,
                      max_tokens: Optional[int] = None) -> dict:
        system, converted = self.convert_messages(attach_images(messages, images))
        payload = {"model": model, "messages": converted,
                   "max_tokens": int(max_tokens or self.DEFAULT_MAX_TOKENS)}
        if system:
            payload["system"] = system
        if temperature is not None:
            payload["temperature"] = min(float(temperature), 1.0)
        if stream:
            payload["stream"] = True
        return payload

    def chat(self, messages, model, temperature=None, images=None, stream=False,
             on_delta=None, max_tokens=None, reasoning_effort=None) -> str:
        _check(messages, model)
        payload = self.build_payload(messages, model, temperature, images, stream, max_tokens)
        url = f"{self.base_url}/messages"
        if stream:
            def extract(event):
                delta = event.get("delta") or {}
                if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                    return delta.get("text")
                return None
            return self._stream(url, payload, extract, on_delta)

        data = self._post(url, payload)
        if "content" not in data:
            raise InvalidResponseError("Invalid API response: missing 'content' field")
        return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")

    def list_models(self) -> List[str]:
        return [m["id"] for m in self._get(f"{self.base_url}/models").get("data", []) if "id" in m]


# --- factory ----------------------------------------------------------------

def provider_api_key(name: Optional[str] = None) -> Optional[str]:
    """The key for provider ``name`` (default: the active one), or None."""
    from .. import config
    from ..secrets import get_provider_key
    # BU186: environment variable first, then the credential store (Settings > AI).
    return get_provider_key(name or config.get_ai_provider())


def get_provider(name: Optional[str] = None, api_key: Optional[str] = None,
                 chat_url: Optional[str] = None, client=None) -> Provider:
    """Build provider ``name`` (default: ``config.get_ai_provider()``)."""
    from .. import config
    from ..secrets import MISSING_KEY_MESSAGE
    name = name or config.get_ai_provider()
    if name not in config.AI_PROVIDERS:
        raise ProviderError(f"Unknown AI provider '{name}'.")
    spec = config.AI_PROVIDERS[name]
    if api_key is None:
        api_key = provider_api_key(name)
    if spec.get("needs_key", True) and not api_key:
        if name == "openrouter":
            raise MissingAPIKeyError(MISSING_KEY_MESSAGE)
        raise MissingAPIKeyError(
            f"No API key for {spec.get('label', name)}. Add it in Settings > AI "
            "or choose another AI service.")
    base_url = config.get_ai_base_url(name)
    if spec["kind"] == "anthropic":
        return AnthropicProvider(api_key, base_url=base_url, name=name, client=client)
    if name == "openrouter":
        return OpenAICompatibleProvider(
            base_url, api_key, name=name,
            chat_url=chat_url or os.getenv("OPENROUTER_API_URL"),
            extra_headers={"HTTP-Referer": "https://github.com/chronicle",
                           "X-Title": "Chronicle Assistant"},
            provider_routing=config.MODEL_PROVIDER_ROUTING, client=client)
    return OpenAICompatibleProvider(base_url, api_key, name=name, chat_url=chat_url, client=client)
