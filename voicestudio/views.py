"""Voice Studio views — product-linked and standalone."""

from __future__ import annotations

import json
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.permissions import role_required
from engineering import services as eng_services
from specs.models import Product

from . import script_generator, services
from .models import VoiceAudio, VoiceProject, VoicePrompt, VoiceSettings
from .tts import TTSError, get_provider

logger = logging.getLogger(__name__)

WORKSPACE = ("can_engineer", "is_owner", "is_admin")


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _get_project(user, pk):
    return eng_services.get_project_or_404(user, pk)


def _project_ctx(request, pk):
    project = _get_project(request.user, pk)
    progress = eng_services.project_progress(project)
    return project, {"project": project, "progress": progress}


def _col_idx(val) -> int:
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return 0


def _safe_filename(s: str) -> str:
    import re
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s)[:80].strip("_") or "audio"


def _studio_groups(prompts):
    groups: dict[str, dict[str, list]] = {}
    for p in prompts:
        g = p.game or "General"
        c = p.category or "Uncategorized"
        groups.setdefault(g, {}).setdefault(c, []).append(p)
    return groups


# ===========================================================================
# PRODUCT-LINKED STUDIO (existing behaviour, unchanged URLs)
# ===========================================================================

@role_required(*WORKSPACE)
def studio(request, pk):
    project, ctx = _project_ctx(request, pk)
    vs = services.get_settings_for_product(project)

    prompts = list(
        project.voice_prompts.prefetch_related("audio_files")
        .order_by("order", "game", "category", "prompt_key")
    )
    total     = len(prompts)
    generated = sum(1 for p in prompts if p.status == "generated")
    failed    = sum(1 for p in prompts if p.status == "failed")
    missing   = total - generated - failed
    groups    = _studio_groups(prompts)

    voices = []
    try:
        provider = get_provider(vs.provider, api_key=vs.api_key)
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
        # URL helpers for template
        "url_settings":          f"/workspace/p/{pk}/voice/settings/",
        "url_import":            f"/workspace/p/{pk}/voice/import/",
        "url_clear":             f"/workspace/p/{pk}/voice/clear/",
        "url_gen_all_stream":    f"/workspace/p/{pk}/voice/generate/all/stream/",
        "url_gen_script":        f"/workspace/p/{pk}/voice/generate/script/stream/",
        "url_gen_script_status": "",
        "url_bulk_update":       "",
        "url_download_zip":      f"/workspace/p/{pk}/voice/download/zip/",
        "url_list_voices":       f"/workspace/p/{pk}/voice/api/voices/",
        "url_prompt_base":       f"/workspace/p/{pk}/voice/prompt/",
        "url_audio_base":        f"/workspace/p/{pk}/voice/audio/",
    })
    return render(request, "voicestudio/studio.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def save_settings(request, pk):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    vs = services.get_settings_for_product(project)
    _apply_settings_post(vs, request.POST)
    messages.success(request, f"Voice settings saved — using {vs.provider} / {vs.default_voice_name or 'no voice selected'}.")
    return redirect("voicestudio:studio", pk=pk)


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

    col_map = _col_map_from_post(request.POST)
    try:
        created, updated = services.import_from_excel(project, uploaded, col_map, is_voice_project=False)
        messages.success(request, f"Imported {created} new prompts, updated {updated} existing.")
    except Exception as exc:
        logger.exception("Excel import failed for project %s", pk)
        messages.error(request, f"Import failed: {exc}")
    return redirect("voicestudio:studio", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def update_prompt(request, pk, prompt_id):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, project=project)
    _apply_prompt_update(prompt, request.POST)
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


@require_POST
@role_required("can_engineer", "is_admin")
def generate_single(request, pk, prompt_id):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, project=project)
    audio = services.generate_one(prompt, request.user)
    if request.headers.get("X-Requested-With") == "fetch":
        if audio.status == VoiceAudio.STATUS_GENERATED:
            return JsonResponse({"ok": True, "audio_id": audio.pk, "serve_url": f"/workspace/p/{pk}/voice/audio/{audio.pk}/serve/", "download_url": f"/workspace/p/{pk}/voice/audio/{audio.pk}/download/", "size": audio.file_size_bytes})
        return JsonResponse({"ok": False, "error": audio.error_message}, status=400)
    if audio.status == VoiceAudio.STATUS_GENERATED:
        messages.success(request, f"Generated '{prompt.prompt_key or prompt.prompt_text[:40]}'.")
    else:
        messages.error(request, f"Generation failed: {audio.error_message}")
    return redirect("voicestudio:studio", pk=pk)


