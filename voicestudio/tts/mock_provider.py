"""Mock TTS provider — generates a minimal valid MP3 for offline development."""

from __future__ import annotations

import struct

from .base import TTSProvider, VoiceOption

# Minimal silent MP3 frame (128 kbps, 44100 Hz, stereo, 1 frame ≈ 26 ms)
# ID3v2 tag + one valid MPEG1 Layer3 frame so browsers accept it as audio/mpeg.
_SILENT_MP3_HEX = (
    "494433030000000000"        # ID3v2.3 header, no content
    "fffb9000"                  # MPEG1 Layer3 frame header (128kbps, 44100Hz, stereo)
    + "00" * 413                # 413 zero bytes (one silent frame payload)
)


def _make_mp3(text: str) -> bytes:
    """Return a minimal silent MP3. Length varies with text length so each file differs."""
    base = bytes.fromhex(_SILENT_MP3_HEX.replace(" ", ""))
    # Repeat frames proportional to word count (simulate duration)
    words = max(1, len(text.split()))
    frame = bytes.fromhex("fffb9000" + "00" * 413)
    return base + frame * min(words, 50)


_MOCK_VOICES = [
    VoiceOption("mock-rachel", "Rachel (Mock)", "Calm female voice", {"gender": "female"}),
    VoiceOption("mock-adam", "Adam (Mock)", "Neutral male voice", {"gender": "male"}),
    VoiceOption("mock-bella", "Bella (Mock)", "Expressive female voice", {"gender": "female"}),
    VoiceOption("mock-sam", "Sam (Mock)", "Young neutral voice", {"gender": "neutral"}),
]


class MockTTSProvider(TTSProvider):
    name = "mock"

    def synthesize(self, text: str, voice_id: str, **kwargs) -> bytes:
        return _make_mp3(text)

    def list_voices(self) -> list[VoiceOption]:
        return list(_MOCK_VOICES)
