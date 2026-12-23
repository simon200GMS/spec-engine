"""Sourcing & manufacturing UI: RFQ management, vendor portal, DFM loop."""

from __future__ import annotations

import base64
from decimal import Decimal, InvalidOperation
from django.http import Http404, HttpResponse

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import Organization
from accounts.permissions import get_profile, role_required
from engineering import services as eng_services

from . import ai, services
from .models import RFQ, DFMFinding, DFMReview, Quote

WORKSPACE = ("can_engineer", "is_owner", "is_admin")
VENDOR = ("is_supplier", "is_manufacturer", "is_admin")


def _money(v, default="0"):
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def _project(request, pk):
    return eng_services.get_project_or_404(request.user, pk)


def _guard_manage(request, project):
    if not services.can_manage_sourcing(request.user, project):
        raise PermissionDenied("You don't manage sourcing on this project.")


# ---------------------------------------------------------------------------
# Project side — RFQ management
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE)
def rfq_list(request, pk):
    project = _project(request, pk)
    return render(request, "sourcing/rfq_list.html", {
        "project": project, "active": "sourcing",
        "rfqs": project.rfqs.all(),
        "can_edit": services.can_manage_sourcing(request.user, project),
        "has_bom": project.bom_lines.exists(),
        "progress": eng_services.project_progress(project),
    })


@require_POST
@role_required(*WORKSPACE)
def rfq_create(request, pk):
    project = _project(request, pk)
    _guard_manage(request, project)
    if not project.bom_lines.exists():
        messages.error(request, "Add BOM lines before creating an RFQ.")
        return redirect("sourcing:rfq_list", pk=pk)
    rfq = services.create_rfq_from_bom(project, request.user, title=request.POST.get("title", ""))
    messages.success(request, f"RFQ created with {rfq.line_count} lines.")
    return redirect("sourcing:rfq_detail", pk=pk, rfq_id=rfq.id)


@role_required(*WORKSPACE)
def rfq_detail(request, pk, rfq_id):
    project = _project(request, pk)
    rfq = get_object_or_404(RFQ, pk=rfq_id, project=project)
    return render(request, "sourcing/rfq_detail.html", {
        "project": project, "active": "sourcing", "rfq": rfq,
        "can_edit": services.can_manage_sourcing(request.user, project),
        "ranked": services.rank_quotes(rfq),
        "invitable": services.invitable_orgs(),
        "progress": eng_services.project_progress(project),
    })


@require_POST
@role_required(*WORKSPACE)
def rfq_invite(request, pk, rfq_id):
    project = _project(request, pk)
    _guard_manage(request, project)
    rfq = get_object_or_404(RFQ, pk=rfq_id, project=project)
    for org_id in request.POST.getlist("orgs"):
        org = Organization.objects.filter(pk=org_id).first()
        if org:
            services.invite_org(rfq, org)
    services.send_rfq(rfq, request.user)
    messages.success(request, "RFQ sent to selected vendors.")
    return redirect("sourcing:rfq_detail", pk=pk, rfq_id=rfq.id)


@require_POST
@role_required(*WORKSPACE)
def rfq_award(request, pk, rfq_id):
    project = _project(request, pk)
    _guard_manage(request, project)
    rfq = get_object_or_404(RFQ, pk=rfq_id, project=project)
    quote = get_object_or_404(Quote, pk=request.POST.get("quote_id"), rfq=rfq)
    services.award(rfq, quote, request.user, reason=request.POST.get("reason", ""))
    messages.success(request, f"Awarded to {quote.supplier_org}. BOM costs updated; stage advanced.")
    return redirect("sourcing:rfq_detail", pk=pk, rfq_id=rfq.id)


@require_POST
@role_required(*WORKSPACE)
def rfq_ai_compare(request, pk, rfq_id):
    project = _project(request, pk)
    rfq = get_object_or_404(RFQ, pk=rfq_id, project=project)
    return render(request, "sourcing/partials/ai_compare.html", {"text": ai.compare_quotes(rfq)})


# ---------------------------------------------------------------------------
# Vendor portal — supplier / manufacturer
# ---------------------------------------------------------------------------
@role_required(*VENDOR)
def vendor_inbox(request):
    return render(request, "sourcing/vendor_inbox.html", {
        "rfqs": services.rfqs_for_user(request.user),
        "vendor_orgs": services.vendor_orgs(request.user),
    })