@role_required(*WORKSPACE)
def generate_all_stream(request, pk):
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    only_missing = request.GET.get("only_missing", "1") != "0"

    def event_stream():
        try:
            for progress in services.generate_all(project, request.user, only_missing=only_missing, is_voice_project=False):
                yield f"data: {json.dumps(progress)}\n\n"
        except Exception as exc:
            logger.exception("generate_all_stream error for project %s", pk)
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
        yield 'data: {"done": true}\n\n'

    resp = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@require_POST
@role_required(*WORKSPACE)
def generate_script_stream(request, pk):
    """Start script generation in background thread; browser polls /status/ for result."""
    project = _get_project(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    script_generator.start_generate_script(project, request.user)
    return JsonResponse({"started": True})


@require_GET
@role_required(*WORKSPACE)
def serve_audio(request, pk, audio_id):
    project = _get_project(request.user, pk)
    audio = get_object_or_404(VoiceAudio, pk=audio_id, prompt__project=project)
    return _serve_audio_response(audio)


@require_GET
@role_required(*WORKSPACE)
def download_audio(request, pk, audio_id):
    project = _get_project(request.user, pk)
    audio = get_object_or_404(VoiceAudio, pk=audio_id, prompt__project=project)
    filename = _safe_filename(audio.prompt.prompt_key or f"prompt_{audio.prompt_id}") + ".mp3"
    return _download_audio_response(audio, filename)


@require_GET
@role_required(*WORKSPACE)
def download_zip(request, pk):
    project = _get_project(request.user, pk)
    try:
        zip_bytes = services.build_zip(project, is_voice_project=False)
    except Exception as exc:
        logger.exception("ZIP build failed for project %s", pk)
        messages.error(request, f"ZIP export failed: {exc}")
        return redirect("voicestudio:studio", pk=pk)
    safe_title = _safe_filename(str(project.title or f"project_{pk}"))
    resp = HttpResponse(zip_bytes, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{safe_title}_voices.zip"'
    return resp


@require_GET
@role_required(*WORKSPACE)
def list_voices_api(request, pk):
    project = _get_project(request.user, pk)
    vs = services.get_settings_for_product(project)
    return _list_voices_response(request, vs)


# ===========================================================================
# STANDALONE VOICE STUDIO
# ===========================================================================

@login_required
def sa_list(request):
    """List all standalone voice projects for the current user."""
    projects = VoiceProject.objects.filter(created_by=request.user)
    return render(request, "voicestudio/sa_list.html", {"vs_projects": projects, "active_nav": "voicestudio"})


@require_POST
@login_required
def sa_create(request):
    name = request.POST.get("name", "").strip()
    if not name:
        messages.error(request, "Project name is required.")
        return redirect("voicestudio:sa_list")
    vp = VoiceProject.objects.create(name=name, description=request.POST.get("description", "").strip(), created_by=request.user)
    return redirect("voicestudio:sa_studio", vpk=vp.pk)


@require_POST
@login_required
def sa_delete(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    vp.delete()
    messages.success(request, "Voice project deleted.")
    return redirect("voicestudio:sa_list")


@login_required
def sa_studio(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    vs = services.get_settings_for_vp(vp)

    prompts = list(
        vp.prompts.prefetch_related("audio_files")
        .order_by("order", "game", "category", "prompt_key")
    )
    total     = len(prompts)
    generated = sum(1 for p in prompts if p.status == "generated")
    failed    = sum(1 for p in prompts if p.status == "failed")
    missing   = total - generated - failed
    groups    = _studio_groups(prompts)

    voices = []
    try:
        provider = get_provider(vs.provider, api_key=vs.api_key)
        voices = provider.list_voices()
    except Exception as exc:
        logger.warning("Could not list voices: %s", exc)

    ctx = {
        "active_nav": "voicestudio",
        "vp": vp,
        "vs": vs,
        "prompts": prompts,
        "groups": groups,
        "total": total,
        "generated": generated,
        "failed": failed,
        "missing": missing,
        "voices": voices,
        "url_settings":          f"/workspace/voice/{vpk}/settings/",
        "url_import":            f"/workspace/voice/{vpk}/import/",
        "url_clear":             f"/workspace/voice/{vpk}/clear/",
        "url_gen_all_stream":    f"/workspace/voice/{vpk}/generate/all/stream/",
        "url_gen_script":        f"/workspace/voice/{vpk}/generate/script/stream/",
        "url_gen_script_status": f"/workspace/voice/{vpk}/generate/script/status/",
        "url_bulk_update":       f"/workspace/voice/{vpk}/prompts/bulk-update/",
        "url_download_zip":      f"/workspace/voice/{vpk}/download/zip/",
        "url_list_voices":       f"/workspace/voice/{vpk}/api/voices/",
        "url_prompt_base":       f"/workspace/voice/{vpk}/prompt/",
        "url_audio_base":        f"/workspace/voice/{vpk}/audio/",
    }
    return render(request, "voicestudio/sa_studio.html", ctx)


@require_POST
@login_required
def sa_save_settings(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    vs = services.get_settings_for_vp(vp)
    _apply_settings_post(vs, request.POST)
    messages.success(request, f"Voice settings saved — {vs.provider} / {vs.default_voice_name or 'no voice selected'}.")
    return redirect("voicestudio:sa_studio", vpk=vpk)


@require_POST
@login_required
def sa_import_prompts(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    uploaded = request.FILES.get("excel_file")
    if not uploaded:
        messages.error(request, "No file uploaded.")
        return redirect("voicestudio:sa_studio", vpk=vpk)
    col_map = _col_map_from_post(request.POST)
    try:
        created, updated = services.import_from_excel(vp, uploaded, col_map, is_voice_project=True)
        messages.success(request, f"Imported {created} new prompts, updated {updated} existing.")
    except Exception as exc:
        logger.exception("Excel import failed for voice project %s", vpk)
        messages.error(request, f"Import failed: {exc}")
    return redirect("voicestudio:sa_studio", vpk=vpk)


@require_POST
@login_required
def sa_clear_all_prompts(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    n, _ = vp.prompts.all().delete()
    messages.success(request, f"Cleared {n} prompts.")
    return redirect("voicestudio:sa_studio", vpk=vpk)


@require_POST
@login_required
def sa_generate_single(request, vpk, prompt_id):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, voice_project=vp)
    audio = services.generate_one(prompt, request.user)
    if request.headers.get("X-Requested-With") == "fetch":
        if audio.status == VoiceAudio.STATUS_GENERATED:
            return JsonResponse({"ok": True, "audio_id": audio.pk, "serve_url": f"/workspace/voice/{vpk}/audio/{audio.pk}/serve/", "download_url": f"/workspace/voice/{vpk}/audio/{audio.pk}/download/", "size": audio.file_size_bytes})
        return JsonResponse({"ok": False, "error": audio.error_message}, status=400)
    if audio.status == VoiceAudio.STATUS_GENERATED:
        messages.success(request, f"Generated '{prompt.prompt_key or prompt.prompt_text[:40]}'.")
    else:
        messages.error(request, f"Generation failed: {audio.error_message}")
    return redirect("voicestudio:sa_studio", vpk=vpk)


@login_required
def sa_generate_all_stream(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    only_missing = request.GET.get("only_missing", "1") != "0"

    def event_stream():
        try:
            for progress in services.generate_all(vp, request.user, only_missing=only_missing, is_voice_project=True):
                yield f"data: {json.dumps(progress)}\n\n"
        except Exception as exc:
            logger.exception("sa_generate_all_stream error for vp %s", vpk)
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
        yield 'data: {"done": true}\n\n'

    resp = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@require_POST
@login_required
def sa_generate_script_stream(request, vpk):
    """Start script generation in background thread; browser polls /status/ for result."""
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    script_generator.start_generate_script_sa(vp, request.user)
    return JsonResponse({"started": True})


@require_GET
@login_required
def sa_generate_script_status(request, vpk):
    """Poll endpoint — returns current gen_status for the VoiceProject."""
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    return JsonResponse(vp.gen_status or {"state": "idle"})


@require_POST
@login_required
def sa_bulk_update_prompts(request, vpk):
    """Accept JSON body [{id, prompt_text}, ...] and bulk-update prompt texts."""
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    try:
        updates = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    if not isinstance(updates, list):
        return JsonResponse({"error": "Expected a list"}, status=400)

    ids = [int(u["id"]) for u in updates if "id" in u]
    prompts_map = {p.pk: p for p in VoicePrompt.objects.filter(pk__in=ids, voice_project=vp)}
    to_save = []
    for u in updates:
        p = prompts_map.get(int(u.get("id", 0)))
        if p is None:
            continue
        text = str(u.get("prompt_text", "")).strip()
        if text:
            p.prompt_text = text
            to_save.append(p)
    VoicePrompt.objects.bulk_update(to_save, ["prompt_text"])
    return JsonResponse({"updated": len(to_save)})


@require_POST
@login_required
def sa_update_prompt(request, vpk, prompt_id):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, voice_project=vp)
    _apply_prompt_update(prompt, request.POST)
    messages.success(request, f"Prompt '{prompt.prompt_key}' updated.")
    return redirect("voicestudio:sa_studio", vpk=vpk)


@require_POST
@login_required
def sa_delete_prompt(request, vpk, prompt_id):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    prompt = get_object_or_404(VoicePrompt, pk=prompt_id, voice_project=vp)
    prompt.delete()
    messages.success(request, "Prompt deleted.")
    return redirect("voicestudio:sa_studio", vpk=vpk)


@require_GET
@login_required
def sa_serve_audio(request, vpk, audio_id):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    audio = get_object_or_404(VoiceAudio, pk=audio_id, prompt__voice_project=vp)
    return _serve_audio_response(audio)


@require_GET
@login_required
def sa_download_audio(request, vpk, audio_id):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    audio = get_object_or_404(VoiceAudio, pk=audio_id, prompt__voice_project=vp)
    filename = _safe_filename(audio.prompt.prompt_key or f"prompt_{audio.prompt_id}") + ".mp3"
    return _download_audio_response(audio, filename)


@require_GET
@login_required
def sa_download_zip(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    try:
        zip_bytes = services.build_zip(vp, is_voice_project=True)
    except Exception as exc:
        logger.exception("ZIP build failed for vp %s", vpk)
        messages.error(request, f"ZIP export failed: {exc}")
        return redirect("voicestudio:sa_studio", vpk=vpk)
    safe_title = _safe_filename(vp.name)
    resp = HttpResponse(zip_bytes, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{safe_title}_voices.zip"'
    return resp


@require_GET
@login_required
def sa_list_voices_api(request, vpk):
    vp = get_object_or_404(VoiceProject, pk=vpk, created_by=request.user)
    vs = services.get_settings_for_vp(vp)
    return _list_voices_response(request, vs)


# ===========================================================================
# Shared response helpers
# ===========================================================================

def _serve_audio_response(audio: VoiceAudio):
    if audio.status != VoiceAudio.STATUS_GENERATED or not audio.audio_data:
        return HttpResponse(status=404)
    resp = HttpResponse(bytes(audio.audio_data), content_type="audio/mpeg")
    resp["Content-Length"] = audio.file_size_bytes
    resp["Accept-Ranges"] = "bytes"
    return resp


def _download_audio_response(audio: VoiceAudio, filename: str):
    if audio.status != VoiceAudio.STATUS_GENERATED or not audio.audio_data:
        return HttpResponse(status=404)
    resp = HttpResponse(bytes(audio.audio_data), content_type="audio/mpeg")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


def _list_voices_response(request, vs: VoiceSettings):
    from django.conf import settings as django_settings
    provider_name = request.GET.get("provider", vs.provider)
    # Resolve key: per-settings DB key first, then env var
    api_key = vs.api_key or getattr(django_settings, "ELEVENLABS_API_KEY", "")
    try:
        provider = get_provider(provider_name, api_key=api_key)
        voices = [{"voice_id": v.voice_id, "name": v.name, "description": v.description} for v in provider.list_voices()]
        return JsonResponse({"voices": voices})
    except TTSError as exc:
        return JsonResponse({"error": str(exc), "provider": provider_name, "has_key": bool(api_key), "key_len": len(api_key), "key_prefix": api_key[:6]}, status=400)


def _apply_settings_post(vs: VoiceSettings, post):
    vs.provider           = post.get("provider", "mock")
    new_key = post.get("api_key", "").strip()
    if new_key:
        vs.api_key = new_key
    vs.default_voice_id   = post.get("voice_id", "")
    vs.default_voice_name = post.get("voice_name", "")
    try:
        vs.stability        = float(post.get("stability", 0.3))
        vs.similarity_boost = float(post.get("similarity_boost", 0.75))
        vs.style            = float(post.get("style", 0.5))
    except (TypeError, ValueError):
        pass
    vs.save()


def _apply_prompt_update(prompt: VoicePrompt, post):
    new_text = post.get("prompt_text", "").strip()
    if new_text:
        prompt.prompt_text = new_text
    prompt.voice_id_override   = post.get("voice_id_override", "").strip()
    prompt.voice_name_override = post.get("voice_name_override", "").strip()
    prompt.save()


def _col_map_from_post(post) -> dict:
    return {
        "game":        _col_idx(post.get("col_game", "0")),
        "category":    _col_idx(post.get("col_category", "1")),
        "prompt_key":  _col_idx(post.get("col_key", "2")),
        "prompt_text": _col_idx(post.get("col_text", "3")),
        "notes":       _col_idx(post.get("col_notes", "4")),
    }
