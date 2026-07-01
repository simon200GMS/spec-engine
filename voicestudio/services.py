"""Voice Studio business logic — import, generate, export."""

from __future__ import annotations

import io
import zipfile
from typing import Iterator

from .models import VoiceAudio, VoicePrompt, VoiceSettings


# ---------------------------------------------------------------------------
# Settings helpers
# ---------------------------------------------------------------------------

def get_settings_for_product(project) -> VoiceSettings:
    vs, _ = VoiceSettings.objects.get_or_create(project=project)
    return vs


def get_settings_for_vp(voice_project) -> VoiceSettings:
    vs, _ = VoiceSettings.objects.get_or_create(voice_project=voice_project)
    return vs


def _settings_for_prompt(prompt: VoicePrompt) -> VoiceSettings | None:
    if prompt.project_id:
        return VoiceSettings.objects.filter(project=prompt.project_id).first()
    if prompt.voice_project_id:
        return VoiceSettings.objects.filter(voice_project=prompt.voice_project_id).first()
    return None


# ---------------------------------------------------------------------------
# Excel import
# ---------------------------------------------------------------------------

def import_from_excel(owner, file_obj, column_map: dict, is_voice_project: bool = False) -> tuple[int, int]:
    """Parse an Excel file and upsert VoicePrompts.

    owner          — Product instance or VoiceProject instance
    is_voice_project — True when owner is a VoiceProject
    """
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("openpyxl is required for Excel import.") from exc

    wb = openpyxl.load_workbook(file_obj, read_only=True, data_only=True)
    ws = wb.active

    col_game     = column_map.get("game", 0)
    col_category = column_map.get("category", 1)
    col_key      = column_map.get("prompt_key", 2)
    col_text     = column_map.get("prompt_text", 3)
    col_notes    = column_map.get("notes", 4)

    fk_field = "voice_project" if is_voice_project else "project"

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

        lookup = {fk_field: owner, "game": game, "category": category, "prompt_key": key} if key else {fk_field: owner, "prompt_text": text}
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

def generate_one(prompt: VoicePrompt, user) -> VoiceAudio:
    from .tts import TTSError, get_provider

    vs = _settings_for_prompt(prompt)
    provider_name = vs.provider if vs else "mock"
    stability = vs.stability if vs else 0.3
    sim_boost = vs.similarity_boost if vs else 0.75
    style = getattr(vs, "style", 0.5) if vs else 0.5
    api_key = vs.api_key if vs else ""

    provider = get_provider(provider_name, api_key=api_key)
    voice_id = prompt.effective_voice_id
    voice_name = prompt.effective_voice_name

    try:
        audio_bytes = provider.synthesize(
            text=prompt.prompt_text,
            voice_id=voice_id,
            stability=stability,
            similarity_boost=sim_boost,
            style=style,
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
    except Exception as exc:
        from .tts import TTSError
        return VoiceAudio.objects.create(
            prompt=prompt,
            status=VoiceAudio.STATUS_FAILED,
            voice_id=voice_id,
            voice_name=voice_name,
            error_message=str(exc),
            generated_by=user,
        )


def generate_all(owner, user, only_missing: bool = True, is_voice_project: bool = False) -> Iterator[dict]:
    fk_field = "voice_project" if is_voice_project else "project"
    qs = VoicePrompt.objects.filter(**{fk_field: owner})

    if only_missing:
        filter_kw = {"prompt__voice_project": owner} if is_voice_project else {"prompt__project": owner}
        generated_ids = VoiceAudio.objects.filter(
            **filter_kw, status=VoiceAudio.STATUS_GENERATED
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

def build_zip(owner, is_voice_project: bool = False) -> bytes:
    fk_field = "voice_project" if is_voice_project else "project"
    qs = VoicePrompt.objects.filter(**{fk_field: owner}).prefetch_related("audio_files")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for prompt in qs:
            audio = prompt.latest_audio
            if not audio or audio.status != VoiceAudio.STATUS_GENERATED:
                continue
            game_dir = _safe_name(prompt.game or "General")
            cat_dir  = _safe_name(prompt.category or "Uncategorized")
            filename = _safe_name(prompt.prompt_key or f"prompt_{prompt.pk}") + ".mp3"
            zf.writestr(f"{game_dir}/{cat_dir}/{filename}", bytes(audio.audio_data))

    buf.seek(0)
    return buf.read()


def _safe_name(s: str) -> str:
    import re
    s = re.sub(r'[\\/:*?"<>|]', "_", s)
    return s.strip().strip(".")[:80] or "unnamed"
