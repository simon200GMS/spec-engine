"""Pipeline UI: per-project stage board, gate actions, notifications center."""

from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.permissions import get_profile, role_required
from engineering import services as eng_services

from . import engine, services
from .models import Gate, ProjectStage, StageKey

WORKSPACE = ("can_engineer", "is_owner", "is_admin")


def _project(request, pk):
    """Resolve the Product the user may see, plus its pipeline Project."""
    product = eng_services.get_project_or_404(request.user, pk)
    project = services.ensure_project(product)
    return product, project


def _my_participant(project, user):
    return project.participants.filter(user=user).first()


def _can_approve(project, user):
    profile = get_profile(user)
    if profile and (profile.can_manage or profile.is_owner):
        return True
    p = _my_participant(project, user)
    return bool(p and p.can_approve_gates)


# ---------------------------------------------------------------------------
# Stage board
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def board(request, pk):
    product, project = _project(request, pk)
    engine.ensure_stages(project)

    stages = list(project.stages.select_related("owner").all())
    pending_gates = {
        g.stage_id: g
        for g in Gate.objects.filter(stage__project=project, decision=Gate.Decision.PENDING)
    }
    rows = []
    for s in stages:
        rows.append({
            "stage": s,
            "parallel_with": engine.parallel_with(s.key),
            "has_gate": engine.has_gate(s.key),
            "pending_gate": pending_gates.get(s.id),
        })

    ctx = {
        "project": product,            # keep template var name consistent with sub-nav
        "pipeline_project": project,
        "active": "pipeline",
        "rows": rows,
        "can_edit": eng_services.can_edit(request.user, product),
        "can_approve": _can_approve(project, request.user),
        "progress": eng_services.project_progress(product),
        "transitions": project.transitions.select_related("actor_user")[:12],
    }
    return render(request, "pipeline/board.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def stage_start(request, pk):
    product, project = _project(request, pk)
    if not eng_services.can_edit(request.user, product):
        raise PermissionDenied
    key = request.POST.get("key")
    if key in dict(StageKey.choices):
        engine.enter_stage(project, key, actor_user=request.user)
        messages.success(request, f"Started {dict(StageKey.choices)[key]}.")
    return redirect("pipeline:board", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def gate_request(request, pk, stage_id):
    product, project = _project(request, pk)
    if not eng_services.can_edit(request.user, product):
        raise PermissionDenied
    stage = get_object_or_404(ProjectStage, pk=stage_id, project=project)
    engine.request_gate(stage, actor_user=request.user)
    messages.success(request, f"Gate requested for {stage.get_key_display()}.")
    return redirect("pipeline:board", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def gate_decide(request, pk, gate_id):
    product, project = _project(request, pk)
    if not _can_approve(project, request.user):
        raise PermissionDenied("Only an authorized approver can decide this gate.")
    gate = get_object_or_404(Gate, pk=gate_id, stage__project=project)
    decision = request.POST.get("decision")
    if decision in dict(Gate.Decision.choices):
        engine.decide_gate(gate, request.user, decision, request.POST.get("note", ""))
        messages.success(request, f"Gate {gate.get_decision_display().lower()}.")
    return redirect("pipeline:board", pk=pk)


# ---------------------------------------------------------------------------
# Notifications center
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def notifications(request):
    notes = request.user.notifications.select_related(
        "event", "event__project", "event__project__product"
    )[:100]
    return render(request, "pipeline/notifications.html", {"notes": notes})


@require_POST
@role_required(*WORKSPACE)
def mark_read(request):
    qs = request.user.notifications.filter(state="unread")
    note_id = request.POST.get("id")
    if note_id:
        qs = qs.filter(pk=note_id)
    qs.update(state="read", read_at=timezone.now())
    if request.headers.get("HX-Request"):
        return render(request, "pipeline/partials/notif_items.html", {
            "notes": request.user.notifications.select_related("event")[:100]
        })
    return redirect("pipeline:notifications")
