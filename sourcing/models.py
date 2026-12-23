"""Sourcing & Manufacturing Bridge (Phase 3).

The mission lever: collapse sourcing/quoting latency and the DFM feedback loop.

- RFQ → RFQLine: a request for quote, built from the engineering BOM.
- RFQInvitation: which supplier/manufacturer orgs are asked to quote.
- Quote → QuoteLine: a vendor's response, line-by-line, with lead time + MOQ.
- Award: the (human) decision to award an RFQ to a quote.
- DFMReview → DFMFinding: a manufacturer's design-for-manufacturing feedback loop.

All references to a project use specs.Product (the project root), consistent
with the rest of the workspace.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models

from accounts.models import Organization
from engineering.models import BomLine
from specs.models import Product


class RFQ(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        CLOSED = "closed", "Closed for quoting"
        AWARDED = "awarded", "Awarded"
        CANCELLED = "cancelled", "Cancelled"

    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="rfqs")
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    target_volume = models.PositiveIntegerField(default=10000)
    due_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    @property
    def line_count(self):
        return self.lines.count()


class RFQLine(models.Model):
    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name="lines")
    bom_line = models.ForeignKey(
        BomLine, null=True, blank=True, on_delete=models.SET_NULL, related_name="rfq_lines"
    )
    order = models.PositiveIntegerField(default=0)
    description = models.CharField(max_length=300)
    quantity = models.PositiveIntegerField(default=1)
    target_unit_cost = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.description


class RFQInvitation(models.Model):
    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        VIEWED = "viewed", "Viewed"
        QUOTED = "quoted", "Quoted"
        DECLINED = "declined", "Declined"

    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name="invitations")
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="rfq_invitations"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.INVITED)
    invited_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("rfq", "organization")

    def __str__(self):
        return f"{self.organization} ← {self.rfq}"


class Quote(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        WITHDRAWN = "withdrawn", "Withdrawn"

    rfq = models.ForeignKey(RFQ, on_delete=models.CASCADE, related_name="quotes")
    supplier_org = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="quotes"
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    lead_time_days = models.PositiveIntegerField(default=0)
    valid_until = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        unique_together = ("rfq", "supplier_org")

    def __str__(self):
        return f"Quote from {self.supplier_org} for {self.rfq}"

    @property
    def total_unit_cost(self) -> Decimal:
        return sum((l.extended for l in self.lines.all()), Decimal("0")).quantize(Decimal("0.01"))

    @property
    def is_awarded(self):
        return hasattr(self, "award")


class QuoteLine(models.Model):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    rfq_line = models.ForeignKey(RFQLine, on_delete=models.CASCADE, related_name="quote_lines")
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    moq = models.PositiveIntegerField(default=1, help_text="Minimum order quantity.")
    lead_time_days = models.PositiveIntegerField(default=0)
    alt_part = models.CharField(max_length=200, blank=True, help_text="Proposed alternate part.")
    notes = models.CharField(max_length=300, blank=True)

    def __str__(self):
        return f"{self.rfq_line} @ {self.unit_cost}"

    @property
    def extended(self) -> Decimal:
        return (Decimal(self.rfq_line.quantity) * self.unit_cost).quantize(Decimal("0.01"))


class Award(models.Model):
    rfq = models.OneToOneField(RFQ, on_delete=models.CASCADE, related_name="award")
    quote = models.OneToOneField(Quote, on_delete=models.CASCADE, related_name="award")
    awarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Award: {self.rfq} → {self.quote.supplier_org}"


# ---------------------------------------------------------------------------
# Design-for-Manufacturing (DFM) review loop
# ---------------------------------------------------------------------------
class DFMReview(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETE = "complete", "Complete"

    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="dfm_reviews")
    manufacturer_org = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.SET_NULL, related_name="dfm_reviews"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    summary = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    attachment = models.FileField(upload_to="dfm_attachments/%Y/%m/", blank=True, null=True)
    attachment_name = models.CharField(max_length=200, blank=True)
    attachment_content_b64 = models.TextField(blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"DFM review of {self.project} ({self.get_status_display()})"

    @property
    def open_findings(self):
        return self.findings.exclude(status__in=["addressed", "waived"]).count()


class DFMFinding(models.Model):
    class Severity(models.TextChoices):
        INFO = "info", "Info"
        MINOR = "minor", "Minor"
        MAJOR = "major", "Major"
        BLOCKER = "blocker", "Blocker"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ADDRESSED = "addressed", "Addressed"
        WAIVED = "waived", "Waived"

    review = models.ForeignKey(DFMReview, on_delete=models.CASCADE, related_name="findings")
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.MINOR)
    category = models.CharField(max_length=80, blank=True)
    description = models.TextField()
    recommendation = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    raised_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.get_severity_display()}] {self.description[:50]}"
