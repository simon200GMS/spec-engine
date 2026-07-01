"""Voice Studio models.

VoiceProject  — standalone voice project (not tied to a Product).
VoicePrompt   — one voice line; linked to either a Product or a VoiceProject.
VoiceAudio    — generated MP3 stored as BinaryField.
VoiceSettings — TTS configuration per Product or VoiceProject.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models

from specs.models import Product


class VoiceProject(models.Model):
    """A standalone voice project — no Product required."""

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="voice_projects"
    )
    gen_status = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.name

    @property
    def voice_prompts(self):
        return self.prompts

    @property
    def title(self):
        return self.name


class VoiceSettings(models.Model):
    """TTS configuration — linked to either a Product or a VoiceProject."""

    project = models.OneToOneField(
        Product, null=True, blank=True,
        on_delete=models.CASCADE, related_name="voice_settings"
    )
    voice_project = models.OneToOneField(
        VoiceProject, null=True, blank=True,
        on_delete=models.CASCADE, related_name="settings"
    )
    provider = models.CharField(max_length=32, default="mock")
    api_key = models.CharField(max_length=256, blank=True)
    default_voice_id = models.CharField(max_length=128, blank=True)
    default_voice_name = models.CharField(max_length=128, blank=True)
    stability = models.FloatField(default=0.3)
    similarity_boost = models.FloatField(default=0.75)
    style = models.FloatField(default=0.5)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    PROVIDER_CHOICES = [
        ("mock", "Mock (offline dev)"),
        ("elevenlabs", "ElevenLabs"),
    ]

    class Meta:
        verbose_name = "Voice settings"
        verbose_name_plural = "Voice settings"

    def __str__(self):
        owner = self.project or self.voice_project or "unknown"
        return f"Voice settings for {owner} ({self.provider})"

    def get_provider_display(self):
        return dict(self.PROVIDER_CHOICES).get(self.provider, self.provider)


class VoicePrompt(models.Model):
    """A single voice prompt line."""

    project = models.ForeignKey(
        Product, null=True, blank=True,
        on_delete=models.CASCADE, related_name="voice_prompts"
    )
    voice_project = models.ForeignKey(
        VoiceProject, null=True, blank=True,
        on_delete=models.CASCADE, related_name="prompts"
    )
    game = models.CharField(max_length=200, blank=True)
    category = models.CharField(max_length=200, blank=True)
    prompt_key = models.CharField(max_length=300, blank=True)
    prompt_text = models.TextField()
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    voice_id_override = models.CharField(max_length=128, blank=True)
    voice_name_override = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "game", "category", "prompt_key"]

    def __str__(self):
        return f"[{self.game}/{self.category}] {self.prompt_key}"

    def _voice_settings(self):
        if self.project_id:
            return getattr(self.project, "voice_settings", None)
        if self.voice_project_id:
            return getattr(self.voice_project, "settings", None)
        return None

    @property
    def effective_voice_id(self) -> str:
        if self.voice_id_override:
            return self.voice_id_override
        vs = self._voice_settings()
        return vs.default_voice_id if vs else ""

    @property
    def effective_voice_name(self) -> str:
        if self.voice_name_override:
            return self.voice_name_override
        vs = self._voice_settings()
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
