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
from .models import (
    ComponentCategory,
    ELECTRONIC_CATEGORIES,
    EngineeringTask,
    MECHANICAL_CATEGORIES,
    ProjectComponent,
    SectionComment,
    SpecReview,
)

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

    from specs.services.validator import validate_specification

    ordered_sections = []
    validation_report = None
    if spec:
        validation_report = spec.validation_report or validate_specification(spec, save=True)
        section_map = {s.key: s for s in spec.sections.all()}
        plan = [
            ("overview", "1. Product Overview", "narrative"),
            ("target_customer", "2. Target Customer", "narrative"),
            ("features", "3. Features List", "features"),
            ("user_flow", "4. User Flow", "narrative"),
            ("hardware_requirements", "5. Hardware Requirements", "narrative"),
            ("software_requirements", "6. Software Requirements", "narrative"),
            ("manufacturing_cost", "7. Manufacturing Cost", "cost"),
            ("bom", "8. Bill of Materials", "bom"),
            ("compliance", "9. Compliance", "narrative"),
            ("prototype_requirements", "10. Prototype Requirements", "narrative"),
            ("manufacturing_requirements", "11. Manufacturing Requirements", "narrative"),
        ]
        for key, label, kind in plan:
            if kind == "narrative":
                if key in section_map:
                    ordered_sections.append({
                        "key": key,
                        "label": label,
                        "kind": kind,
                        "section": section_map[key],
                        "comments": comments_by_key.get(key, []),
                    })
            else:
                ordered_sections.append({
                    "key": key,
                    "label": label,
                    "kind": kind,
                    "section": None,
                    "comments": comments_by_key.get(key, []),
                })

    ctx.update({
        "spec": spec,
        "sections": ordered_sections,
        "validation_report": validation_report,
        "product": project,
        "review": services.get_or_create_review(project),
        "review_form": ReviewForm(instance=getattr(project, "spec_review", None)),
        "features": spec.features.all() if spec else [],
        "bom_items": spec.bom_items.all() if spec else [],
        "per_unit_lines": spec.cost_lines.filter(basis="per_unit") if spec else [],
        "one_time_lines": spec.cost_lines.filter(basis="one_time") if spec else [],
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
    all_comps = list(project.components.select_related("component", "supplier"))
    selections = {c.category: c for c in all_comps if not c.custom_category_label}
    custom_components = [c for c in all_comps if c.custom_category_label]

    if project.is_mechanical:
        categories = MECHANICAL_CATEGORIES
    elif project.product_type == "hybrid":
        categories = MECHANICAL_CATEGORIES[:-1] + ELECTRONIC_CATEGORIES
    else:
        categories = HARDWARE_CATEGORIES

    rows = []
    for cat in categories:
        if cat == ComponentCategory.CUSTOM:
            continue
        sel = selections.get(cat)
        rows.append({
            "category": cat,
            "label": ComponentCategory(cat).label,
            "selection": sel,
            "is_na": bool(sel and sel.is_na),
            "form": ComponentChangeForm(
                category=cat,
                initial={"quantity": sel.quantity} if sel else {"quantity": 1},
            ),
        })
    ctx.update({
        "rows": rows,
        "custom_components": custom_components,
    })
    return render(request, "engineering/hardware.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def toggle_component_na(request, pk):
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    category = request.POST.get("category", "").strip()
    if category in dict(ComponentCategory.choices):
        sel, _ = ProjectComponent.objects.get_or_create(
            project=project,
            category=category,
            custom_category_label="",
            defaults={"selected_by": request.user},
        )
        sel.is_na = not sel.is_na
        sel.selected_by = request.user
        sel.save(update_fields=["is_na", "selected_by", "updated_at"])
        state = "marked N/A" if sel.is_na else "re-enabled"
        messages.info(request, f"{ComponentCategory(category).label} {state}.")
    return redirect("engineering:hardware", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def add_custom_component(request, pk):
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    label = request.POST.get("custom_category_label", "").strip()
    name = request.POST.get("name_override", "").strip()
    if label and name:
        qty = max(1, int(request.POST.get("quantity") or 1))
        cost_raw = request.POST.get("unit_cost_override", "").strip()
        cost = cost_raw if cost_raw else None
        ProjectComponent.objects.create(
            project=project,
            category=ComponentCategory.CUSTOM,
            custom_category_label=label[:80],
            name_override=name[:160],
            quantity=qty,
            unit_cost_override=cost,
            notes=request.POST.get("notes", "").strip()[:300],
            selected_by=request.user,
        )
        messages.success(request, f"Added custom component under “{label}”.")
    else:
        messages.error(request, "Provide both a custom category name and component name.")
    return redirect("engineering:hardware", pk=pk)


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
_MECHANICAL_PROMPTS = [
    "Check our wall thickness, draft angles, and injection-moldability",
    "Verify internal reservoir volume vs. outer tube dimensions",
    "Recommend O-ring AS568 dash size and gland dimensions for a leak-free seal",
    "Audit our per-unit BOM math and tooling amortization at 10,000 units",
    "Suggest 3D-printing clearances and resin/filament settings for a working prototype",
    "List required FDA / CPSC / Prop 65 / ASTM compliance tests for this product",
]


@role_required(*WORKSPACE)
def assistant(request, pk):
    project, ctx = _project_ctx(request, pk, "assistant")
    thread = project.assistant_threads.first()
    suggestions = _MECHANICAL_PROMPTS if project.is_mechanical else ai.SUGGESTED_PROMPTS
    placeholder = (
        "e.g. Check wall thickness, O-ring gland squeeze, or per-unit tooling amortization"
        if project.is_mechanical
        else "e.g. Suggest a lower-cost microcontroller"
    )
    ctx.update({
        "messages_list": thread.messages.all() if thread else [],
        "suggestions": suggestions,
        "assistant_placeholder": placeholder,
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
    import json
    from . import pcb as pcb_service
    from . import enclosure as enc_service
    from . import mechanical_cad as mcad

    cad_mode = request.GET.get("cad")
    use_mechanical = (cad_mode == "mechanical") or (project.is_mechanical and cad_mode != "pcb")

    _pf, data = pcb_service.get_latest(project)
    has_pcb = data is not None
    _enc_pf, specs = enc_service.get_enclosure_latest(project)
    has_enclosure = specs is not None

    mech_params = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    mech_parts_raw = mcad.build_parts(mech_params)
    mech_parts = [
        {
            "key": p["key"],
            "name": p["name"],
            "material": p["material"],
            "color": p["color"],
            "explode_z": p["explode_z"],
            "notes": p["notes"],
            "triangle_count": len(p["triangles"]),
        }
        for p in mech_parts_raw
    ]
    drawing_svg = mcad.generate_2d_drawing_svg(project.title or str(project), mech_params)

    ctx.update({
        "use_mechanical": use_mechanical,
        "has_pcb": has_pcb,
        "specs": specs,
        "has_enclosure": has_enclosure,
        "specs_json": json.dumps(specs) if specs else "null",
        "mech_params": mech_params,
        "mech_parts": mech_parts,
        "mech_parts_json": json.dumps(mech_parts),
        "mech_templates": list(mcad.MECHANICAL_TEMPLATES.values()),
        "drawing_svg": drawing_svg,
    })
    return render(request, "engineering/enclosure.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def save_mechanical_cad(request, pk):
    from . import mechanical_cad as mcad
    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    current = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    if request.POST.get("action") == "apply_physics_od":
        metrics = mcad.compute_cad_metrics(current)
        current["outer_diameter_mm"] = metrics["recommended_od_mm"]
        saved = mcad.save_params(project, current, user=request.user)
        messages.success(
            request,
            f"Updated OD to {saved['outer_diameter_mm']} mm so {saved['target_volume_ml']} mL fits cleanly.",
        )
    elif request.POST.get("action") == "sync_from_spec":
        fresh = mcad.default_params_from_project(project)
        saved = mcad.save_params(project, fresh, user=request.user)
        messages.success(request, "Synced CAD dimensions from the current specification.")
    else:
        updated = {
            "template_key": request.POST.get("template_key", current["template_key"]),
            "mode": request.POST.get("mode", current["mode"]),
            "outer_diameter_mm": request.POST.get("outer_diameter_mm", current["outer_diameter_mm"]),
            "length_mm": request.POST.get("length_mm", current["length_mm"]),
            "wall_mm": request.POST.get("wall_mm", current["wall_mm"]),
            "target_volume_ml": request.POST.get("target_volume_ml", current["target_volume_ml"]),
            "print_clearance_mm": request.POST.get("print_clearance_mm", current["print_clearance_mm"]),
            "draft_angle_deg": request.POST.get("draft_angle_deg", current["draft_angle_deg"]),
            "thread_pitch_mm": request.POST.get("thread_pitch_mm", current.get("thread_pitch_mm", 1.5)),
            "include_internal_airway": request.POST.get("include_internal_airway") == "on",
            "check_valve_od_mm": request.POST.get("check_valve_od_mm", current.get("check_valve_od_mm", 6.0)),
            "material": request.POST.get("material", current.get("material", "Tritan TX2001 / PETG")),
        }
        saved = mcad.save_params(project, updated, user=request.user)
        messages.success(
            request,
            f"Mechanical CAD regenerated ({saved['outer_diameter_mm']}×{saved['length_mm']} mm · "
            f"{saved['metrics']['usable_ml']} mL usable).",
        )
    return redirect("engineering:enclosure", pk=pk)


@role_required(*WORKSPACE)
def mechanical_part_stl(request, pk, part_key):
    from django.http import HttpResponse, Http404
    from . import mechanical_cad as mcad
    project = services.get_project_or_404(request.user, pk)
    params = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    parts = mcad.build_parts(params)
    if part_key == "assembly":
        tris = []
        for p in parts:
            tris.extend(p["triangles"])
        stl_bytes = mcad.triangles_to_binary_stl(tris, f"SpecForge {project.title} Assembly")
        fname = f"{(project.title or 'product').replace(' ', '_')}_assembly.stl"
    else:
        match = next((p for p in parts if p["key"] == part_key), None)
        if not match:
            raise Http404("Part not found")
        stl_bytes = mcad.triangles_to_binary_stl(match["triangles"], f"SpecForge {match['name']}")
        fname = f"{part_key}.stl"
    resp = HttpResponse(stl_bytes, content_type="application/octet-stream")
    disp = "attachment" if request.GET.get("download") == "1" else "inline"
    resp["Content-Disposition"] = f'{disp}; filename="{fname}"'
    return resp


@role_required(*WORKSPACE)
def mechanical_download_scad(request, pk):
    from django.http import HttpResponse
    from . import mechanical_cad as mcad
    project = services.get_project_or_404(request.user, pk)
    params = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    scad = mcad.generate_scad(project.title or str(project), params)
    safe = (project.title or "product").replace(" ", "_")
    resp = HttpResponse(scad, content_type="text/plain; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{safe}_mechanical.scad"'
    return resp


@role_required(*WORKSPACE)
def mechanical_drawing_svg(request, pk):
    from django.http import HttpResponse
    from . import mechanical_cad as mcad
    project = services.get_project_or_404(request.user, pk)
    params = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    svg = mcad.generate_2d_drawing_svg(project.title or str(project), params)
    safe = (project.title or "product").replace(" ", "_")
    resp = HttpResponse(svg, content_type="image/svg+xml; charset=utf-8")
    if request.GET.get("download") == "1":
        resp["Content-Disposition"] = f'attachment; filename="{safe}_drawing_2d.svg"'
    return resp


@role_required(*WORKSPACE)
def mechanical_download_zip(request, pk):
    from django.http import HttpResponse
    from . import mechanical_cad as mcad
    project = services.get_project_or_404(request.user, pk)
    params = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    zbytes = mcad.build_zip_bundle(project, params)
    safe = (project.title or "product").replace(" ", "_")
    resp = HttpResponse(zbytes, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{safe}_3d_print_bundle.zip"'
    return resp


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


# ---------------------------------------------------------------------------
# Universal Prototype Build Kit (Make vs. Buy + DIY Assembly + Bench Tests)
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def prototype_kit(request, pk):
    from specs.services.safety_gate import evaluate_spec_safety
    from . import mechanical_cad as mcad
    from . import prototype_kit as pkit
    from .models import PrototypeKitItem

    project, ctx = _project_ctx(request, pk, "prototype_kit")
    kit = pkit.get_or_create_kit(project)
    stats = pkit.get_kit_stats(kit)
    cad_params = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    mating_specs = mcad.get_mating_specs(cad_params)
    spec_text = pkit._gather_spec_text(project)
    safety_gate = evaluate_spec_safety(project, spec_text)

    ctx.update({
        "kit": kit,
        "stats": stats,
        "make_items": list(kit.items.filter(kind=PrototypeKitItem.Kind.MAKE_3D_PRINT)),
        "buy_items": list(kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF)),
        "assembly_steps": list(kit.assembly_steps.all()),
        "bench_tests": list(kit.bench_tests.all()),
        "mating_specs": mating_specs,
        "safety_gate": safety_gate,
        "has_mech_cad": project.is_mechanical or project.product_type == "hybrid" or (mcad.get_latest_params(project) is not None),
    })
    return render(request, "engineering/prototype_kit.html", ctx)


@require_POST
@role_required("can_engineer", "is_admin")
def prototype_kit_regenerate(request, pk):
    from . import prototype_kit as pkit

    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    pkit.generate_prototype_kit(project, preserve_custom=True)
    messages.success(request, "Prototype Build Kit regenerated from current Spec & CAD mating dimensions.")
    return redirect("engineering:prototype_kit", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def prototype_kit_enhance(request, pk):
    from . import prototype_kit as pkit

    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    ok, msg = pkit.enhance_kit_with_ai(project)
    if ok:
        messages.success(request, msg)
    else:
        messages.warning(request, msg)
    return redirect("engineering:prototype_kit", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def prototype_kit_toggle_item(request, pk, item_id):
    from django.shortcuts import get_object_or_404
    from .models import PrototypeKitItem

    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    item = get_object_or_404(PrototypeKitItem, pk=item_id, kit__project=project)
    item.is_acquired = not item.is_acquired
    item.save(update_fields=["is_acquired"])
    return redirect("engineering:prototype_kit", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def prototype_kit_add_item(request, pk):
    from decimal import Decimal
    from . import prototype_kit as pkit
    from .models import PrototypeKitItem

    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    kit = pkit.get_or_create_kit(project)
    name = (request.POST.get("name") or "").strip()[:200]
    if not name:
        messages.error(request, "Please enter a part name.")
        return redirect("engineering:prototype_kit", pk=pk)

    kind = request.POST.get("kind") or PrototypeKitItem.Kind.BUY_OFF_SHELF
    if kind not in (PrototypeKitItem.Kind.MAKE_3D_PRINT, PrototypeKitItem.Kind.BUY_OFF_SHELF):
        kind = PrototypeKitItem.Kind.BUY_OFF_SHELF

    try:
        cost = Decimal(request.POST.get("est_proto_cost") or "0.00").quantize(Decimal("0.01"))
    except Exception:
        cost = Decimal("0.00")

    spec = (request.POST.get("standard_spec") or "").strip()[:250]
    local_hint = (request.POST.get("local_hint") or "").strip()[:250]
    mating_note = (request.POST.get("mating_note") or "").strip()[:300]
    qty = (request.POST.get("qty_for_one") or "1").strip()[:60]
    category = (request.POST.get("category") or "Custom Part").strip()[:80]
    buy_links = (
        pkit.build_supplier_links(
            f"{name} {spec}".strip(),
            include_electronics=(project.product_type in ("electronic", "hybrid")),
        )
        if kind == PrototypeKitItem.Kind.BUY_OFF_SHELF
        else []
    )

    PrototypeKitItem.objects.create(
        kit=kit,
        kind=kind,
        order=kit.items.filter(kind=kind).count() + 1,
        name=name,
        category=category,
        standard_spec=spec,
        qty_for_one=qty,
        est_proto_cost=max(Decimal("0.00"), cost),
        mating_note=mating_note,
        local_hint=local_hint,
        buy_links=buy_links,
        is_custom=True,
    )
    messages.success(request, f"Added '{name}' to your Prototype Build Kit.")
    return redirect("engineering:prototype_kit", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def prototype_kit_delete_item(request, pk, item_id):
    from django.shortcuts import get_object_or_404
    from .models import PrototypeKitItem

    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    item = get_object_or_404(PrototypeKitItem, pk=item_id, kit__project=project)
    name = item.name
    item.delete()
    messages.success(request, f"Removed '{name}' from Prototype Build Kit.")
    return redirect("engineering:prototype_kit", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def prototype_kit_toggle_step(request, pk, step_id):
    from django.shortcuts import get_object_or_404
    from .models import PrototypeAssemblyStep

    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    step = get_object_or_404(PrototypeAssemblyStep, pk=step_id, kit__project=project)
    step.is_done = not step.is_done
    step.save(update_fields=["is_done"])
    return redirect("engineering:prototype_kit", pk=pk)


@require_POST
@role_required("can_engineer", "is_admin")
def prototype_kit_test_status(request, pk, test_id):
    from django.shortcuts import get_object_or_404
    from .models import PrototypeBenchTest

    project = services.get_project_or_404(request.user, pk)
    if not services.can_edit(request.user, project):
        raise PermissionDenied
    test_obj = get_object_or_404(PrototypeBenchTest, pk=test_id, kit__project=project)
    new_status = request.POST.get("status", test_obj.status)
    if new_status in (
        PrototypeBenchTest.Status.UNTESTED,
        PrototypeBenchTest.Status.PASS,
        PrototypeBenchTest.Status.FAIL,
    ):
        test_obj.status = new_status
    if "notes" in request.POST:
        test_obj.notes = (request.POST.get("notes") or "").strip()[:1000]
    test_obj.save(update_fields=["status", "notes"])
    return redirect("engineering:prototype_kit", pk=pk)


@role_required(*WORKSPACE)
def prototype_kit_csv(request, pk):
    from django.http import HttpResponse
    from . import prototype_kit as pkit

    project = services.get_project_or_404(request.user, pk)
    kit = pkit.get_or_create_kit(project)
    csv_text = pkit.render_shopping_list_csv(kit)
    safe_name = (project.title or "product").replace(" ", "_")
    resp = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{safe_name}_prototype_shopping_list.csv"'
    return resp