@role_required(*VENDOR)
def quote_edit(request, rfq_id):
    rfq = get_object_or_404(RFQ, pk=rfq_id)
    org = services.vendor_orgs(request.user).filter(rfq_invitations__rfq=rfq).first()
    if not org:
        raise PermissionDenied("Your organization was not invited to this RFQ.")
    quote = services.start_quote(rfq, org, request.user)

    if request.method == "POST":
        for line in quote.lines.select_related("rfq_line"):
            line.unit_cost = _money(request.POST.get(f"cost_{line.id}"))
            line.lead_time_days = int(request.POST.get(f"lead_{line.id}") or 0)
            line.moq = int(request.POST.get(f"moq_{line.id}") or 1)
            line.save()
        quote.lead_time_days = int(request.POST.get("lead_time_days") or 0)
        quote.notes = request.POST.get("notes", "")
        quote.save(update_fields=["lead_time_days", "notes"])
        if request.POST.get("action") == "submit":
            services.submit_quote(quote, request.user)
            messages.success(request, "Quote submitted.")
            return redirect("sourcing:vendor_inbox")
        messages.success(request, "Quote saved as draft.")
        return redirect("sourcing:quote_edit", rfq_id=rfq.id)

    return render(request, "sourcing/quote_form.html", {"rfq": rfq, "quote": quote, "org": org})


# ---------------------------------------------------------------------------
# DFM review loop
# ---------------------------------------------------------------------------
@role_required(*WORKSPACE, *VENDOR)
def dfm_list(request, pk):
    project = _project(request, pk)
    profile = get_profile(request.user)
    all_mfg = Organization.objects.filter(
        kind__in=[Organization.Kind.MANUFACTURER, Organization.Kind.SUPPLIER],
        status=Organization.Status.ACTIVE,
    ).order_by("name")
    return render(request, "sourcing/dfm.html", {
        "project": project, "active": "dfm",
        "reviews": project.dfm_reviews.prefetch_related("findings"),
        "manufacturers": all_mfg,
        "can_request": services.can_manage_sourcing(request.user, project),
        "is_vendor": bool(profile and (profile.is_manufacturer or profile.is_admin)),
        "severities": DFMFinding.Severity.choices,
        "org_kinds": [
            (Organization.Kind.MANUFACTURER, "Manufacturer / Mold Maker / Factory"),
            (Organization.Kind.SUPPLIER, "Supplier / Packaging / Chemical"),
        ],
        "progress": eng_services.project_progress(project),
    })


@require_POST
@role_required(*WORKSPACE)
def dfm_request(request, pk):
    project = _project(request, pk)
    _guard_manage(request, project)
    org = Organization.objects.filter(pk=request.POST.get("manufacturer")).first()
    review = services.request_dfm(project, org, request.user)
    notes = request.POST.get("notes", "").strip()
    uploaded = request.FILES.get("attachment")
    update_fields = []
    if notes:
        review.notes = notes
        update_fields.append("notes")
    if uploaded:
        raw = uploaded.read()
        review.attachment_name = uploaded.name[:200]
        review.attachment_content_b64 = base64.b64encode(raw).decode("ascii")
        update_fields.extend(["attachment_name", "attachment_content_b64"])
    if update_fields:
        review.save(update_fields=update_fields)
    messages.success(request, "DFM review requested.")
    return redirect("sourcing:dfm_list", pk=pk)


@require_POST
@role_required(*WORKSPACE, *VENDOR)
def dfm_update_review(request, pk, review_id):
    project = _project(request, pk)
    review = get_object_or_404(DFMReview, pk=review_id, project=project)
    notes = request.POST.get("notes")
    uploaded = request.FILES.get("attachment")
    update_fields = []
    if notes is not None:
        review.notes = notes.strip()
        update_fields.append("notes")
    if uploaded:
        raw = uploaded.read()
        review.attachment_name = uploaded.name[:200]
        review.attachment_content_b64 = base64.b64encode(raw).decode("ascii")
        update_fields.extend(["attachment_name", "attachment_content_b64"])
    if update_fields:
        review.save(update_fields=update_fields)
        messages.success(request, "DFM review notes/attachment saved.")
    return redirect("sourcing:dfm_list", pk=pk)


