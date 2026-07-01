"""ElevenLabs TTS provider."""

from __future__ import annotations

import requests

from .base import TTSError, TTSProvider, VoiceOption

_BASE = "https://api.elevenlabs.io/v1"


class ElevenLabsProvider(TTSProvider):
    name = "elevenlabs"

    def __init__(self, api_key: str):
        if not api_key:
            raise TTSError("ElevenLabs API key is not configured.")
        self._api_key = api_key
        self._headers = {"xi-api-key": api_key, "Accept": "application/json"}

    def synthesize(self, text: str, voice_id: str, **kwargs) -> bytes:
        if not voice_id:
            raise TTSError("No voice selected. Choose a voice in Voice Settings first.")
        if not text or not text.strip():
            raise TTSError("Prompt text is empty.")

        stability = float(kwargs.get("stability", 0.3))
        similarity_boost = float(kwargs.get("similarity_boost", 0.75))
        style = float(kwargs.get("style", 0.5))

        # Hyphens cause ElevenLabs to say "dash" or produce artifacts — replace with space
        text = text.replace("-", " ")

        url = f"{_BASE}/text-to-speech/{voice_id}"
        payload = {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {
                "stability": stability,
                "similarity_boost": similarity_boost,
                "style": style,
                "use_speaker_boost": True,
            },
        }
        headers = {**self._headers, "Content-Type": "application/json", "Accept": "audio/mpeg"}

        resp = requests.post(url, json=payload, headers=headers, timeout=60)
        if resp.status_code == 401:
            raise TTSError("ElevenLabs API key is invalid.")
        if resp.status_code == 422:
            raise TTSError(f"ElevenLabs rejected the request: {resp.text[:300]}")
        if not resp.ok:
            raise TTSError(f"ElevenLabs error {resp.status_code}: {resp.text[:300]}")

        return resp.content

    def list_voices(self) -> list[VoiceOption]:
        resp = requests.get(f"{_BASE}/voices", headers=self._headers, timeout=15)
        if not resp.ok:
            raise TTSError(f"Could not fetch voices: {resp.status_code} — {resp.text[:200]}")
        data = resp.json()
        voices = []
        for v in data.get("voices", []):
            labels = v.get("labels") or {}
            desc = ", ".join(f"{k}: {val}" for k, val in labels.items()) if labels else ""
            voices.append(VoiceOption(
                voice_id=v["voice_id"],
                name=v["name"],
                description=desc,
                labels=labels,
            ))
        voices.sort(key=lambda x: x.name)
        return voices
