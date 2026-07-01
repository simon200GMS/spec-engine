"""Voice Studio models.

VoicePrompt  — one row from the imported Excel spreadsheet.
VoiceAudio   — generated MP3 audio stored as BinaryField (same pattern as ProductRender).
VoiceSettings — per-project voice configuration (default voice, provider).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from specs.models import Product


class VoiceSettings(models.Model):
    """Per-project TTS configuration."""

    project = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="voice_settings"
    )
    provider = models.CharField(max_length=32, default="mock")
    default_voice_id = models.CharField(max_length=128, blank=True)
    default_voice_name = models.CharField(max_length=128, blank=True)
    stability = models.FloatField(default=0.5)
    similarity_boost = models.FloatField(default=0.75)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Voice settings"
        verbose_name_plural = "Voice settings"

    def __str__(self):
        return f"Voice settings for {self.project} ({self.provider})"


class VoicePrompt(models.Model):
    """A single voice prompt row imported from Excel."""

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="voice_prompts"
    )
    game = models.CharField(max_length=200, blank=True)
    category = models.CharField(max_length=200, blank=True)
    prompt_key = models.CharField(max_length=300, blank=True)
    prompt_text = models.TextField()
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    # Per-prompt voice override (empty = use project default)
    voice_id_override = models.CharField(max_length=128, blank=True)
    voice_name_override = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "game", "category", "prompt_key"]

    def __str__(self):
        return f"[{self.game}/{self.category}] {self.prompt_key}"

    @property
    def effective_voice_id(self) -> str:
        if self.voice_id_override:
            return self.voice_id_override
        vs = getattr(self.project, "voice_settings", None)
        return vs.default_voice_id if vs else ""

    @property
    def effective_voice_name(self) -> str:
        if self.voice_name_override:
            return self.voice_name_override
        vs = getattr(self.project, "voice_settings", None)
        return vs.default_voice_name if vs else ""

    @property
    def latest_audio(self) -> "VoiceAudio | None":
        return self.audio_files.order_by("-generated_at").first()

    @property
    def status(self) -> str:
        audio = self.latest_audio
        if audio is None:
            return "missing"
        return audio.status


class VoiceAudio(models.Model):
    """Generated MP3 stored in the database (BinaryField, no filesystem needed)."""

    STATUS_MISSING = "missing"
    STATUS_GENERATED = "generated"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_GENERATED, "Generated"),
        (STATUS_FAILED, "Failed"),
    ]

    prompt = models.ForeignKey(
        VoicePrompt, on_delete=models.CASCADE, related_name="audio_files"
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_GENERATED)
    voice_id = models.CharField(max_length=128, blank=True)
    voice_name = models.CharField(max_length=128, blank=True)
    audio_data = models.BinaryField(blank=True)
    file_size_bytes = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self):
        return f"Audio for {self.prompt} ({self.status})"
