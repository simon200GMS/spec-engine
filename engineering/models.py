"""Engineering Workspace data model (Phase 2).

This layer sits on top of the Phase 1 `specs.Product` / `specs.Specification`.
A Product that has a generated specification becomes a *project* that engineers
work on. Everything here references that Product as the project root.

Groups of tables:
- Assignment & review:   ProjectAssignment, SpecReview, SectionComment
- Hardware & sourcing:   ComponentCategory(choices), Component, Supplier,
                         ProjectComponent, BomLine
- Execution:             EngineeringTask, TaskAttachment
- History & talk:        DesignDecision, Discussion, ProjectFile
- AI:                    AssistantThread, AssistantMessage
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from specs.models import Product, SpecSection


# ---------------------------------------------------------------------------
# Shared choices
# ---------------------------------------------------------------------------
class ComponentCategory(models.TextChoices):
    # Electronic categories
    MCU = "mcu", "Microcontroller"
    DISPLAY = "display", "Display"
    BATTERY = "battery", "Battery"
    SPEAKER = "speaker", "Speaker / Audio"
    SENSOR = "sensor", "Sensor"
    LED = "led", "LED / Lighting"
    CHARGING = "charging", "Charging module"
    WIRELESS = "wireless", "Wireless module"
    MEMORY = "memory", "Memory / Storage"
    ENCLOSURE = "enclosure", "Enclosure"
    INPUT = "input", "Input / Controls"
    # Mechanical / physical categories
    BODY = "body", "Body / Housing"
    RESERVOIR = "reservoir", "Reservoir / Container"
    CAP = "cap", "Cap / Closure"
    SEAL = "seal", "Seal / O-Ring / Gasket"
    NOZZLE = "nozzle", "Mouthpiece / Nozzle"
    MECHANISM = "mechanism", "Mechanism / Mesh / Valve"
    CONSUMABLE = "consumable", "Consumable / Formula / Pod"
    PACKAGING = "packaging", "Packaging / Tray / Carton"
    FASTENER = "fastener", "Fastener / Spring / Hardware"
    CUSTOM = "custom", "Custom Category"
    OTHER = "other", "Other"


ELECTRONIC_CATEGORIES = [
    ComponentCategory.MCU,
    ComponentCategory.DISPLAY,
    ComponentCategory.BATTERY,
    ComponentCategory.SPEAKER,
    ComponentCategory.SENSOR,
    ComponentCategory.LED,
    ComponentCategory.CHARGING,
    ComponentCategory.WIRELESS,
    ComponentCategory.MEMORY,
    ComponentCategory.ENCLOSURE,
    ComponentCategory.INPUT,
    ComponentCategory.OTHER,
]

MECHANICAL_CATEGORIES = [
    ComponentCategory.BODY,
    ComponentCategory.RESERVOIR,
    ComponentCategory.CAP,
    ComponentCategory.SEAL,
    ComponentCategory.NOZZLE,
    ComponentCategory.MECHANISM,
    ComponentCategory.CONSUMABLE,
    ComponentCategory.PACKAGING,
    ComponentCategory.FASTENER,
    ComponentCategory.CUSTOM,
    ComponentCategory.OTHER,
]


# ---------------------------------------------------------------------------
# Assignment & review
# ---------------------------------------------------------------------------
class ProjectAssignment(models.Model):
    """Assigns an engineer (or manager) to a project (specs.Product)."""

    class Role(models.TextChoices):
        LEAD = "lead", "Lead engineer"
        CONTRIBUTOR = "contributor", "Contributor"
        REVIEWER = "reviewer", "Reviewer"

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="assignments"
    )
    engineer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="project_assignments",
    )
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.CONTRIBUTOR
    )
    assigned_at = models.DateTimeField(auto_now_add=True)
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        unique_together = ("project", "engineer")
        ordering = ["-assigned_at"]

    def __str__(self):
        return f"{self.engineer} → {self.project} ({self.get_role_display()})"


class SpecReview(models.Model):
    """An engineer's verdict on the AI-generated specification for a project."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CLARIFICATION = "clarification", "Clarification requested"

    project = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="spec_review"
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="spec_reviews",
    )
    summary = models.TextField(
        blank=True, help_text="Overall verdict / what needs clarifying."
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Review of {self.project}: {self.get_status_display()}"


class SectionComment(models.Model):
    """A comment attached to one section of the specification."""

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="section_comments"
    )
    section_key = models.CharField(
        max_length=40,
        choices=SpecSection.Key.choices,
        help_text="Which narrative section this comment is about.",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Comment on {self.get_section_key_display()}"


# ---------------------------------------------------------------------------
# Hardware catalog & sourcing
# ---------------------------------------------------------------------------
class Supplier(models.Model):
    name = models.CharField(max_length=160, unique=True)
    website = models.URLField(blank=True)
    contact = models.CharField(max_length=200, blank=True)
    country = models.CharField(max_length=80, blank=True)
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Component(models.Model):
    """A selectable part in the global hardware catalog.

    Reused across projects so engineers can compare options for each category
    (microcontroller, display, battery, etc.).
    """

    category = models.CharField(max_length=20, choices=ComponentCategory.choices)
    name = models.CharField(max_length=160)
    manufacturer = models.CharField(max_length=120, blank=True)
    part_number = models.CharField(max_length=120, blank=True)
    description = models.CharField(max_length=400, blank=True)

    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Lightweight, queryable spec fields useful for comparison/AI reasoning.
    power_draw_ma = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Typical active current draw in mA (for battery-life estimates).",
    )
    capacity_mah = models.PositiveIntegerField(
        null=True, blank=True, help_text="For batteries: capacity in mAh."
    )
    voltage = models.CharField(max_length=40, blank=True)
    attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text="Free-form spec key/values, e.g. {'resolution': '320x240'}.",
    )
    default_supplier = models.ForeignKey(
        Supplier,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="components",
    )
    datasheet_url = models.URLField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        mfr = f" {self.manufacturer}" if self.manufacturer else ""
        return f"{self.name}{mfr}"


