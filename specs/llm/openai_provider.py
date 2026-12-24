"""OpenAI provider.

Optional — only used when LLM_PROVIDER=openai. The `openai` package is imported
lazily so it is not a hard dependency of the project.
"""

from __future__ import annotations

from django.conf import settings

from . import register
from .base import LLMError, LLMProvider


@register("openai")
class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self):
        if not settings.OPENAI_API_KEY:
            raise LLMError(
                "OPENAI_API_KEY is not set. Set it in your environment or use "
                "LLM_PROVIDER=mock for offline development."
            )
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise LLMError(
                "The 'openai' package is not installed. Run: pip install openai"
            ) from exc

        self._client = OpenAI(api_key=settings.OPENAI_API_KEY)
        self._model = settings.OPENAI_MODEL

    @property
    def model_name(self) -> str:
        return self._model

    def complete(self, *, system: str, user: str, max_tokens: int = 4096) -> str:
        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
        except Exception as exc:  # pragma: no cover - network/SDK errors
            raise LLMError(f"OpenAI API call failed: {exc}") from exc

        self.last_stop_reason = "max_tokens" if getattr(resp.choices[0], "finish_reason", "") == "length" else ""
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            raise LLMError("OpenAI returned an empty response.")
        return text
