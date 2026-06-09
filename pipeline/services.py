"""Pipeline service helpers: project creation, participants, access."""

from __future__ import annotations

from django.db import transaction
from django.db.models import Q

from accounts.models import Organization
from accounts.permissions import get_profile
from specs.models import Product

from . import engine
from .models import Project, ProjectParticipant, ProjectRole, StageKey

# Map a Phase-1/2 review status onto a starting lifecycle phase.
_REVIEW_TO_PHASE = {
    "pending": StageKey.REQUIREMENTS,
    "clarification": StageKey.REQUIREMENTS,
    "approved": StageKey.ENGINEERING,
    "rejected": StageKey.REQUIREMENTS,
}


@transaction.atomic
def ensure_project(product: Product) -> Project:
    """Create the Project wrapper for a Product (idempotent), with stages."""
    project = getattr(product, "project", None)
    if project is None:
        review = getattr(product, "spec_review", None)
        phase = _REVIEW_TO_PHASE.get(review.status if review else "pending", StageKey.REQUIREMENTS)
        project = Project.objects.create(
            product=product,
            code=f"PRJ-{product.pk:04d}",
            current_phase=phase,
        )
    engine.ensure_stages(project)
    # Activate the current phase stage if nothing is active yet.
    if not project.stages.filter(status="active").exists():
        engine.enter_stage(project, project.current_phase)
    return project


def add_participant(project, *, user=None, organization=None, role=ProjectRole.ENGINEER,
                    can_approve_gates=False, invited_by=None) -> ProjectParticipant:
    p, _ = ProjectParticipant.objects.get_or_create(
        project=project, user=user, organization=organization,
        defaults={
            "project_role": role,
            "can_approve_gates": can_approve_gates,
            "invited_by": invited_by,
        },
    )
    return p


def visible_project_ids(user):
    """Product IDs the user may see, via the participant graph (+ legacy fallback)."""
    profile = get_profile(user)
    if user.is_superuser or (profile and profile.can_manage):
        return None  # sentinel: all
    return set(
        Product.objects.filter(
            Q(project__participants__user=user)
            | Q(owner=user)
            | Q(assignments__engineer=user)  # legacy fallback during cutover
        ).values_list("id", flat=True)
    )
