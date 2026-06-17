"""Engineering workspace business logic: access, seeding, component changes."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.permissions import get_profile
from specs.models import Product

from .models import (
    BomLine,
    ComponentCategory,
    DesignDecision,
    ProjectComponent,
    SpecReview,
)


def visible_projects(user):
    """Projects (specs.Product) this user may see, via the participant graph.

    - Platform admins / managers: all projects with a specification.
    - Everyone else: projects where they (or their org) participate, plus any they
      own or are legacy-assigned to (fallback during the Phase 2.5 cutover).
    """
    base = Product.objects.filter(specification__isnull=False)
    profile = get_profile(user)
    if user.is_superuser or (profile and profile.can_manage):
        return base
    return base.filter(
        Q(project__participants__user=user)
        | Q(owner=user)
        | Q(assignments__engineer=user)
    ).distinct()


def get_project_or_404(user, pk) -> Product:
    return get_object_or_404(visible_projects(user), pk=pk)


def can_edit(user, project) -> bool:
    profile = get_profile(user)
    if not profile:
        return False
    if profile.can_manage:
        return True
    return project.assignments.filter(engineer=user).exists()


def get_or_create_review(project) -> SpecReview:
    review, _ = SpecReview.objects.get_or_create(project=project)
    return review


@transaction.atomic
def seed_bom_from_spec(project, force=False) -> int:
    """Copy the Phase 1 spec BOM into editable engineering BOM lines.

    Returns the number of lines created. No-op if lines already exist (unless force).
    """
    if project.bom_lines.exists() and not force:
        return 0
    spec = getattr(project, "specification", None)
    if not spec:
        return 0
    if force:
        project.bom_lines.all().delete()

    created = 0
    for item in spec.bom_items.all():
        BomLine.objects.create(
            project=project,
            order=item.order,
            name=item.component,
            category=_guess_category(item.category, item.component),
            description=item.description,
            quantity=item.quantity,
            unit_cost=item.unit_cost,
            notes=item.supplier_hint,
        )
        created += 1
    return created


def _guess_category(raw: str, name: str) -> str:
    text = f"{raw} {name}".lower()
    mapping = {
        ComponentCategory.MCU: ("mcu", "microcontroller", "processor", "soc"),
        ComponentCategory.DISPLAY: ("display", "lcd", "oled", "screen"),
        ComponentCategory.BATTERY: ("battery", "li-po", "lipo", "cell"),
        ComponentCategory.SPEAKER: ("speaker", "audio", "amp"),
        ComponentCategory.CHARGING: ("charg", "usb-c", "usb c"),
        ComponentCategory.WIRELESS: ("ble", "bluetooth", "wifi", "wi-fi", "radio"),
        ComponentCategory.LED: ("led", "light"),
        ComponentCategory.SENSOR: ("sensor",),
        ComponentCategory.MEMORY: ("flash", "memory", "storage", "sd"),
        ComponentCategory.ENCLOSURE: ("enclosure", "case", "shell", "lens", "housing"),
        ComponentCategory.INPUT: ("button", "keypad", "switch", "d-pad"),
    }
    for cat, words in mapping.items():
        if any(w in text for w in words):
            return cat
    return ComponentCategory.OTHER


@transaction.atomic
def change_component(project, category, *, component=None, name_override="",
                     quantity=1, unit_cost_override=None, supplier=None,
                     reason="", user=None) -> ProjectComponent:
    """Select/replace the component for a category and log a DesignDecision."""
    existing = project.components.filter(category=category).first()
    old_label = existing.display_name if existing else "(none)"

    pc, _ = ProjectComponent.objects.update_or_create(
        project=project,
        category=category,
        defaults={
            "component": component,
            "name_override": name_override,
            "quantity": quantity or 1,
            "unit_cost_override": unit_cost_override,
            "supplier": supplier,
            "selected_by": user,
        },
    )

    new_label = pc.display_name
    if old_label != new_label:
        DesignDecision.objects.create(
            project=project,
            category=category,
            title=f"Changed {pc.get_category_display()}",
            original_value=old_label,
            new_value=new_label,
            reason=reason or "Component selection updated.",
            engineer=user,
        )
        # Flag selected design concepts as stale — they were generated from old components
        try:
            from .design import flag_stale_concepts
            from .models import DesignImpactEvent
            change_desc = f"{pc.get_category_display()} changed: {old_label} → {new_label}"
            flag_stale_concepts(project, reason=change_desc)
            # Log impact event so engineers can see what needs regeneration
            layout = getattr(project, "internal_layout", None)
            DesignImpactEvent.objects.create(
                project=project,
                component_category=category,
                change_description=change_desc,
                affected_layout=True,
                affected_concepts=True,
                affected_enclosure=True,
            )
            # Mark layout as stale via hash mismatch (no explicit field needed —
            # InternalLayoutPlan.is_stale() compares component_hash at query time)
        except Exception:
            pass
        # Emit a lifecycle event so the agent runtime can react (cost/risk re-eval).
        try:
            from pipeline import events
            from pipeline.models import Verb
            from pipeline.services import ensure_project
            events.emit(Verb.COMPONENT_CHANGED, project=ensure_project(project),
                        actor_user=user,
                        summary=f"{pc.get_category_display()} changed: {old_label} → {new_label}",
                        target=pc)
        except Exception:
            pass
    return pc


def project_cost_summary(project) -> dict:
    lines = project.bom_lines.all()
    bom_total = sum((l.line_total for l in lines), Decimal("0"))
    components = project.components.all()
    comp_total = sum((c.line_total for c in components), Decimal("0"))
    return {
        "bom_total": bom_total.quantize(Decimal("0.01")),
        "component_total": comp_total.quantize(Decimal("0.01")),
        "line_count": len(lines),
    }


def project_progress(project) -> dict:
    """Lightweight progress metric from task completion + review status."""
    tasks = project.tasks.all()
    total = len(tasks)
    done = sum(1 for t in tasks if t.is_done)
    pct = round(done / total * 100) if total else 0
    return {"total": total, "done": done, "pct": pct}


def set_review(project, status, summary, user) -> SpecReview:
    review = get_or_create_review(project)
    review.status = status
    review.summary = summary
    review.reviewer = user
    review.decided_at = timezone.now()
    review.save()
    return review