class ProjectComponent(models.Model):
    """The component currently selected for a given category on a project.

    One active selection per (project, category). Changing it should be recorded
    as a DesignDecision.
    """

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="components"
    )
    category = models.CharField(max_length=20, choices=ComponentCategory.choices)
    component = models.ForeignKey(
        Component,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="selections",
    )
    # Snapshot/override fields so a selection survives catalog edits and allows
    # ad-hoc parts not yet in the catalog.
    name_override = models.CharField(max_length=160, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    unit_cost_override = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    supplier = models.ForeignKey(
        Supplier, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    notes = models.CharField(max_length=300, blank=True)
    custom_category_label = models.CharField(max_length=80, blank=True)
    is_na = models.BooleanField(default=False, help_text="Marked N/A for this product.")
    selected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("project", "category")
        ordering = ["category"]

    def __str__(self):
        return f"{self.get_category_display()}: {self.display_name}"

    @property
    def display_name(self):
        if self.name_override:
            return self.name_override
        return str(self.component) if self.component else "(not selected)"

    @property
    def unit_cost(self) -> Decimal:
        if self.unit_cost_override is not None:
            return self.unit_cost_override
        return self.component.unit_cost if self.component else Decimal("0")

    @property
    def line_total(self) -> Decimal:
        return (Decimal(self.quantity) * self.unit_cost).quantize(Decimal("0.01"))


class BomLine(models.Model):
    """A line in the engineering Bill of Materials for a project.

    Seeded from the Phase 1 spec BOM, then refined: real suppliers, costs, and
    links to catalog components.
    """

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="bom_lines"
    )
    order = models.PositiveIntegerField(default=0)
    reference = models.CharField(
        max_length=80, blank=True, help_text="Designator/ref, e.g. U1, BT1."
    )
    component = models.ForeignKey(
        Component,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bom_lines",
    )
    name = models.CharField(max_length=160)
    category = models.CharField(
        max_length=20,
        choices=ComponentCategory.choices,
        default=ComponentCategory.OTHER,
    )
    description = models.CharField(max_length=300, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    supplier = models.ForeignKey(
        Supplier, null=True, blank=True, on_delete=models.SET_NULL, related_name="bom_lines"
    )
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name

    @property
    def line_total(self) -> Decimal:
        return (Decimal(self.quantity) * self.unit_cost).quantize(Decimal("0.01"))


# ---------------------------------------------------------------------------
# Execution: tasks
# ---------------------------------------------------------------------------
class EngineeringTask(models.Model):
    class Kind(models.TextChoices):
        PCB = "pcb", "PCB Design"
        FIRMWARE = "firmware", "Firmware Development"
        MECHANICAL = "mechanical", "Mechanical Design"
        COMPLIANCE = "compliance", "Compliance Review"
        PROTOTYPE = "prototype", "Prototype Testing"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        TODO = "todo", "To do"
        IN_PROGRESS = "in_progress", "In progress"
        BLOCKED = "blocked", "Blocked"
        REVIEW = "review", "In review"
        DONE = "done", "Done"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="tasks")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TODO)
    priority = models.CharField(
        max_length=20, choices=Priority.choices, default=Priority.MEDIUM
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tasks",
    )
    due_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Priority ordering helper (critical first).
    _PRIORITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}

    class Meta:
        ordering = ["due_date", "-created_at"]

    def __str__(self):
        return self.title

    @property
    def is_done(self):
        return self.status == self.Status.DONE

    @property
    def is_overdue(self):
        return bool(
            self.due_date and not self.is_done and self.due_date < timezone.localdate()
        )


