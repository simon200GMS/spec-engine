"""Voice Studio views."""

from __future__ import annotations

import json
import logging

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import role_required
from engineering import services as eng_services
from specs.models import Product

from . import script_generator, services
from .models import VoiceAudio, VoicePrompt, VoiceSettings
from .tts import TTSError, get_provider

logger = logging.getLogger(__name__)

WORKSPACE = ("can_engineer", "is_owner", "is_admin")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_project(user, pk):
    return eng_services.get_project_or_404(user, pk)


def _project_ctx(request, pk):
    project = _get_project(request.user, pk)
    progress = eng_services.project_progress(project)
    return project, {"project": project, "progress": progress}


# ---------------------------------------------------------------------------
# Main studio page
# ---------------------------------------------------------------------------

@role_required(*WORKSPACE)
def studio(request, pk):
    project, ctx = _project_ctx(request, pk)

    vs, _ = VoiceSettings.objects.get_or_create(project=project)

    # All prompts with their latest audio status
    prompts = list(
        project.voice_prompts.prefetch_related("audio_files").order_by("order", "game", "category", "prompt_key")
    )

    # Stats
    total = len(prompts)
    generated = sum(1 for p in prompts if p.status == "generated")
    failed    = sum(1 for p in prompts if p.status == "failed")
    missing   = total - generated - failed

    # Group by game for display
    groups: dict[str, dict[str, list]] = {}
    for p in prompts:
        g = p.game or "General"
        c = p.category or "Uncategorized"
        groups.setdefault(g, {}).setdefault(c, []).append(p)

    # Available voices for the settings panel
    voices = []
    try:
        provider = get_provider(vs.provider)
        voices = provider.list_voices()
    except Exception as exc:
        logger.warning("Could not list voices: %s", exc)

    ctx.update({
        "active": "voicestudio",
        "vs": vs,
        "prompts": prompts,
        "groups": groups,
        "total": total,
        "generated": generated,
        "failed": failed,
        "missing": missing,
        "voices": voices,
    })
    return render(request, "voicestudio/studio.html", ctx)


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@require_POST
@role_required("can_engineer", "is_admin")
def save_settings(request, pk):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied

    vs, _ = VoiceSettings.objects.get_or_create(project=project)
    vs.provider         = request.POST.get("provider", "mock")
    vs.default_voice_id   = request.POST.get("voice_id", "")
    vs.default_voice_name = request.POST.get("voice_name", "")
    try:
        vs.stability        = float(request.POST.get("stability", 0.5))
        vs.similarity_boost = float(request.POST.get("similarity_boost", 0.75))
    except (TypeError, ValueError):
        pass
    vs.updated_by = request.user
    vs.save()
    messages.success(request, f"Voice settings saved — using {vs.provider} / {vs.default_voice_name or 'no voice selected'}.")
    return redirect("voicestudio:studio", pk=pk)


# ---------------------------------------------------------------------------
# Excel import
# ---------------------------------------------------------------------------

@require_POST
@role_required("can_engineer", "is_admin")
def import_prompts(request, pk):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied

    uploaded = request.FILES.get("excel_file")
    if not uploaded:
        messages.error(request, "No file uploaded.")
        return redirect("voicestudio:studio", pk=pk)

    col_map = {
        "game":        _col_idx(request.POST.get("col_game", "0")),
        "category":    _col_idx(request.POST.get("col_category", "1")),
        "prompt_key":  _col_idx(request.POST.get("col_key", "2")),
        "prompt_text": _col_idx(request.POST.get("col_text", "3")),
        "notes":       _col_idx(request.POST.get("col_notes", "4")),
    }

    try:
        created, updated = services.import_from_excel(project, uploaded, col_map)
        messages.success(request, f"Imported {created} new prompts, updated {updated} existing.")
    except Exception as exc:
        logger.exception("Excel import failed for project %s", pk)
        messages.error(request, f"Import failed: {exc}")

    return redirect("voicestudio:studio", pk=pk)


def _col_idx(val) -> int:
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Prompt editing
# ---------------------------------------------------------------------------

@require_POST
@role_required("can_engineer", "is_admin")
def update_prompt(request, pk, prompt_id):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied

    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, project=project)
    new_text = request.POST.get("prompt_text", "").strip()
    if new_text:
        prompt.prompt_text = new_text
    prompt.voice_id_override   = request.POST.get("voice_id_override", "").strip()
    prompt.voice_name_override = request.POST.get("voice_name_override", "").strip()
    prompt.save()
    messages.success(request, f"Prompt '{prompt.prompt_key}' updated.")
    return redirect("voicestudio:studio", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def delete_prompt(request, pk, prompt_id):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, project=project)
    prompt.delete()
    messages.success(request, "Prompt deleted.")
    return redirect("voicestudio:studio", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def clear_all_prompts(request, pk):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    n, _ = project.voice_prompts.all().delete()
    messages.success(request, f"Cleared {n} prompts.")
    return redirect("voicestudio:studio", pk=pk)


# ---------------------------------------------------------------------------
# Single-prompt generation
# ---------------------------------------------------------------------------

@require_POST
@role_required("can_engineer", "is_admin")
def generate_single(request, pk, prompt_id):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied

    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, project=project)
    audio = services.generate_one(prompt, request.user)
    if audio.status == VoiceAudio.STATUS_GENERATED:
        messages.success(request, f"Generated '{prompt.prompt_key or prompt.prompt_text[:40]}'.")
    else:
        messages.error(request, f"Generation failed: {audio.error_message}")
    return redirect("voicestudio:studio", pk=pk)


