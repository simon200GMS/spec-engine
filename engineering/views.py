"""Engineering Workspace UI (HTMX + Django templates)."""

from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.permissions import get_profile, role_required
from specs.models import SpecSection

from . import ai, services
from .forms import (
    AssignmentForm,
    ComponentChangeForm,
    DecisionForm,
    DiscussionForm,
    ProjectFileForm,
    ReviewForm,
    TaskForm,
)
from .models import ComponentCategory, EngineeringTask, SectionComment, SpecReview

WORKSPACE = ("can_engineer", "is_owner", "is_admin")


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def dashboard(request):
    projects = services.visible_projects(request.user)

    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    if query:
        projects = projects.filter(Q(title__icontains=query) | Q(idea__icontains=query))
    if status.startswith("review:"):
        projects = projects.filter(spec_review__status=status.split(":", 1)[1])
    elif status:
        projects = projects.filter(status=status)

    projects = projects.select_related("specification", "spec_review").annotate(
        task_total=Count("tasks", distinct=True),
        task_done=Count("tasks", filter=Q(tasks__status="done"), distinct=True),
    )

    rows = []
    for p in projects:
        pct = round(p.task_done / p.task_total * 100) if p.task_total else 0
        review = getattr(p, "spec_review", None)
        rows.append({
            "project": p,
            "pct": pct,
            "task_total": p.task_total,
            "task_done": p.task_done,
            "review_status": review.status if review else "pending",
            "review_display": review.get_status_display() if review else "Pending review",
        })

    all_projects = services.visible_projects(request.user)
    stats = {
        "total": all_projects.count(),
        "needs_review": all_projects.filter(
            Q(spec_review__isnull=True) | Q(spec_review__status="pending")
        ).distinct().count(),
        "my_tasks": EngineeringTask.objects.filter(assignee=request.user)
        .exclude(status="done").count(),
    }

    context = {
        "rows": rows,
        "query": query,
        "status": status,
        "stats": stats,
        "review_statuses": SpecReview.Status.choices,
    }
    return render(request, "engineering/dashboard.html", context)


# ---------------------------------------------------------------------------
# Shared project context
# ---------------------------------------------------------------------------
def _project_ctx(request, pk, active):
    project = services.get_project_or_404(request.user, pk)
    return project, {
        "project": project,
        "active": active,
        "can_edit": services.can_edit(request.user, project),
        "progress": services.project_progress(project),
    }