def task_attachment_path(instance, filename):
    return f"projects/{instance.task.project_id}/tasks/{instance.task_id}/{filename}"


class TaskAttachment(models.Model):
    task = models.ForeignKey(
        EngineeringTask, on_delete=models.CASCADE, related_name="attachments"
    )
    file = models.FileField(upload_to=task_attachment_path)
    label = models.CharField(max_length=160, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.label or self.file.name


# ---------------------------------------------------------------------------
# History & collaboration
# ---------------------------------------------------------------------------
class DesignDecision(models.Model):
    """An audited engineering change (e.g. swapping a component).

    Captures original vs. new, the reason, who and when — the project's change log.
    """

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="decisions"
    )
    category = models.CharField(
        max_length=20,
        choices=ComponentCategory.choices,
        blank=True,
        help_text="Hardware category affected, if applicable.",
    )
    title = models.CharField(max_length=200)
    original_value = models.CharField(max_length=300, blank=True)
    new_value = models.CharField(max_length=300, blank=True)
    reason = models.TextField()
    engineer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="decisions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class Discussion(models.Model):
    """A collaboration message on a project, from owners, engineers, or the AI."""

    class Source(models.TextChoices):
        OWNER = "owner", "Product Owner"
        ENGINEER = "engineer", "Engineer"
        INTERNAL = "internal", "Internal note"
        AI = "ai", "AI suggestion"

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="discussions"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    source = models.CharField(
        max_length=20, choices=Source.choices, default=Source.ENGINEER
    )
    body = models.TextField()
    internal_only = models.BooleanField(
        default=False, help_text="Hidden from the product owner if True."
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_source_display()} on {self.project}"


def project_file_path(instance, filename):
    return f"projects/{instance.project_id}/files/{instance.kind}/{filename}"


