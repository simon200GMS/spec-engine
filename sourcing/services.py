"""Sourcing business logic: RFQ lifecycle, quoting, award, DFM — wired to the
stage machine and event log."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Organization
from accounts.permissions import get_profile
from engineering.models import DesignDecision
from pipeline import engine, events, services as pipeline_services
from pipeline.models import StageKey, Verb

from .models import RFQ, Award, DFMFinding, DFMReview, Quote, QuoteLine, RFQInvitation, RFQLine


# ---------------------------------------------------------------------------
# RFQ creation & sending
# ---------------------------------------------------------------------------
@transaction.atomic
def create_rfq_from_bom(project, user, title="", volume=None) -> RFQ:
    """Build an RFQ with one line per BOM line."""
    rfq = RFQ.objects.create(
        project=project,
        title=title or f"RFQ — {project.title or project}",
        target_volume=volume or 10000,
        created_by=user,
    )
    for bl in project.bom_lines.all():
        RFQLine.objects.create(
            rfq=rfq, bom_line=bl, order=bl.order,
            description=f"{bl.name}{(' — ' + bl.description) if bl.description else ''}",
            quantity=bl.quantity, target_unit_cost=bl.unit_cost or None,
        )
    return rfq


@transaction.atomic
def send_rfq(rfq, user):
    rfq.status = RFQ.Status.SENT
    rfq.sent_at = timezone.now()
    rfq.save(update_fields=["status", "sent_at"])
    # Ensure SUPPLIER_SELECTION stage is active.
    proj = pipeline_services.ensure_project(rfq.project)
    engine.enter_stage(proj, StageKey.SUPPLIER_SELECTION, actor_user=user)
    events.emit(
        Verb.RFQ_SENT, project=proj, actor_user=user,
        summary=f"RFQ '{rfq.title}' sent to {rfq.invitations.count()} vendor(s)", target=rfq,
    )


def invite_org(rfq, organization) -> RFQInvitation:
    inv, _ = RFQInvitation.objects.get_or_create(rfq=rfq, organization=organization)
    return inv


def invitable_orgs():
    return Organization.objects.filter(
        kind__in=[Organization.Kind.SUPPLIER, Organization.Kind.MANUFACTURER]
    )


# ---------------------------------------------------------------------------
# Vendor side (supplier / manufacturer portal)
# ---------------------------------------------------------------------------
def vendor_orgs(user):
    """Supplier/manufacturer orgs this user belongs to."""
    return Organization.objects.filter(
        memberships__user=user,
        kind__in=[Organization.Kind.SUPPLIER, Organization.Kind.MANUFACTURER],
    )


def rfqs_for_user(user):
    """RFQs a vendor user is invited to quote."""
    return RFQ.objects.filter(
        invitations__organization__in=vendor_orgs(user),
        status__in=[RFQ.Status.SENT, RFQ.Status.CLOSED],
    ).distinct()


@transaction.atomic
def start_quote(rfq, organization, user) -> Quote:
    quote, created = Quote.objects.get_or_create(
        rfq=rfq, supplier_org=organization, defaults={"submitted_by": user}
    )
    if created:
        for line in rfq.lines.all():
            QuoteLine.objects.create(
                quote=quote, rfq_line=line,
                unit_cost=line.target_unit_cost or Decimal("0"),
            )
    RFQInvitation.objects.filter(rfq=rfq, organization=organization).update(
        status=RFQInvitation.Status.VIEWED
    )
    return quote


@transaction.atomic
def submit_quote(quote, user):
    quote.status = Quote.Status.SUBMITTED
    quote.submitted_by = user
    quote.submitted_at = timezone.now()
    quote.save(update_fields=["status", "submitted_by", "submitted_at"])
    RFQInvitation.objects.filter(rfq=quote.rfq, organization=quote.supplier_org).update(
        status=RFQInvitation.Status.QUOTED
    )
    proj = pipeline_services.ensure_project(quote.rfq.project)
    events.emit(
        Verb.QUOTE_RECEIVED, project=proj, actor_user=user,
        summary=f"{quote.supplier_org} quoted {quote.total_unit_cost}/unit "
                f"({quote.lead_time_days}d lead) for '{quote.rfq.title}'",
        target=quote,
    )


# ---------------------------------------------------------------------------
# Comparison & award
# ---------------------------------------------------------------------------
def rank_quotes(rfq):
    """Submitted quotes ranked by total unit cost (then lead time)."""
    quotes = list(rfq.quotes.filter(status=Quote.Status.SUBMITTED).prefetch_related("lines"))
    scored = [
        {
            "quote": q,
            "total": q.total_unit_cost,
            "lead_time": q.lead_time_days,
            "lines": q.lines.count(),
        }
        for q in quotes
    ]
    scored.sort(key=lambda r: (r["total"], r["lead_time"]))
    for i, r in enumerate(scored):
        r["rank"] = i + 1
        r["is_best_cost"] = i == 0
    return scored


@transaction.atomic
def award(rfq, quote, user, reason="") -> Award:
    """Award an RFQ to a quote (human decision). Closes the RFQ, writes the
    chosen costs back to the BOM, logs a design decision, advances the stage."""
    aw = Award.objects.create(rfq=rfq, quote=quote, awarded_by=user, reason=reason)
    rfq.status = RFQ.Status.AWARDED
    rfq.save(update_fields=["status"])

    # Push awarded costs + supplier back onto the engineering BOM.
    for ql in quote.lines.select_related("rfq_line__bom_line"):
        bl = ql.rfq_line.bom_line
        if bl:
            bl.unit_cost = ql.unit_cost
            bl.notes = (f"Awarded to {quote.supplier_org} (lead {ql.lead_time_days}d)")[:300]
            bl.save(update_fields=["unit_cost", "notes"])

    DesignDecision.objects.create(
        project=rfq.project, title=f"Awarded RFQ '{rfq.title}'",
        original_value="(open RFQ)", new_value=str(quote.supplier_org),
        reason=reason or f"Lowest landed cost at {quote.total_unit_cost}/unit.",
        engineer=user,
    )

    proj = pipeline_services.ensure_project(rfq.project)
    stage = proj.stages.filter(key=StageKey.SUPPLIER_SELECTION).first()
    if stage and stage.status != stage.Status.COMPLETE:
        engine.complete_stage(proj, StageKey.SUPPLIER_SELECTION, actor_user=user)
    events.emit(
        Verb.AWARD_MADE, project=proj, actor_user=user,
        summary=f"Awarded '{rfq.title}' to {quote.supplier_org}", target=aw,
    )
    return aw


# ---------------------------------------------------------------------------
# Access
# ---------------------------------------------------------------------------
def can_manage_sourcing(user, project):
    profile = get_profile(user)
    if profile and (profile.can_manage or profile.is_owner or profile.role == "sourcing"):
        return True
    proj = getattr(project, "project", None)
    if proj:
        return proj.participants.filter(
            user=user, project_role__in=["owner", "sourcing", "program_manager", "lead_engineer"]
        ).exists()
    return user.is_superuser


def can_view_rfq(user, rfq):
    if can_manage_sourcing(user, rfq.project):
        return True
    return rfq.invitations.filter(organization__in=vendor_orgs(user)).exists()


# ---------------------------------------------------------------------------
# DFM review loop
# ---------------------------------------------------------------------------
@transaction.atomic
def request_dfm(project, manufacturer_org, user) -> DFMReview:
    review = DFMReview.objects.create(
        project=project, manufacturer_org=manufacturer_org, requested_by=user
    )
    proj = pipeline_services.ensure_project(project)
    engine.enter_stage(proj, StageKey.MANUFACTURING_REVIEW, actor_user=user)
    events.emit(
        Verb.DFM_REQUESTED, project=proj, actor_user=user,
        summary=f"DFM review requested from {manufacturer_org or 'manufacturer'}", target=review,
    )
    return review


@transaction.atomic
def add_finding(review, *, severity, description, recommendation="", category="", user=None):
    review.status = DFMReview.Status.IN_PROGRESS
    review.save(update_fields=["status"])
    finding = DFMFinding.objects.create(
        review=review, severity=severity, description=description,
        recommendation=recommendation, category=category, raised_by=user,
    )
    proj = pipeline_services.ensure_project(review.project)
    events.emit(
        Verb.DFM_FINDING, project=proj, actor_user=user,
        summary=f"DFM {finding.get_severity_display()} finding: {description[:80]}",
        target=finding,
    )
    return finding