# ---------------------------------------------------------------------------
# Product Review page
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def review(request, pk):
    project, ctx = _project_ctx(request, pk, "review")
    spec = getattr(project, "specification", None)

    comments_by_key = {}
    for c in project.section_comments.select_related("author"):
        comments_by_key.setdefault(c.section_key, []).append(c)

    sections = []
    if spec:
        section_map = {s.key: s for s in spec.sections.all()}
        for key, label in SpecSection.Key.choices:
            if key in section_map:
                sections.append({
                    "key": key,
                    "label": label,
                    "section": section_map[key],
                    "comments": comments_by_key.get(key, []),
                })

    ctx.update({
        "spec": spec,
        "sections": sections,
        "review": services.get_or_create_review(project),
        "review_form": ReviewForm(instance=getattr(project, "spec_review", None)),
        "features": spec.features.all() if spec else [],
        "discussions": project.discussions.select_related("author"),
        "discussion_form": DiscussionForm(),
        "task_form": TaskForm(),
        "assignment_form": AssignmentForm(),
        "assignments": project.assignments.select_related("engineer"),
    })
    return render(request, "engineering/review.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def save_review(request, pk):
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    form = ReviewForm(request.POST, instance=services.get_or_create_review(project))
    if form.is_valid():
        rev = form.save(commit=False)
        rev.reviewer = request.user
        rev.decided_at = timezone.now()
        rev.save()
        messages.success(request, f"Specification {rev.get_status_display().lower()}.")
    return redirect("engineering:review", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def add_section_comment(request, pk):
    project = services.get_project_or_404(request.user, pk)
    key = request.POST.get("section_key", "")
    body = request.POST.get("body", "").strip()
    if body and key:
        SectionComment.objects.create(
            project=project, section_key=key, author=request.user, body=body
        )
    comments = project.section_comments.filter(section_key=key).select_related("author")
    return render(
        request,
        "engineering/partials/section_comments.html",
        {"key": key, "comments": comments, "project": project},
    )


# ---------------------------------------------------------------------------
# Hardware design
# ---------------------------------------------------------------------------
HARDWARE_CATEGORIES = [
    ComponentCategory.MCU, ComponentCategory.DISPLAY, ComponentCategory.BATTERY,
    ComponentCategory.SPEAKER, ComponentCategory.SENSOR, ComponentCategory.LED,
    ComponentCategory.CHARGING, ComponentCategory.WIRELESS, ComponentCategory.MEMORY,
    ComponentCategory.INPUT, ComponentCategory.ENCLOSURE,
]


@role_required(*WORKSPACE)
def hardware(request, pk):
    project, ctx = _project_ctx(request, pk, "hardware")
    selections = {
        c.category: c
        for c in project.components.select_related("component", "supplier")
    }
    rows = []
    for cat in HARDWARE_CATEGORIES:
        sel = selections.get(cat)
        rows.append({
            "category": cat,
            "label": ComponentCategory(cat).label,
            "selection": sel,
            "form": ComponentChangeForm(
                category=cat,
                initial={"quantity": sel.quantity} if sel else {"quantity": 1},
            ),
        })
    ctx.update({"rows": rows})
    return render(request, "engineering/hardware.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def change_component(request, pk):
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    category = request.POST.get("category")
    form = ComponentChangeForm(request.POST, category=category)
    if form.is_valid():
        cd = form.cleaned_data
        services.change_component(
            project, category,
            component=cd["component"],
            name_override=cd["name_override"],
            quantity=cd["quantity"],
            unit_cost_override=cd["unit_cost_override"],
            supplier=cd["supplier"],
            reason=cd["reason"],
            user=request.user,
        )
        messages.success(request, f"{ComponentCategory(category).label} updated.")
    else:
        messages.error(request, "Could not update component — check the form.")
    return redirect("engineering:hardware", pk=pk)


# ---------------------------------------------------------------------------
# BOM management
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def bom(request, pk):
    project, ctx = _project_ctx(request, pk, "bom")
    ctx.update({
        "lines": project.bom_lines.select_related("supplier", "component"),
        "summary": services.project_cost_summary(project),
        "spec": getattr(project, "specification", None),
    })
    return render(request, "engineering/bom.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def seed_bom(request, pk):
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    n = services.seed_bom_from_spec(project, force=request.POST.get("force") == "1")
    messages.success(request, f"Imported {n} BOM lines from the specification.")
    return redirect("engineering:bom", pk=pk)


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def tasks(request, pk):
    project, ctx = _project_ctx(request, pk, "tasks")
    by_status = {s: [] for s, _ in EngineeringTask.Status.choices}
    for t in project.tasks.select_related("assignee"):
        by_status.setdefault(t.status, []).append(t)
    columns = [
        {"status": s, "label": label, "tasks": by_status.get(s, [])}
        for s, label in EngineeringTask.Status.choices
    ]
    ctx.update({"columns": columns, "task_form": TaskForm()})
    return render(request, "engineering/tasks.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def create_task(request, pk):
    project = services.get_project_or_404(request.user, pk)
    form = TaskForm(request.POST)
    if form.is_valid():
        task = form.save(commit=False)
        task.project = project
        task.created_by = request.user
        task.save()
        messages.success(request, "Task created.")
    else:
        messages.error(request, "Could not create task — check required fields.")
    return redirect("engineering:tasks", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def update_task_status(request, pk, task_id):
    project = services.get_project_or_404(request.user, pk)
    task = get_object_or_404(EngineeringTask, pk=task_id, project=project)
    new_status = request.POST.get("status")
    if new_status in dict(EngineeringTask.Status.choices):
        task.status = new_status
        task.save(update_fields=["status", "updated_at"])
    return render(request, "engineering/partials/task_card.html", {"t": task, "project": project})


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def files(request, pk):
    project, ctx = _project_ctx(request, pk, "files")
    ctx.update({
        "file_form": ProjectFileForm(),
        "files": project.files.select_related("uploaded_by"),
    })
    return render(request, "engineering/files.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def upload_file(request, pk):
    project = services.get_project_or_404(request.user, pk)
    form = ProjectFileForm(request.POST, request.FILES)
    if form.is_valid():
        f = form.save(commit=False)
        f.project = project
        f.uploaded_by = request.user
        f.save()
        messages.success(request, "File uploaded.")
    else:
        messages.error(request, "Upload failed — check the file and try again.")
    return redirect("engineering:files", pk=pk)


# ---------------------------------------------------------------------------
# Design decisions
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def decisions(request, pk):
    project, ctx = _project_ctx(request, pk, "decisions")
    ctx.update({
        "decisions": project.decisions.select_related("engineer"),
        "decision_form": DecisionForm(),
    })
    return render(request, "engineering/decisions.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def add_decision(request, pk):
    project = services.get_project_or_404(request.user, pk)
    form = DecisionForm(request.POST)
    if form.is_valid():
        d = form.save(commit=False)
        d.project = project
        d.engineer = request.user
        d.save()
        messages.success(request, "Design decision logged.")
    return redirect("engineering:decisions", pk=pk)


# ---------------------------------------------------------------------------
# Collaboration (discussions)
# ---------------------------------------------------------------------------
@require_POST
@role_required(*WORKSPACE)
def add_discussion(request, pk):
    project = services.get_project_or_404(request.user, pk)
    body = request.POST.get("body", "").strip()
    if body:
        profile = get_profile(request.user)
        source = request.POST.get("source") or (
            "owner" if profile and profile.is_owner else "engineer"
        )
        project.discussions.create(
            author=request.user,
            source=source,
            body=body,
            internal_only=request.POST.get("internal_only") == "on",
        )
    return render(
        request,
        "engineering/partials/discussion_list.html",
        {"discussions": project.discussions.select_related("author"), "project": project},
    )


# ---------------------------------------------------------------------------
# AI assistant
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def assistant(request, pk):
    project, ctx = _project_ctx(request, pk, "assistant")
    thread = project.assistant_threads.first()
    ctx.update({
        "messages_list": thread.messages.all() if thread else [],
        "suggestions": ai.SUGGESTED_PROMPTS,
    })
    return render(request, "engineering/assistant.html", ctx)


@require_POST
@role_required(*WORKSPACE)
def assistant_ask(request, pk):
    project = services.get_project_or_404(request.user, pk)
    question = request.POST.get("question", "").strip()
    if question:
        ai.ask(project, question, request.user)
    thread = project.assistant_threads.first()
    return render(
        request,
        "engineering/partials/assistant_messages.html",
        {"messages_list": thread.messages.all() if thread else [], "project": project},
    )


# ---------------------------------------------------------------------------
# AI Firmware generation
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def firmware(request, pk):
    project, ctx = _project_ctx(request, pk, "firmware")
    from . import firmware as fw_service
    latest = fw_service.get_latest(project)
    mcu = project.components.filter(category=ComponentCategory.MCU).first()
    mcu_family = fw_service.detect_mcu_family(mcu.display_name) if mcu else None
    firmware_text = None
    if latest:
        firmware_text = latest.content or None
        if not firmware_text:
            try:
                firmware_text = latest.file.read().decode("utf-8")
            except Exception:
                firmware_text = None
    ctx.update({
        "firmware_file": latest,
        "firmware_text": firmware_text,
        "mcu": mcu,
        "mcu_family": mcu_family,
    })
    return render(request, "engineering/firmware.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def generate_firmware(request, pk):
    import logging
    from . import firmware as fw_service
    logger = logging.getLogger(__name__)
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        pf, mcu_name = fw_service.generate(project, request.user)
        messages.success(request, f"Firmware generated for {mcu_name}. Review and adapt before flashing.")
    except Exception as exc:
        logger.exception("Firmware generation failed for project %s", pk)
        messages.error(request, str(exc))
    return redirect("engineering:firmware", pk=pk)


# ---------------------------------------------------------------------------
# AI PCB Schematic generation
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def pcb(request, pk):
    project, ctx = _project_ctx(request, pk, "pcb")
    from . import pcb as pcb_service
    from . import firmware as fw_service
    pf, data = pcb_service.get_latest(project)
    mcu = project.components.filter(category=ComponentCategory.MCU).first()
    mcu_family = fw_service.detect_mcu_family(mcu.display_name) if mcu else None
    # Show a spinner/auto-refresh if generation was just kicked off but not saved yet
    generating = (not pf) and request.session.pop("pcb_generating", False)
    ctx.update({
        "schematic_file": pf,
        "schematic": data,
        "mcu": mcu,
        "mcu_family": mcu_family,
        "generating": generating,
    })
    return render(request, "engineering/pcb.html", ctx)


@role_required(*WORKSPACE)
def download_pcb(request, pk):
    """Serve the PCB schematic JSON package."""
    import json as _json
    from django.http import HttpResponse
    project = services.get_project_or_404(request.user, pk)
    from . import pcb as pcb_service
    pf, data = pcb_service.get_latest(project)
    if not data:
        from django.http import Http404
        raise Http404
    filename = f"pcb_schematic_{project.pk}.json"
    content = _json.dumps(data, indent=2)
    response = HttpResponse(content, content_type="application/json")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@role_required(*WORKSPACE)
def download_pcb_netlist(request, pk):
    """Serve only the KiCad .net S-expression."""
    from django.http import HttpResponse
    project = services.get_project_or_404(request.user, pk)
    from . import pcb as pcb_service
    pf, data = pcb_service.get_latest(project)
    if not data or not data.get("kicad_netlist"):
        from django.http import Http404
        raise Http404
    filename = f"pcb_{project.pk}.net"
    response = HttpResponse(data["kicad_netlist"], content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@role_required(*WORKSPACE)
def download_kicad_pcb(request, pk):
    """Generate and serve a .kicad_pcb layout file — opens in KiCad PCB Editor."""
    from django.http import HttpResponse
    project = services.get_project_or_404(request.user, pk)
    from . import pcb as pcb_service
    pf, data = pcb_service.get_latest(project)
    if not data:
        from django.http import Http404
        raise Http404
    pcb_content = pcb_service.build_kicad_pcb(data, project_title=str(project.title))
    filename = f"{project.title.replace(' ', '_')}_{project.pk}.kicad_pcb"
    response = HttpResponse(pcb_content, content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@role_required(*WORKSPACE)
def download_kicad_sch(request, pk):
    """Generate and serve a .kicad_sch file that opens directly in KiCad 6-10."""
    from django.http import HttpResponse
    project = services.get_project_or_404(request.user, pk)
    from . import pcb as pcb_service
    pf, data = pcb_service.get_latest(project)
    if not data:
        from django.http import Http404
        raise Http404
    sch_content = pcb_service.build_kicad_sch(data, project_title=str(project.title))
    filename = f"{project.title.replace(' ', '_')}_{project.pk}.kicad_sch"
    response = HttpResponse(sch_content, content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@require_POST
@role_required("can_engineer", "is_admin")
def generate_pcb(request, pk):
    import logging
    from . import pcb as pcb_service
    logger = logging.getLogger(__name__)
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        pf, data = pcb_service.generate(project, request.user)
        pin_count = len(data.get("pin_assignments", []))
        messages.success(request, f"PCB schematic generated: {pin_count} pin assignments + KiCad netlist.")
    except Exception as exc:
        logger.exception("PCB generation failed for project %s", pk)
        messages.error(request, f"PCB generation failed: {exc}")
    return redirect("engineering:pcb", pk=pk)


# ---------------------------------------------------------------------------
# Product Architecture (Design V3 Step 0)
# ---------------------------------------------------------------------------
@require_POST
@role_required("can_engineer", "is_admin")
def generate_product_architectures(request, pk):
    import logging
    from . import architecture as arch_service
    logger = logging.getLogger(__name__)
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        arch = arch_service.generate(project, request.user)
        n = len(arch.architecture_options)
        messages.success(
            request,
            f"Detected category '{arch.category_display}' — {n} architecture options generated. "
            "Select one to continue."
        )
    except Exception as exc:
        logger.exception("Architecture generation failed for project %s", pk)
        messages.error(request, f"Architecture generation failed: {exc}")
    return redirect("engineering:design_concepts", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def select_product_architecture(request, pk, option_index):
    from . import architecture as arch_service
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        arch = arch_service.select_option(project, option_index)
        opt = arch.selected_option
        name = opt.get("name", f"Option {option_index}") if opt else f"Option {option_index}"
        messages.success(request, f"Selected '{name}' architecture — now generate your layout and concepts.")
    except Exception as exc:
        messages.error(request, f"Could not select architecture: {exc}")
    return redirect("engineering:design_concepts", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def apply_architecture_template(request, pk, template_key):
    from . import architecture as arch_service
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        arch = arch_service.apply_template(project, template_key, request.user)
        fit = arch.fit_analysis or {}
        ok = fit.get("ok", 0)
        warn = fit.get("warn", 0)
        missing = fit.get("missing", 0)
        messages.success(
            request,
            f"Template '{arch.category_display}' applied — "
            f"{ok} component(s) fit, {warn} size warnings, {missing} unassigned regions."
        )
    except Exception as exc:
        messages.error(request, f"Could not apply template: {exc}")
    return redirect("engineering:design_concepts", pk=pk)


def serve_architecture_template_svg(request, template_key):
    """Serve a template SVG diagram (no auth required — public structure diagram)."""
    from django.http import HttpResponse
    from . import templates_library as tlib
    template = tlib.get_template(template_key)
    if not template:
        from django.http import Http404
        raise Http404(f"Template {template_key!r} not found")
    svg_bytes = tlib.render_template_svg(template)
    return HttpResponse(svg_bytes, content_type="image/svg+xml")


# ---------------------------------------------------------------------------
# Product Design Concepts
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def design_concepts(request, pk):
    import json
    from . import layout as layout_service
    project, ctx = _project_ctx(request, pk, "design")
    from . import architecture as arch_service
    from . import scoring as scoring_service
    from . import templates_library as tlib
    concepts = list(
        project.design_concepts.prefetch_related("renders").order_by("-created_at")
    )
    selected = next((c for c in concepts if c.is_selected), None)
    arch = arch_service.get_current(project)
    arch_stale = arch_service.is_stale(project)
    layout = layout_service.get_current(project)
    layout_stale = layout_service.is_stale(project)
    impact_events = list(
        project.design_impact_events.filter(resolved=False).order_by("-created_at")[:5]
    )
    # Attach confidence score directly to each concept object
    for c in concepts:
        try:
            c.score = scoring_service.compute_confidence_score(c, layout)
        except Exception:
            c.score = None
    # Packaging analysis (project-level)
    packaging = None
    if layout:
        try:
            packaging = scoring_service.compute_packaging_analysis(project, layout)
        except Exception:
            packaging = None
    concepts_json = json.dumps([{
        "pk": c.pk,
        "outer_width_mm": c.outer_width_mm,
        "outer_depth_mm": c.outer_depth_mm,
        "outer_height_mm": c.outer_height_mm,
        "button_placement": c.button_placement or [],
        "speaker_placement": c.speaker_placement or {},
        "screen_placement": c.screen_placement or {},
        "port_placement": c.port_placement or [],
    } for c in concepts])
    # Template library — detect suggestions for this product idea
    all_tpls = tlib.all_templates()
    suggested_tpls = tlib.detect_matching_templates(str(project.idea or ""))
    suggested_keys = {t.key for t in suggested_tpls}
    active_tpl_key = arch.template_key if arch else ""
    # Annotate each template with is_selected / is_suggested for the Django template
    for tpl in all_tpls:
        tpl.is_selected = (tpl.key == active_tpl_key)
        tpl.is_suggested = (tpl.key in suggested_keys)

    ctx.update({
        "concepts": concepts,
        "selected": selected,
        "has_concepts": bool(concepts),
        "concepts_json": concepts_json,
        "arch": arch,
        "arch_stale": arch_stale,
        "layout": layout,
        "layout_stale": layout_stale,
        "impact_events": impact_events,
        "packaging": packaging,
        "arch_templates": all_tpls,
        "suggested_template_keys": suggested_keys,
    })
    return render(request, "engineering/design_concepts.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def generate_design_concepts(request, pk):
    import logging
    from . import design as design_service
    logger = logging.getLogger(__name__)
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        saved = design_service.generate(project, request.user)
        messages.success(request, f"{len(saved)} design concept(s) generated from your hardware selections.")
    except Exception as exc:
        logger.exception("Design concept generation failed for project %s", pk)
        messages.error(request, f"Design concept generation failed: {exc}")
    return redirect("engineering:design_concepts", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def select_design_concept(request, pk, concept_id):
    from . import design as design_service
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        concept = design_service.select_concept(project, concept_id)
        messages.success(request, f'Selected "{concept.name}" — enclosure generator will use this concept.')
    except Exception as exc:
        messages.error(request, f"Could not select concept: {exc}")
    return redirect("engineering:design_concepts", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def generate_internal_layout(request, pk):
    import logging
    from . import layout as layout_service
    logger = logging.getLogger(__name__)
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        plan = layout_service.generate(project, request.user)
        messages.success(
            request,
            f"Internal layout generated: {plan.dimensions_str}, "
            f"{plan.space_utilization_pct:.0f}% space utilization."
        )
    except Exception as exc:
        logger.exception("Layout generation failed for project %s", pk)
        messages.error(request, f"Layout generation failed: {exc}")
    return redirect("engineering:design_concepts", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def generate_concept_renders(request, pk, concept_id):
    import logging
    from . import render as render_service
    from . import layout as layout_service
    logger = logging.getLogger(__name__)
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        concept = project.design_concepts.get(pk=concept_id)
        layout = layout_service.get_current(project)
        product_idea = getattr(project, "idea", "") or ""
        renders = render_service.generate_renders(concept, layout, product_idea=product_idea)
        messages.success(request, f'Generated {len(renders)} renders for "{concept.name}".')
    except Exception as exc:
        logger.exception("Render generation failed for concept %s", concept_id)
        messages.error(request, f"Render generation failed: {exc}")
    return redirect("engineering:design_concepts", pk=pk)


def serve_render(request, pk, render_id):
    from django.http import HttpResponse
    from .models import ProductRender
    render_obj = get_object_or_404(ProductRender, pk=render_id, concept__project_id=pk)
    return HttpResponse(
        bytes(render_obj.image_data),
        content_type=f"image/{render_obj.image_format}",
    )


# ---------------------------------------------------------------------------
# Enclosure (3D printable OpenSCAD)
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def enclosure(request, pk):
    project, ctx = _project_ctx(request, pk, "enclosure")
    from . import pcb as pcb_service
    from . import enclosure as enc_service
    _pf, data = pcb_service.get_latest(project)
    has_pcb = data is not None
    _enc_pf, specs = enc_service.get_enclosure_latest(project)
    has_enclosure = specs is not None
    import json
    ctx.update({
        "has_pcb": has_pcb,
        "specs": specs,
        "has_enclosure": has_enclosure,
        "specs_json": json.dumps(specs) if specs else "null",
    })
    return render(request, "engineering/enclosure.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def generate_enclosure(request, pk):
    import logging
    from . import enclosure as enc_service
    logger = logging.getLogger(__name__)
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    try:
        pf, specs = enc_service.generate(project, request.user)
        messages.success(request, f"Enclosure generated: {specs.get('width_mm')}×{specs.get('depth_mm')}×{specs.get('height_mm')}mm with {len(specs.get('cutouts',[]))} cutouts.")
    except Exception as exc:
        logger.exception("Enclosure generation failed for project %s", pk)
        messages.error(request, f"Enclosure generation failed: {exc}")
    return redirect("engineering:enclosure", pk=pk)


@role_required(*WORKSPACE)
def download_enclosure(request, pk):
    """Serve the OpenSCAD enclosure file for download."""
    from django.http import HttpResponse, Http404
    from . import enclosure as enc_service
    project = services.get_project_or_404(request.user, pk)
    try:
        content = enc_service.get_download_content(project)
    except Exception:
        raise Http404
    safe_name = project.title.replace(" ", "_")
    filename = f"enclosure_{safe_name}_{project.pk}.scad"
    response = HttpResponse(content, content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@role_required(*WORKSPACE)
def enclosure_stl(request, pk):
    """Serve binary STL for in-browser Three.js 3D preview."""
    from django.http import HttpResponse
    from . import enclosure as enc_service
    project = services.get_project_or_404(request.user, pk)
    _pf, specs = enc_service.get_enclosure_latest(project)
    stl_bytes = enc_service.build_enclosure_stl(specs or {})
    response = HttpResponse(stl_bytes, content_type="application/octet-stream")
    response["Content-Disposition"] = 'inline; filename="enclosure_preview.stl"'
    return response


# ---------------------------------------------------------------------------
# Assignment (managers)
# ---------------------------------------------------------------------------
@require_POST
@role_required("can_manage", "is_admin")
def assign_engineer(request, pk):
    project = services.get_project_or_404(request.user, pk)
    form = AssignmentForm(request.POST)
    if form.is_valid():
        a = form.save(commit=False)
        a.project = project
        a.assigned_by = request.user
        try:
            a.save()
            messages.success(request, f"Assigned {a.engineer} to this project.")
        except Exception:
            messages.error(request, "That engineer is already assigned.")
    return redirect("engineering:review", pk=pk)