class ProjectFile(models.Model):
    class Kind(models.TextChoices):
        CAD = "cad", "CAD / STL / STEP"
        DRAWING = "drawing", "2D Dimensioned Drawing"
        SDS = "sds", "Material / SDS"
        LAB_REPORT = "lab_report", "Lab Test Report"
        PACKAGING = "packaging", "Packaging / Artwork"
        SPEC = "spec", "Specification"
        SCHEMATIC = "schematic", "Schematic"
        PCB = "pcb", "PCB file"
        FIRMWARE = "firmware", "Firmware"
        DATASHEET = "datasheet", "Datasheet"
        PHOTO = "photo", "Prototype photo"
        OTHER = "other", "Other"

    project = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="files")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    file = models.FileField(upload_to=project_file_path)
    title = models.CharField(max_length=200, blank=True)
    description = models.CharField(max_length=300, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)
    content = models.TextField(blank=True)  # stores raw file content in DB (Railway has ephemeral FS)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.title or self.file.name

    @property
    def is_image(self):
        return self.kind == self.Kind.PHOTO or self.file.name.lower().endswith(
            (".png", ".jpg", ".jpeg", ".gif", ".webp")
        )


# ---------------------------------------------------------------------------
# Product Design Concept
# ---------------------------------------------------------------------------
class ProductDesignConcept(models.Model):
    """A physically-grounded product design concept generated from real component data.

    Each concept stores the full spatial layout — button/speaker/port placement,
    PCB mounting points, screw bosses, and outer dimensions derived from real
    component sizes.  One concept per project can be marked as selected; the
    enclosure generator uses the selected concept instead of calling the LLM again.
    When hardware components change, is_stale is set to True so engineers know
    to regenerate or re-select.
    """

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="design_concepts"
    )
    name = models.CharField(max_length=200)
    style = models.CharField(max_length=300, blank=True)
    rationale = models.TextField(blank=True)

    # Face layout descriptions (human-readable text from AI)
    front_layout = models.TextField(blank=True)
    back_layout = models.TextField(blank=True)
    side_layout = models.TextField(blank=True)

    # Spatial placement (JSON) — all positions use x_pct/y_pct on face or mm from corner
    component_placement = models.JSONField(default=dict, blank=True)
    button_placement = models.JSONField(default=list, blank=True)
    speaker_placement = models.JSONField(default=dict, blank=True)
    screen_placement = models.JSONField(default=dict, blank=True)
    port_placement = models.JSONField(default=list, blank=True)
    battery_door = models.JSONField(default=dict, blank=True)
    pcb_mounting = models.JSONField(default=list, blank=True)
    screw_bosses = models.JSONField(default=list, blank=True)

    # Outer envelope
    outer_width_mm = models.FloatField()
    outer_depth_mm = models.FloatField()
    outer_height_mm = models.FloatField()
    wall_mm = models.FloatField(default=2.5)

    # Manufacturing
    material_suggestion = models.CharField(max_length=300, blank=True)
    manufacturing_notes = models.TextField(blank=True)

    # Status
    is_selected = models.BooleanField(default=False)
    is_stale = models.BooleanField(default=False)
    stale_reason = models.TextField(blank=True)
    component_hash = models.CharField(
        max_length=64, blank=True,
        help_text="Hash of selected components at generation time — used to detect staleness.",
    )

    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        tag = " ✓" if self.is_selected else ""
        return f"{self.name}{tag} — {self.project}"

    layout_plan = models.ForeignKey(
        "InternalLayoutPlan",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="concepts",
    )

    @property
    def dimensions_str(self):
        return f"{self.outer_width_mm:.0f}×{self.outer_depth_mm:.0f}×{self.outer_height_mm:.0f} mm"

    def get_renders(self):
        return self.renders.all()

    def has_renders(self):
        return self.renders.exists()