@role_required(*WORKSPACE, *VENDOR)
def dfm_download_attachment(request, pk, review_id):
    project = _project(request, pk)
    review = get_object_or_404(DFMReview, pk=review_id, project=project)
    if not review.attachment_content_b64:
        raise Http404("No attachment on this DFM review.")
    raw = base64.b64decode(review.attachment_content_b64.encode("ascii"))
    fname = review.attachment_name or f"dfm_review_{review.id}.bin"
    resp = HttpResponse(raw, content_type="application/octet-stream")
    resp["Content-Disposition"] = f'attachment; filename="{fname}"'
    return resp


@require_POST
@role_required(*WORKSPACE)
def manufacturer_create(request, pk):
    project = _project(request, pk)
    _guard_manage(request, project)
    name = request.POST.get("name", "").strip()
    if not name:
        messages.error(request, "Supplier / manufacturer name is required.")
    else:
        kind = request.POST.get("kind", Organization.Kind.MANUFACTURER)
        if kind not in (Organization.Kind.MANUFACTURER, Organization.Kind.SUPPLIER):
            kind = Organization.Kind.MANUFACTURER
        Organization.objects.create(
            name=name[:200],
            kind=kind,
            status=Organization.Status.ACTIVE,
            country=request.POST.get("country", "").strip()[:80],
            website=request.POST.get("website", "").strip()[:200],
            metadata={
                "contact": request.POST.get("contact", "").strip()[:200],
                "specialty": request.POST.get("specialty", "").strip()[:200],
                "notes": request.POST.get("notes", "").strip()[:500],
            },
        )
        messages.success(request, f"Added “{name}” to manufacturers & suppliers.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    return redirect(next_url) if next_url else redirect("sourcing:dfm_list", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def manufacturer_update(request, pk, org_id):
    project = _project(request, pk)
    _guard_manage(request, project)
    org = get_object_or_404(
        Organization,
        pk=org_id,
        kind__in=[Organization.Kind.MANUFACTURER, Organization.Kind.SUPPLIER],
    )
    name = request.POST.get("name", "").strip()
    if name:
        org.name = name[:200]
        org.country = request.POST.get("country", "").strip()[:80]
        org.website = request.POST.get("website", "").strip()[:200]
        meta = dict(org.metadata or {})
        meta["contact"] = request.POST.get("contact", "").strip()[:200]
        meta["specialty"] = request.POST.get("specialty", "").strip()[:200]
        meta["notes"] = request.POST.get("notes", "").strip()[:500]
        org.metadata = meta
        org.save()
        messages.success(request, f"Updated “{org.name}”.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    return redirect(next_url) if next_url else redirect("sourcing:dfm_list", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def manufacturer_delete(request, pk, org_id):
    project = _project(request, pk)
    _guard_manage(request, project)
    org = get_object_or_404(
        Organization,
        pk=org_id,
        kind__in=[Organization.Kind.MANUFACTURER, Organization.Kind.SUPPLIER],
    )
    name = org.name
    org.delete()
    messages.info(request, f"Removed “{name}”.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    return redirect(next_url) if next_url else redirect("sourcing:dfm_list", pk=pk)


@require_POST
@role_required(*WORKSPACE, *VENDOR)
def dfm_add_finding(request, pk, review_id):
    project = _project(request, pk)
    review = get_object_or_404(DFMReview, pk=review_id, project=project)
    desc = request.POST.get("description", "").strip()
    if desc:
        services.add_finding(
            review, severity=request.POST.get("severity", "minor"),
            description=desc, recommendation=request.POST.get("recommendation", ""),
            category=request.POST.get("category", ""), user=request.user,
        )
        messages.success(request, "Finding added.")
    return redirect("sourcing:dfm_list", pk=pk)


@require_POST
@role_required(*WORKSPACE)
def dfm_resolve_finding(request, pk, finding_id):
    project = _project(request, pk)
    finding = get_object_or_404(DFMFinding, pk=finding_id, review__project=project)
    status = request.POST.get("status")
    if status in dict(DFMFinding.Status.choices):
        finding.status = status
        finding.save(update_fields=["status"])
    return redirect("sourcing:dfm_list", pk=pk)
