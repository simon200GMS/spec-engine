"""Remaining lifecycle stages made operable (Phase 4 support).

Compliance, Prototyping, Production, and Launch — each as concrete records that
hang off the project (specs.Product) and tie into the stage machine.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models

from accounts.models import Organization
from specs.models import Product


# ---------------------------------------------------------------------------
# Compliance
# ---------------------------------------------------------------------------
class ComplianceItem(models.Model):
    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        IN_PROGRESS = "in_progress", "In progress"
        SUBMITTED = "submitted", "Submitted to lab"
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"
        NA = "na", "Not applicable"

    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="compliance_items")
    regime = models.CharField(max_length=80, help_text="e.g. FCC Part 15, CE/RED, CPSIA, UN 38.3.")
    market = models.CharField(max_length=80, blank=True, help_text="e.g. US, EU.")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NOT_STARTED)
    notes = models.TextField(blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["regime"]

    def __str__(self):
        return f"{self.regime} ({self.get_status_display()})"


# ---------------------------------------------------------------------------
# Prototyping
# ---------------------------------------------------------------------------
class PrototypeBuild(models.Model):
    class Phase(models.TextChoices):
        POC = "poc", "Proof of Concept"
        EVT = "evt", "EVT"
        DVT = "dvt", "DVT"
        PVT = "pvt", "PVT"

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        IN_BUILD = "in_build", "In build"
        TESTING = "testing", "Testing"
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"

    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="prototype_builds")
    phase = models.CharField(max_length=10, choices=Phase.choices, default=Phase.EVT)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    quantity = models.PositiveIntegerField(default=1)
    notes = models.TextField(blank=True)
    target_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_phase_display()} ({self.get_status_display()})"

    @property
    def tests_passed(self):
        return self.tests.filter(result="pass").count()

    @property
    def tests_total(self):
        return self.tests.count()


class TestResult(models.Model):
    class Result(models.TextChoices):
        PASS = "pass", "Pass"
        FAIL = "fail", "Fail"
        PENDING = "pending", "Pending"

    build = models.ForeignKey(PrototypeBuild, on_delete=models.CASCADE, related_name="tests")
    name = models.CharField(max_length=200)
    result = models.CharField(max_length=10, choices=Result.choices, default=Result.PENDING)
    notes = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name}: {self.get_result_display()}"


# ---------------------------------------------------------------------------
# Production
# ---------------------------------------------------------------------------
class ProductionOrder(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        PO_ISSUED = "po_issued", "PO issued"
        IN_PRODUCTION = "in_production", "In production"
        QC = "qc", "In QC"
        SHIPPED = "shipped", "Shipped"
        COMPLETE = "complete", "Complete"

    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="production_orders")
    manufacturer_org = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.SET_NULL, related_name="production_orders"
    )
    po_number = models.CharField(max_length=60, blank=True)
    quantity = models.PositiveIntegerField(default=0)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    aql = models.CharField(max_length=40, blank=True, help_text="QC sampling, e.g. AQL 2.5.")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    target_ship = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"PO {self.po_number or self.pk} ({self.get_status_display()})"

    @property
    def total_cost(self) -> Decimal:
        return (Decimal(self.quantity) * self.unit_cost).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# Launch
# ---------------------------------------------------------------------------
class LaunchItem(models.Model):
    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="launch_items")
    title = models.CharField(max_length=200)
    done = models.BooleanField(default=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title