# ---------------------------------------------------------------------------
# Product Architecture (Design V3 Step 0 — usage-first)
# ---------------------------------------------------------------------------
class ProductArchitecture(models.Model):
    """Step 0: Detect product category and select a usage architecture.

    Generated before layout or concepts. Defines how the product is held,
    operated, and structured — not its visual style. The selected architecture
    constrains component placement strategy and drives dimension derivation.
    One record per project (OneToOne).
    """

    project = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="product_architecture"
    )
    category = models.CharField(max_length=50, blank=True)
    category_display = models.CharField(max_length=100, blank=True)
    architecture_options = models.JSONField(default=list, blank=True)
    selected_option_index = models.IntegerField(null=True, blank=True)
    # Template-driven architecture fields (Design V3.1)
    template_key = models.CharField(max_length=64, blank=True)
    region_assignments = models.JSONField(default=dict, blank=True)
    fit_analysis = models.JSONField(default=dict, blank=True)
    component_hash = models.CharField(max_length=64, blank=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Architecture for {self.project} ({self.category_display})"

    @property
    def selected_option(self) -> dict | None:
        if self.selected_option_index is None:
            return None
        try:
            return self.architecture_options[self.selected_option_index]
        except (IndexError, TypeError):
            return None

    @property
    def has_selection(self) -> bool:
        return self.selected_option_index is not None or bool(self.template_key)

    @property
    def has_template(self) -> bool:
        return bool(self.template_key)


# ---------------------------------------------------------------------------
# Internal Component Layout Plan (Design V2 Step 1)
# ---------------------------------------------------------------------------
class InternalLayoutPlan(models.Model):
    """Step 1 of Design V2: component-level internal layout for a product.

    Generated before design concepts. Drives enclosure dimensions and
    component placement in concepts. One plan per project (OneToOne).
    """

    project = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="internal_layout"
    )
    component_positions = models.JSONField(default=dict, blank=True)
    mounting_requirements = models.JSONField(default=list, blank=True)
    internal_clearances = models.JSONField(default=dict, blank=True)
    estimated_width_mm = models.FloatField()
    estimated_depth_mm = models.FloatField()
    estimated_height_mm = models.FloatField()
    space_utilization_pct = models.FloatField(default=0)
    layout_notes = models.TextField(blank=True)
    component_hash = models.CharField(max_length=64, blank=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"Layout for {self.project} "
            f"({self.estimated_width_mm:.0f}×{self.estimated_depth_mm:.0f}×{self.estimated_height_mm:.0f} mm)"
        )

    @property
    def dimensions_str(self):
        return f"{self.estimated_width_mm:.0f}×{self.estimated_depth_mm:.0f}×{self.estimated_height_mm:.0f} mm"

    def is_stale(self) -> bool:
        from engineering.design import _component_hash
        return self.component_hash != _component_hash(self.project)


# ---------------------------------------------------------------------------
# Product Render (Design V2 Step 3)
# ---------------------------------------------------------------------------
class ProductRender(models.Model):
    """An AI-generated product render image for a design concept (OpenAI DALL-E 3)."""

    VIEW_FRONT = "front"
    VIEW_SIDE = "side"
    VIEW_ISOMETRIC = "isometric"
    VIEW_INTERNAL = "internal"
    VIEW_CHOICES = [
        (VIEW_FRONT, "Front"),
        (VIEW_SIDE, "Side"),
        (VIEW_ISOMETRIC, "Isometric"),
        (VIEW_INTERNAL, "Internal Layout"),
    ]

    concept = models.ForeignKey(
        ProductDesignConcept, on_delete=models.CASCADE, related_name="renders"
    )
    view_type = models.CharField(max_length=20, choices=VIEW_CHOICES, default=VIEW_FRONT)
    image_data = models.BinaryField()
    image_format = models.CharField(max_length=20, default="svg+xml")
    prompt_used = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["view_type"]

    def __str__(self):
        return f"{self.get_view_type_display()} render for {self.concept.name}"


