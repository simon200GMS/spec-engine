"""Abstract TTS provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class TTSError(RuntimeError):
    """Raised when a TTS provider fails."""


@dataclass
class VoiceOption:
    voice_id: str
    name: str
    description: str = ""
    labels: dict = None

    def __post_init__(self):
        if self.labels is None:
            self.labels = {}


class TTSProvider(ABC):
    name: str = "base"

    @abstractmethod
    def synthesize(self, text: str, voice_id: str, **kwargs) -> bytes:
        """Synthesize text to MP3 bytes.

        Args:
            text: The text to synthesize.
            voice_id: Provider-specific voice identifier.
            **kwargs: Provider-specific settings (stability, similarity_boost, etc.)

        Returns:
            Raw MP3 audio bytes.

        Raises:
            TTSError: If synthesis fails.
        """
        raise NotImplementedError

    @abstractmethod
    def list_voices(self) -> list[VoiceOption]:
        """Return available voices for this provider."""
        raise NotImplementedError
