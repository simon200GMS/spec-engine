"""Pluggable LLM provider layer.

Use :func:`get_provider` to obtain the configured provider. Selection is driven
entirely by the ``LLM_PROVIDER`` setting/env var, so swapping models requires no
code changes:

    LLM_PROVIDER=mock        # offline, deterministic — the default
    LLM_PROVIDER=anthropic   # requires ANTHROPIC_API_KEY
    LLM_PROVIDER=openai      # requires OPENAI_API_KEY
"""

from __future__ import annotations

from django.conf import settings

from .base import LLMProvider, LLMError

_REGISTRY = {}


def register(name: str):
    def deco(cls):
        _REGISTRY[name] = cls
        return cls

    return deco


def get_provider(name: str | None = None) -> LLMProvider:
    """Return an instance of the configured (or named) provider."""
    name = (name or settings.LLM_PROVIDER or "mock").lower()

    # Import implementations lazily so optional SDKs are only required when used.
    from . import anthropic_provider  # noqa: F401
    from . import mock_provider  # noqa: F401
    from . import openai_provider  # noqa: F401

    try:
        cls = _REGISTRY[name]
    except KeyError as exc:
        raise LLMError(
            f"Unknown LLM provider '{name}'. Available: {', '.join(sorted(_REGISTRY))}."
        ) from exc
    return cls()


__all__ = ["get_provider", "register", "LLMProvider", "LLMError"]
