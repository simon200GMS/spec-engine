"""Lifecycle stage tabs (compliance, prototyping, production, launch) + agents."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import Organization
from accounts.permissions import role_required
from engineering import services as eng_services
from pipeline import engine
from pipeline.models import Event, StageKey
from pipeline.services import ensure_project

from . import agents
from .models import ComplianceItem, LaunchItem, ProductionOrder, PrototypeBuild, TestResult

WORKSPACE = ("can_engineer", "is_owner", "is_admin")


def _money(v):
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _ctx(request, pk, active):
    project = eng_services.get_project_or_404(request.user, pk)
    return project, {
        "project": project, "active": active,
        "can_edit": eng_services.can_edit(request.user, project),
        "progress": eng_services.project_progress(project),
    }


def _complete_stage(project, key, user):
    proj = ensure_project(project)
    stage = proj.stages.filter(key=key).first()
    if stage and stage.status != stage.Status.COMPLETE:
        engine.complete_stage(proj, key, actor_user=user)


# ---------------------------------------------------------------------------
# Compliance
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def compliance(request, pk):
    project, ctx = _ctx(request, pk, "compliance")
    ctx.update({"items": project.compliance_items.all(),
                "statuses": ComplianceItem.Status.choices})
    return render(request, "lifecycle/compliance.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def compliance_add(request, pk):
    project = eng_services.get_project_or_404(request.user, pk)
    regime = request.POST.get("regime", "").strip()
    if regime:
        ComplianceItem.objects.create(project=project, regime=regime,
                                      market=request.POST.get("market", ""))
    return redirect("lifecycle:compliance", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def compliance_status(request, pk, item_id):
    project = eng_services.get_project_or_404(request.user, pk)
    item = get_object_or_404(ComplianceItem, pk=item_id, project=project)
    status = request.POST.get("status")
    if status in dict(ComplianceItem.Status.choices):
        item.status = status
        item.save(update_fields=["status", "updated_at"])
    items = project.compliance_items.all()
    if items and all(i.status in ("passed", "na") for i in items):
        _complete_stage(project, StageKey.COMPLIANCE, request.user)
        messages.success(request, "All compliance items cleared — Compliance stage complete.")
    return redirect("lifecycle:compliance", pk=pk)


# ---------------------------------------------------------------------------
# Prototyping
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def prototyping(request, pk):
    project, ctx = _ctx(request, pk, "prototyping")
    ctx.update({"builds": project.prototype_builds.prefetch_related("tests"),
                "phases": PrototypeBuild.Phase.choices,
                "build_statuses": PrototypeBuild.Status.choices})
    return render(request, "lifecycle/prototyping.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def build_add(request, pk):
    project = eng_services.get_project_or_404(request.user, pk)
    PrototypeBuild.objects.create(
        project=project, phase=request.POST.get("phase", "evt"),
        quantity=int(request.POST.get("quantity") or 1), notes=request.POST.get("notes", ""))
    engine.enter_stage(ensure_project(project), StageKey.PROTOTYPING, actor_user=request.user)
    return redirect("lifecycle:prototyping", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def build_status(request, pk, build_id):
    project = eng_services.get_project_or_404(request.user, pk)
    build = get_object_or_404(PrototypeBuild, pk=build_id, project=project)
    status = request.POST.get("status")
    if status in dict(PrototypeBuild.Status.choices):
        build.status = status
        build.save(update_fields=["status"])
    if build.phase in ("dvt", "pvt") and build.status == "passed":
        _complete_stage(project, StageKey.PROTOTYPING, request.user)
        messages.success(request, f"{build.get_phase_display()} passed — Prototyping stage complete.")
    return redirect("lifecycle:prototyping", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def test_add(request, pk, build_id):
    project = eng_services.get_project_or_404(request.user, pk)
    build = get_object_or_404(PrototypeBuild, pk=build_id, project=project)
    name = request.POST.get("name", "").strip()
    if name:
        TestResult.objects.create(build=build, name=name,
                                  result=request.POST.get("result", "pending"),
                                  notes=request.POST.get("notes", ""))
    return redirect("lifecycle:prototyping", pk=pk)


# ---------------------------------------------------------------------------
# Production
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def production(request, pk):
    project, ctx = _ctx(request, pk, "production")
    ctx.update({"orders": project.production_orders.select_related("manufacturer_org"),
                "manufacturers": Organization.objects.filter(kind__in=["manufacturer", "supplier"]).order_by("name"),
                "statuses": ProductionOrder.Status.choices})
    return render(request, "lifecycle/production.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def production_add(request, pk):
    project = eng_services.get_project_or_404(request.user, pk)
    ProductionOrder.objects.create(
        project=project,
        manufacturer_org=Organization.objects.filter(pk=request.POST.get("manufacturer")).first(),
        po_number=request.POST.get("po_number", ""),
        quantity=int(request.POST.get("quantity") or 0),
        unit_cost=_money(request.POST.get("unit_cost")),
        aql=request.POST.get("aql", ""))
    engine.enter_stage(ensure_project(project), StageKey.PRODUCTION, actor_user=request.user)
    return redirect("lifecycle:production", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def production_status(request, pk, order_id):
    project = eng_services.get_project_or_404(request.user, pk)
    order = get_object_or_404(ProductionOrder, pk=order_id, project=project)
    status = request.POST.get("status")
    if status in dict(ProductionOrder.Status.choices):
        order.status = status
        order.save(update_fields=["status"])
    if order.status == "complete":
        _complete_stage(project, StageKey.PRODUCTION, request.user)
    return redirect("lifecycle:production", pk=pk)


# ---------------------------------------------------------------------------
# Launch
# ---------------------------------------------------------------------------
DEFAULT_LAUNCH = [
    "Final QC sign-off", "Packaging & labeling approved", "Logistics & freight booked",
    "Marketing assets ready", "Retail/channel listings live", "Support & warranty process ready",
]


@role_required(*WORKSPACE)
def launch(request, pk):
    project, ctx = _ctx(request, pk, "launch")
    if not project.launch_items.exists():
        for i, t in enumerate(DEFAULT_LAUNCH):
            LaunchItem.objects.create(project=project, title=t, order=i)
    items = project.launch_items.all()
    ctx.update({"items": items,
                "done": items.filter(done=True).count(), "total": items.count()})
    return render(request, "lifecycle/launch.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def launch_toggle(request, pk, item_id):
    project = eng_services.get_project_or_404(request.user, pk)
    item = get_object_or_404(LaunchItem, pk=item_id, project=project)
    item.done = not item.done
    item.save(update_fields=["done"])
    items = project.launch_items.all()
    if items and all(i.done for i in items):
        proj = ensure_project(project)
        _complete_stage(project, StageKey.LAUNCH, request.user)
        proj.health = proj.Health.DONE
        proj.save(update_fields=["health"])
        messages.success(request, "🎉 Launch checklist complete — project shipped!")
    return redirect("lifecycle:launch", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def launch_add(request, pk):
    project = eng_services.get_project_or_404(request.user, pk)
    title = request.POST.get("title", "").strip()
    if title:
        LaunchItem.objects.create(project=project, title=title,
                                  order=project.launch_items.count())
    return redirect("lifecycle:launch", pk=pk)


# ---------------------------------------------------------------------------
# AI Agents console
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def agents_console(request, pk):
    project, ctx = _ctx(request, pk, "agents")
    proj = ensure_project(project)
    ctx.update({
        "agent_cards": [
            ("compliance", "Compliance Agent", "Scope required certifications from target markets & product class."),
            ("sourcing", "Sourcing Agent", "Draft an RFQ from the BOM and recommend vendors."),
            ("dfm", "DFM Agent", "Pre-screen the design and raise manufacturability findings."),
            ("pm", "Program-Manager Agent", "Scan for schedule, sourcing & compliance risks."),
        ],
        "agent_events": Event.objects.filter(project=proj, actor_agent__isnull=False)[:15],
    })
    return render(request, "lifecycle/agents.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def agent_run(request, pk):
    project = eng_services.get_project_or_404(request.user, pk)
    if not eng_services.can_edit(request.user, project):
        raise PermissionDenied
    kind = request.POST.get("kind")
    mode = request.POST.get("mode", "suggest")  # suggest | act
    from pipeline import runtime
    run = runtime.run(kind, project, user=request.user, mode=mode)
    result = run.output_summary if run else "Agent is disabled — enable it in the Command Center."
    if request.headers.get("HX-Request"):
        return render(request, "lifecycle/partials/agent_result.html", {"result": result, "kind": kind})
    messages.success(request, result)
    return redirect("lifecycle:agents_console", pk=pk)
