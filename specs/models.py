"""
Data model for the Product Specification Engine (Phase 1).

A `Product` is the business owner's raw idea. It moves through a short
workflow (draft -> intake -> generating -> complete). Once generation runs,
a single `Specification` is attached and the eleven required outputs hang off
of it: eight narrative `SpecSection`s plus three structured collections
(`Feature`, `BillOfMaterialsItem`, `CostLineItem`).
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Product(models.Model):
    """A product idea submitted by a (non-technical) business owner."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        INTAKE = "intake", "Awaiting clarifications"
        READY = "ready", "Ready to generate"
        GENERATING = "generating", "Generating"
        COMPLETE = "complete", "Complete"
        FAILED = "failed", "Generation failed"

    class ProductType(models.TextChoices):
        ELECTRONIC = "electronic", "Electronic"
        MECHANICAL = "mechanical", "Mechanical / Passive"
        HYBRID = "hybrid", "Hybrid (Mechanical + Electronics)"

    title = models.CharField(max_length=200, blank=True)
    idea = models.TextField(
        help_text="The business owner's product idea, in their own words."
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="products",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    product_type = models.CharField(
        max_length=20,
        choices=ProductType.choices,
        default=ProductType.ELECTRONIC,
        help_text="Auto-detected from the specification; can be overridden in Project Settings.",
    )
    product_type_override = models.BooleanField(
        default=False,
        help_text="True when the user manually selected the product type.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title or (self.idea[:60] + "…" if len(self.idea) > 60 else self.idea)

    def get_absolute_url(self):
        return reverse("specs:product_detail", args=[self.pk])

    @property
    def answered_questions(self):
        return self.questions.exclude(answer="").count()

    @property
    def total_questions(self):
        return self.questions.count()

    @property
    def all_questions_answered(self):
        total = self.total_questions
        return total > 0 and self.answered_questions == total

    @property
    def has_specification(self):
        return hasattr(self, "specification")

    @property
    def is_mechanical(self) -> bool:
        return self.product_type == self.ProductType.MECHANICAL

    @property
    def is_electronic(self) -> bool:
        return self.product_type == self.ProductType.ELECTRONIC


class ClarifyingQuestion(models.Model):
    """A follow-up question generated to fill gaps in the original idea."""

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="questions"
    )
    order = models.PositiveIntegerField(default=0)
    question = models.CharField(max_length=400)
    helptext = models.CharField(
        max_length=300,
        blank=True,
        help_text="Why this matters / an example answer, shown under the field.",
    )
    answer = models.TextField(blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.question

    def save(self, *args, **kwargs):
        if self.answer and not self.answered_at:
            self.answered_at = timezone.now()
        super().save(*args, **kwargs)


class Specification(models.Model):
    """The generated specification document for a product (one per product)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        FINAL = "final", "Final"

    product = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="specification"
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    currency = models.CharField(max_length=8, default="USD")
    target_unit_volume = models.PositiveIntegerField(
        default=10000,
        help_text="Annual production volume the cost estimate is based on.",
    )

    # Provenance — useful when handing the document to an engineer.
    provider = models.CharField(max_length=40, blank=True)
    model_name = models.CharField(max_length=80, blank=True)
    generated_at = models.DateTimeField(default=timezone.now)
    revision = models.PositiveIntegerField(default=1)
    validation_report = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Specification for {self.product}"

    def get_absolute_url(self):
        return reverse("specs:spec_detail", args=[self.product_id])

    # --- Cost roll-ups -----------------------------------------------------
    @property
    def bom_unit_cost(self) -> Decimal:
        total = sum((item.line_total for item in self.bom_items.all()), Decimal("0"))
        return total.quantize(Decimal("0.01"))

    @property
    def per_unit_cost(self) -> Decimal:
        """BOM cost plus all per-unit cost lines (assembly, packaging, etc.)."""
        per_unit_lines = sum(
            (
                line.amount
                for line in self.cost_lines.filter(basis=CostLineItem.Basis.PER_UNIT)
            ),
            Decimal("0"),
        )
        return (self.bom_unit_cost + per_unit_lines).quantize(Decimal("0.01"))

    @property
    def one_time_cost(self) -> Decimal:
        total = sum(
            (
                line.amount
                for line in self.cost_lines.filter(basis=CostLineItem.Basis.ONE_TIME)
            ),
            Decimal("0"),
        )
        return total.quantize(Decimal("0.01"))

    @property
    def amortized_unit_cost(self) -> Decimal:
        """Per-unit cost with one-time (tooling/NRE) costs spread over volume."""
        volume = self.target_unit_volume or 1
        amortized = self.one_time_cost / Decimal(volume)
        return (self.per_unit_cost + amortized).quantize(Decimal("0.01"))


class SpecSection(models.Model):
    """A narrative section of the specification, stored as markdown-ish text.

    Eight of the eleven required outputs are narrative and stored here, keyed by
    `key`. The remaining three (features, BOM, cost) are structured models below.
    """

    class Key(models.TextChoices):
        OVERVIEW = "overview", "1. Product Overview"
        TARGET_CUSTOMER = "target_customer", "2. Target Customer"
        USER_FLOW = "user_flow", "4. User Flow"
        HARDWARE = "hardware_requirements", "5. Hardware Requirements"
        SOFTWARE = "software_requirements", "6. Software Requirements"
        COMPLIANCE = "compliance", "9. Compliance Requirements"
        PROTOTYPE = "prototype_requirements", "10. Prototype Requirements"
        MANUFACTURING = "manufacturing_requirements", "11. Manufacturing Requirements"

    specification = models.ForeignKey(
        Specification, on_delete=models.CASCADE, related_name="sections"
    )
    key = models.CharField(max_length=40, choices=Key.choices)
    order = models.PositiveIntegerField(default=0)
    body = models.TextField(blank=True)

    class Meta:
        ordering = ["order", "id"]
        unique_together = ("specification", "key")

    def __str__(self):
        return self.get_key_display()


class Feature(models.Model):
    """A single entry in the Features List (output #3)."""

    class Priority(models.TextChoices):
        MUST = "must", "Must have"
        SHOULD = "should", "Should have"
        COULD = "could", "Could have"
        FUTURE = "future", "Future / nice to have"

    specification = models.ForeignKey(
        Specification, on_delete=models.CASCADE, related_name="features"
    )
    order = models.PositiveIntegerField(default=0)
    name = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    priority = models.CharField(
        max_length=10, choices=Priority.choices, default=Priority.MUST
    )

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class BillOfMaterialsItem(models.Model):
    """A line item in the Bill of Materials (output #8)."""

    specification = models.ForeignKey(
        Specification, on_delete=models.CASCADE, related_name="bom_items"
    )
    order = models.PositiveIntegerField(default=0)
    component = models.CharField(max_length=160)
    description = models.CharField(max_length=300, blank=True)
    category = models.CharField(
        max_length=80,
        blank=True,
        help_text="e.g. Electronics, Enclosure, Display, Power, Packaging.",
    )
    quantity = models.PositiveIntegerField(default=1)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    supplier_hint = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.component

    @property
    def line_total(self) -> Decimal:
        return (Decimal(self.quantity) * self.unit_cost).quantize(Decimal("0.01"))


class CostLineItem(models.Model):
    """A line in the Estimated Manufacturing Cost breakdown (output #7).

    Per-unit lines (assembly, test, packaging, margin) and one-time lines
    (tooling, certification, NRE) roll up into the totals on `Specification`.
    """

    class Basis(models.TextChoices):
        PER_UNIT = "per_unit", "Per unit"
        ONE_TIME = "one_time", "One-time (NRE / tooling)"

    class Category(models.TextChoices):
        COMPONENTS = "components", "Components"
        ASSEMBLY = "assembly", "Assembly & labor"
        TESTING = "testing", "Testing & QA"
        PACKAGING = "packaging", "Packaging"
        LOGISTICS = "logistics", "Logistics & duties"
        TOOLING = "tooling", "Tooling & molds"
        CERTIFICATION = "certification", "Certification"
        OVERHEAD = "overhead", "Overhead"
        MARGIN = "margin", "Margin"
        OTHER = "other", "Other"

    specification = models.ForeignKey(
        Specification, on_delete=models.CASCADE, related_name="cost_lines"
    )
    order = models.PositiveIntegerField(default=0)
    label = models.CharField(max_length=160)
    category = models.CharField(
        max_length=20, choices=Category.choices, default=Category.OTHER
    )
    basis = models.CharField(
        max_length=10, choices=Basis.choices, default=Basis.PER_UNIT
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.label


class SpecRevisionSnapshot(models.Model):
    """Lightweight archive of prior specification revisions when answers are edited or fixed."""

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="revision_snapshots"
    )
    revision = models.PositiveIntegerField()
    generated_at = models.DateTimeField()
    provider = models.CharField(max_length=60, blank=True)
    model_name = models.CharField(max_length=120, blank=True)
    bom_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    amortized_unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    answers_snapshot = models.JSONField(default=list, blank=True)
    validation_status = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-revision", "-created_at"]

    def __str__(self):
        return f"{self.product} — Rev {self.revision}"
