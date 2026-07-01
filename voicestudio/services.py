"""Voice Studio business logic — import, generate, export."""

from __future__ import annotations

import io
import zipfile
from typing import Iterator

from .models import VoiceAudio, VoicePrompt, VoiceSettings
from .tts import TTSError, get_provider


# ---------------------------------------------------------------------------
# Excel import
# ---------------------------------------------------------------------------

def import_from_excel(project, file_obj, column_map: dict) -> tuple[int, int]:
    """Parse an Excel file and upsert VoicePrompts for the project.

    column_map keys (0-based column indices):
      game, category, prompt_key, prompt_text, notes

    Returns (created, updated).
    """
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("openpyxl is required for Excel import. Add it to requirements.txt.") from exc

    wb = openpyxl.load_workbook(file_obj, read_only=True, data_only=True)
    ws = wb.active

    col_game     = column_map.get("game", 0)
    col_category = column_map.get("category", 1)
    col_key      = column_map.get("prompt_key", 2)
    col_text     = column_map.get("prompt_text", 3)
    col_notes    = column_map.get("notes", 4)

    created = updated = 0
    order = 0

    for row in ws.iter_rows(min_row=2, values_only=True):
        text = str(row[col_text] or "").strip() if len(row) > col_text else ""
        if not text:
            continue

        game     = str(row[col_game] or "").strip()     if len(row) > col_game     else ""
        category = str(row[col_category] or "").strip() if len(row) > col_category else ""
        key      = str(row[col_key] or "").strip()      if len(row) > col_key      else ""
        notes    = str(row[col_notes] or "").strip()    if len(row) > col_notes    else ""

        # Upsert: match by project + game + category + key (or text if key empty)
        lookup = {"project": project, "game": game, "category": category, "prompt_key": key} if key else {"project": project, "prompt_text": text}
        defaults = {"prompt_text": text, "notes": notes, "order": order}
        if key:
            defaults["game"] = game
            defaults["category"] = category

        obj, was_created = VoicePrompt.objects.update_or_create(**lookup, defaults=defaults)
        if was_created:
            created += 1
        else:
            updated += 1
        order += 1

    wb.close()
    return created, updated


# ---------------------------------------------------------------------------
# Voice generation
# ---------------------------------------------------------------------------

def _get_settings(project) -> VoiceSettings:
    vs, _ = VoiceSettings.objects.get_or_create(project=project)
    return vs


def generate_one(prompt: VoicePrompt, user) -> VoiceAudio:
    """Generate audio for a single VoicePrompt. Returns the VoiceAudio record."""
    vs = _get_settings(prompt.project)
    provider = get_provider(vs.provider)

    voice_id = prompt.effective_voice_id
    voice_name = prompt.effective_voice_name

    try:
        audio_bytes = provider.synthesize(
            text=prompt.prompt_text,
            voice_id=voice_id,
            stability=vs.stability,
            similarity_boost=vs.similarity_boost,
        )
        return VoiceAudio.objects.create(
            prompt=prompt,
            status=VoiceAudio.STATUS_GENERATED,
            voice_id=voice_id,
            voice_name=voice_name,
            audio_data=audio_bytes,
            file_size_bytes=len(audio_bytes),
            generated_by=user,
        )
    except TTSError as exc:
        return VoiceAudio.objects.create(
            prompt=prompt,
            status=VoiceAudio.STATUS_FAILED,
            voice_id=voice_id,
            voice_name=voice_name,
            error_message=str(exc),
            generated_by=user,
        )


def generate_all(project, user, only_missing: bool = True) -> Iterator[dict]:
    """Generate audio for all prompts, yielding progress dicts after each one.

    Yields:
        {"done": int, "total": int, "prompt_id": int, "key": str,
         "status": "generated"|"failed", "error": str}
    """
    qs = project.voice_prompts.all()
    if only_missing:
        # Prompts with no generated audio
        generated_ids = VoiceAudio.objects.filter(
            prompt__project=project,
            status=VoiceAudio.STATUS_GENERATED,
        ).values_list("prompt_id", flat=True)
        qs = qs.exclude(pk__in=generated_ids)

    prompts = list(qs)
    total = len(prompts)

    for i, prompt in enumerate(prompts, 1):
        audio = generate_one(prompt, user)
        yield {
            "done": i,
            "total": total,
            "prompt_id": prompt.pk,
            "key": prompt.prompt_key or prompt.prompt_text[:40],
            "status": audio.status,
            "error": audio.error_message,
        }


# ---------------------------------------------------------------------------
# ZIP export
# ---------------------------------------------------------------------------

def build_zip(project) -> bytes:
    """Build a ZIP of all generated MP3s, organized by Game/Category/key.mp3"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for prompt in project.voice_prompts.prefetch_related("audio_files").all():
            audio = prompt.latest_audio
            if not audio or audio.status != VoiceAudio.STATUS_GENERATED:
                continue

            game_dir = _safe_name(prompt.game or "General")
            cat_dir  = _safe_name(prompt.category or "Uncategorized")
            filename = _safe_name(prompt.prompt_key or f"prompt_{prompt.pk}") + ".mp3"
            path = f"{game_dir}/{cat_dir}/{filename}"

            zf.writestr(path, bytes(audio.audio_data))

    buf.seek(0)
    return buf.read()


def _safe_name(s: str) -> str:
    """Strip characters unsafe for filesystem paths."""
    import re
    s = re.sub(r'[\\/:*?"<>|]', "_", s)
    return s.strip().strip(".")[:80] or "unnamed"
