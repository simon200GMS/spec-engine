"""Anthropic (Claude) provider.

Uses prompt caching on the (large, static) system prompt so repeated generations
in a session are cheaper and faster.
"""

from __future__ import annotations

from django.conf import settings

from . import register
from .base import LLMError, LLMProvider


@register("anthropic")
class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self):
        if not settings.ANTHROPIC_API_KEY:
            raise LLMError(
                "ANTHROPIC_API_KEY is not set. Set it in your environment or use "
                "LLM_PROVIDER=mock for offline development."
            )
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise LLMError("The 'anthropic' package is not installed.") from exc

        self._client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        self._model = settings.ANTHROPIC_MODEL

    @property
    def model_name(self) -> str:
        return self._model

    def complete(self, *, system: str, user: str, max_tokens: int = 4096) -> str:
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=max_tokens,
                system=[
                    {
                        "type": "text",
                        "text": system,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": user}],
            )
        except Exception as exc:  # pragma: no cover - network/SDK errors
            raise LLMError(f"Anthropic API call failed: {exc}") from exc

        self.last_stop_reason = getattr(message, "stop_reason", "") or ""
        parts = [block.text for block in message.content if block.type == "text"]
        text = "".join(parts).strip()
        if not text:
            raise LLMError("Anthropic returned an empty response.")
        return text