# ---------------------------------------------------------------------------
# Generate-all SSE stream
# ---------------------------------------------------------------------------

@role_required(*WORKSPACE)
def generate_all_stream(request, pk):
    """SSE endpoint — generates all missing prompts and streams progress.

    GET request; authentication via session cookie (sent automatically by
    EventSource). Safe for internal tools with session auth.
    """
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied

    only_missing = request.GET.get("only_missing", "1") != "0"

    def event_stream():
        try:
            for progress in services.generate_all(project, request.user, only_missing=only_missing):
                data = json.dumps(progress)
                yield f"data: {data}\n\n"
        except Exception as exc:
            logger.exception("generate_all_stream error for project %s", pk)
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
        yield "data: {\"done\": true}\n\n"

    resp = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"   # Disable Nginx buffering on Railway
    return resp


# ---------------------------------------------------------------------------
# Audio serving
# ---------------------------------------------------------------------------

@require_GET
@role_required(*WORKSPACE)
def serve_audio(request, pk, audio_id):
    """Stream a stored MP3 to the browser (inline playback)."""
    project = _get_project(request.user, pk)
    audio = get_object_or_404(VoiceAudio, pk=audio_id, prompt__project=project)
    if audio.status != VoiceAudio.STATUS_GENERATED or not audio.audio_data:
        return HttpResponse(status=404)

    resp = HttpResponse(bytes(audio.audio_data), content_type="audio/mpeg")
    resp["Content-Length"] = audio.file_size_bytes
    resp["Accept-Ranges"] = "bytes"
    return resp


@require_GET
@role_required(*WORKSPACE)
def download_audio(request, pk, audio_id):
    """Download a single MP3 file."""
    project = _get_project(request.user, pk)
    audio = get_object_or_404(VoiceAudio, pk=audio_id, prompt__project=project)
    if audio.status != VoiceAudio.STATUS_GENERATED or not audio.audio_data:
        return HttpResponse(status=404)

    filename = _safe_filename(audio.prompt.prompt_key or f"prompt_{audio.prompt_id}") + ".mp3"
    resp = HttpResponse(bytes(audio.audio_data), content_type="audio/mpeg")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


@require_GET
@role_required(*WORKSPACE)
def download_zip(request, pk):
    """Download all generated MP3s as a ZIP organized by Game/Category."""
    project = _get_project(request.user, pk)
    try:
        zip_bytes = services.build_zip(project)
    except Exception as exc:
        logger.exception("ZIP build failed for project %s", pk)
        messages.error(request, f"ZIP export failed: {exc}")
        return redirect("voicestudio:studio", pk=pk)

    safe_title = _safe_filename(str(project.title or f"project_{pk}"))
    resp = HttpResponse(zip_bytes, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{safe_title}_voices.zip"'
    return resp


# ---------------------------------------------------------------------------
# Voice list API (for dynamic voice picker)
# ---------------------------------------------------------------------------

@require_GET
@role_required(*WORKSPACE)
def list_voices_api(request, pk):
    project = _get_project(request.user, pk)
    vs, _ = VoiceSettings.objects.get_or_create(project=project)
    provider_name = request.GET.get("provider", vs.provider)
    try:
        provider = get_provider(provider_name)
        voices = [{"voice_id": v.voice_id, "name": v.name, "description": v.description} for v in provider.list_voices()]
        return JsonResponse({"voices": voices})
    except TTSError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


# ---------------------------------------------------------------------------
# AI Script Generator SSE stream
# ---------------------------------------------------------------------------

@role_required(*WORKSPACE)
def generate_script_stream(request, pk):
    """SSE endpoint — calls LLM to generate a complete voice script and streams progress."""
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied

    def event_stream():
        try:
            for progress in script_generator.generate_script(project, request.user):
                yield f"data: {json.dumps(progress)}\n\n"
        except Exception as exc:
            logger.exception("generate_script_stream error for project %s", pk)
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
        yield "data: {\"done\": true}\n\n"

    resp = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


def _safe_filename(s: str) -> str:
    import re
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s)[:80].strip("_") or "audio"
