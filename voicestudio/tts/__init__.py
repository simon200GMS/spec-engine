"""TTS provider registry."""

from __future__ import annotations

from django.conf import settings

from .base import TTSError, TTSProvider, VoiceOption


def get_provider(provider_name: str | None = None, api_key: str = "") -> TTSProvider:
    """Return the configured TTS provider instance."""
    name = provider_name or getattr(settings, "TTS_PROVIDER", "mock")

    if name == "elevenlabs":
        from .elevenlabs_provider import ElevenLabsProvider
        key = api_key or getattr(settings, "ELEVENLABS_API_KEY", "")
        return ElevenLabsProvider(api_key=key)

    from .mock_provider import MockTTSProvider
    return MockTTSProvider()


__all__ = ["get_provider", "TTSProvider", "TTSError", "VoiceOption"]
