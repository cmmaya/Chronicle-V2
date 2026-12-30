"""Chat client used by every AI feature.

Kept under its historical name: since BU185 it delegates to the configured AI
provider (``src/ai/providers.py``; OpenRouter by default), so callers work
unchanged with OpenRouter, OpenAI, Anthropic or a local model server.
"""
import asyncio
import logging
from typing import Callable, Dict, List, Optional, Sequence

from ..ai import providers
from ..ai.providers import (  # noqa: F401 - re-exported for callers and tests
    APIRequestError,
    InvalidResponseError,
    MissingAPIKeyError,
    get_shared_client as _get_shared_client,
)
from .. import config as _config
from ..config import get_ai_provider, get_selected_model

logger = logging.getLogger(__name__)

# Historical name of the base error.
OpenRouterClientError = providers.ProviderError


class OpenRouterClient:
    """Chat client for the active AI provider.

    ``task`` ("summary", "assistant", "live_answer", "live_detector", "vision")
    lets a per-task model from ``config.TASK_MODELS`` override ``model``.
    """

    DEFAULT_TEMPERATURE = 0.7

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        api_url: Optional[str] = None,
        provider: Optional[str] = None,
        task: Optional[str] = None,
    ):
        self.provider = providers.get_provider(provider or get_ai_provider(),
                                               api_key=api_key, chat_url=api_url)
        self.api_key = self.provider.api_key
        self.model = (_config.TASK_MODELS.get(task) if task else None) or model
        self.temperature = temperature if temperature is not None else self.DEFAULT_TEMPERATURE
        self.api_url = getattr(self.provider, "chat_url", None) or getattr(self.provider, "base_url", None)

    def _model(self, model: Optional[str]) -> Optional[str]:
        return model or self.model or get_selected_model()

    def chat(
        self,
        messages: List[Dict],
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        images: Optional[Sequence[str]] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Send a chat completion request and return the response text (synchronous).

        ``max_tokens`` caps the reply. The OpenRouter provider defaults to
        4096 when omitted, avoiding a reservation for the full model window.
        Short calls (the question detector) should pass a smaller explicit cap."""
        return self.provider.chat(
            messages, self._model(model),
            temperature if temperature is not None else self.temperature, images=images,
            max_tokens=max_tokens)

    async def chat_async(
        self,
        messages: List[Dict],
        model: Optional[str] = None,
        temperature: Optional[float] = None,
    ) -> str:
        """``chat`` off the event loop, on the shared pooled connection."""
        return await asyncio.to_thread(self.chat, messages, model, temperature)

    def chat_stream(
        self,
        messages: List[Dict],
        on_delta: Optional[Callable[[str], None]] = None,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
    ) -> str:
        """Stream a chat completion; return the whole text.

        ``on_delta`` is called with each text fragment, on the calling thread,
        as it arrives. ``reasoning_effort`` ("low" etc.) asks OpenRouter
        reasoning models to think less; other providers ignore it.
        """
        return self.provider.chat(
            messages, self._model(model),
            temperature if temperature is not None else self.temperature,
            stream=True, on_delta=on_delta, max_tokens=max_tokens,
            reasoning_effort=reasoning_effort)

    async def chat_stream_async(self, *args, **kwargs) -> str:
        """``chat_stream`` off the event loop (``on_delta`` fires on the worker thread)."""
        return await asyncio.to_thread(self.chat_stream, *args, **kwargs)