# ---------------------------------------------------------------------------
# Design Impact Event (Design V2 Step 6)
# ---------------------------------------------------------------------------
class DesignImpactEvent(models.Model):
    """Records when a component change affects downstream design artifacts."""

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="design_impact_events"
    )
    component_category = models.CharField(max_length=50)
    change_description = models.TextField()
    affected_layout = models.BooleanField(default=False)
    affected_concepts = models.BooleanField(default=False)
    affected_enclosure = models.BooleanField(default=False)
    resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Impact: {self.change_description[:60]}"


# ---------------------------------------------------------------------------
# AI Engineering Assistant
# ---------------------------------------------------------------------------
class AssistantThread(models.Model):
    """A conversation between an engineer and the AI assistant about a project."""

    project = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="assistant_threads"
    )
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    title = models.CharField(max_length=200, default="Engineering assistant")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} — {self.project}"


class AssistantMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "Engineer"
        ASSISTANT = "assistant", "Assistant"

    thread = models.ForeignKey(
        AssistantThread, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_role_display()}: {self.content[:40]}"


# ---------------------------------------------------------------------------
# Universal Prototype Build Kit (Make vs. Buy + DIY Assembly + Bench Tests)
# ---------------------------------------------------------------------------
class PrototypeKit(models.Model):
    """Universal 1-unit working prototype build kit for any product type.

    Splits every product into:
      1. Custom parts to 3D print (linked directly to CAD STLs)
      2. Off-the-shelf parts to buy locally or fast online (synced to CAD mating specs)
      3. Step-by-step DIY assembly guide
      4. Pass/fail prototype bench test checklist
    """

    project = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="prototype_kit"
    )
    summary = models.TextField(blank=True)
    ai_enhanced = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Prototype Kit — {self.project}"


class PrototypeKitItem(models.Model):
    class Kind(models.TextChoices):
        MAKE_3D_PRINT = "make_3d_print", "3D Print (Make)"
        BUY_OFF_SHELF = "buy_off_shelf", "Buy Locally / Online (Buy)"

    kit = models.ForeignKey(
        PrototypeKit, on_delete=models.CASCADE, related_name="items"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    order = models.PositiveIntegerField(default=0)
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=80, blank=True)
    standard_spec = models.CharField(max_length=250, blank=True)
    qty_for_one = models.CharField(max_length=60, default="1")
    est_proto_cost = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("0.00")
    )
    mating_note = models.CharField(max_length=300, blank=True)
    local_hint = models.CharField(max_length=250, blank=True)
    buy_links = models.JSONField(default=list, blank=True)

    # 3D-print specific fields
    stl_part_key = models.CharField(max_length=80, blank=True)
    print_material = models.CharField(max_length=80, blank=True)
    print_settings = models.CharField(max_length=250, blank=True)
    est_print_time = models.CharField(max_length=60, blank=True)
    est_filament_g = models.FloatField(null=True, blank=True)

    is_acquired = models.BooleanField(default=False)
    is_custom = models.BooleanField(default=False)

    class Meta:
        ordering = ["kind", "order", "id"]

    def __str__(self):
        return f"[{self.get_kind_display()}] {self.name}"


class PrototypeAssemblyStep(models.Model):
    kit = models.ForeignKey(
        PrototypeKit, on_delete=models.CASCADE, related_name="assembly_steps"
    )
    order = models.PositiveIntegerField(default=0)
    title = models.CharField(max_length=200)
    instructions = models.TextField()
    parts_used = models.CharField(max_length=300, blank=True)
    is_done = models.BooleanField(default=False)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"Step {self.order}: {self.title}"


class PrototypeBenchTest(models.Model):
    class Status(models.TextChoices):
        UNTESTED = "untested", "Untested"
        PASS = "pass", "Pass"
        FAIL = "fail", "Fail"

    kit = models.ForeignKey(
        PrototypeKit, on_delete=models.CASCADE, related_name="bench_tests"
    )
    order = models.PositiveIntegerField(default=0)
    name = models.CharField(max_length=200)
    procedure = models.TextField()
    pass_criteria = models.CharField(max_length=300)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.UNTESTED
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"
