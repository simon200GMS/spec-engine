"""Lifecycle foundation (Phase 2.5).

Turns a `specs.Product` (the thing) into a `Project` (the development effort) that
flows through gated, partly-concurrent stages, with a collaboration graph of
participants and an append-only event log that drives notifications + analytics.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

from accounts.models import Organization
from specs.models import Product


# ---------------------------------------------------------------------------
# Stage vocabulary
# ---------------------------------------------------------------------------
class StageKey(models.TextChoices):
    IDEA = "idea", "Idea"
    REQUIREMENTS = "requirements", "Requirements"
    ENGINEERING = "engineering", "Engineering"
    PROTOTYPING = "prototyping", "Prototyping"
    MANUFACTURING_REVIEW = "manufacturing_review", "Manufacturing Review (DFM)"
    SUPPLIER_SELECTION = "supplier_selection", "Supplier Selection"
    COST_OPTIMIZATION = "cost_optimization", "Cost Optimization"
    COMPLIANCE = "compliance", "Compliance"
    PRODUCTION = "production", "Production"
    LAUNCH = "launch", "Launch"
    # side states
    ON_HOLD = "on_hold", "On hold"
    CANCELLED = "cancelled", "Cancelled"
    COMPLETED = "completed", "Completed"


class ProjectRole(models.TextChoices):
    OWNER = "owner", "Product Owner"
    PROGRAM_MANAGER = "program_manager", "Program Manager"
    LEAD_ENGINEER = "lead_engineer", "Lead Engineer"
    ENGINEER = "engineer", "Engineer"
    MANUFACTURER = "manufacturer", "Manufacturer"
    SUPPLIER = "supplier", "Supplier"
    COMPLIANCE = "compliance", "Compliance"
    SOURCING = "sourcing", "Sourcing"
    REVIEWER = "reviewer", "Reviewer"
    GUEST = "guest", "Guest"


# ---------------------------------------------------------------------------
# Project (the development effort)
# ---------------------------------------------------------------------------
class Project(models.Model):
    class Health(models.TextChoices):
        ON_TRACK = "on_track", "On track"
        AT_RISK = "at_risk", "At risk"
        BLOCKED = "blocked", "Blocked"
        DONE = "done", "Done"

    product = models.OneToOneField(
        Product, on_delete=models.CASCADE, related_name="project"
    )
    owner_org = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="owned_projects",
    )
    code = models.CharField(max_length=20, unique=True)
    current_phase = models.CharField(
        max_length=30, choices=StageKey.choices, default=StageKey.REQUIREMENTS
    )
    health = models.CharField(
        max_length=20, choices=Health.choices, default=Health.ON_TRACK
    )
    target_launch = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.code} · {self.product}"

    @property
    def title(self):
        return self.product.title or str(self.product)


class ProjectParticipant(models.Model):
    """The collaboration graph + access control: who can see/act on a project."""

    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="participants"
    )
    organization = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.CASCADE, related_name="project_participations",
    )
    project_role = models.CharField(
        max_length=20, choices=ProjectRole.choices, default=ProjectRole.ENGINEER
    )
    stage_scope = models.JSONField(
        default=list, blank=True, help_text="Stage keys this participant may act in; [] = all."
    )
    can_approve_gates = models.BooleanField(default=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["project_role"]

    def __str__(self):
        who = self.user.get_username() if self.user else (self.organization or "?")
        return f"{who} · {self.get_project_role_display()}"


# ---------------------------------------------------------------------------
# Stage state machine
# ---------------------------------------------------------------------------
class StageDefinition(models.Model):
    """Template/config for a lifecycle stage (seeded, editable in admin)."""

    key = models.CharField(max_length=30, choices=StageKey.choices, unique=True)
    order = models.PositiveIntegerField(default=0)
    default_owner_role = models.CharField(
        max_length=20, choices=ProjectRole.choices, default=ProjectRole.PROGRAM_MANAGER
    )
    target_duration_days = models.PositiveIntegerField(default=7)
    can_run_parallel_with = models.JSONField(default=list, blank=True)
    has_gate = models.BooleanField(default=False)

    class Meta:
        ordering = ["order"]

    def __str__(self):
        return self.get_key_display()


class ProjectStage(models.Model):
    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "Not started"
        ACTIVE = "active", "Active"
        BLOCKED = "blocked", "Blocked"
        READY_FOR_GATE = "ready_for_gate", "Ready for gate"
        COMPLETE = "complete", "Complete"
        SKIPPED = "skipped", "Skipped"

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="stages")
    key = models.CharField(max_length=30, choices=StageKey.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NOT_STARTED
    )
    owner = models.ForeignKey(
        ProjectParticipant, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    assigned_org = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    started_at = models.DateTimeField(null=True, blank=True)
    sla_due_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    blocked_reason = models.CharField(max_length=300, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("project", "key")
        ordering = ["order"]

    def __str__(self):
        return f"{self.project.code} · {self.get_key_display()} ({self.get_status_display()})"

    @property
    def is_overdue(self):
        return bool(
            self.sla_due_at
            and self.status in {self.Status.ACTIVE, self.Status.BLOCKED, self.Status.READY_FOR_GATE}
            and self.sla_due_at < timezone.now()
        )

    @property
    def days_in_stage(self):
        if not self.started_at:
            return None
        end = self.completed_at or timezone.now()
        return (end - self.started_at).days


class StageTransition(models.Model):
    """Immutable audit of every stage move."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="transitions")
    from_key = models.CharField(max_length=30, blank=True)
    to_key = models.CharField(max_length=30)
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    actor_agent = models.ForeignKey(
        "AgentIdentity", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reason = models.CharField(max_length=300, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.project.code}: {self.from_key or '∅'} → {self.to_key}"


class Gate(models.Model):
    """A human go/no-go on a stage. Agents may request; only humans approve."""

    class Decision(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CHANGES = "changes_requested", "Changes requested"

    stage = models.ForeignKey(ProjectStage, on_delete=models.CASCADE, related_name="gates")
    required_role = models.CharField(
        max_length=20, choices=ProjectRole.choices, default=ProjectRole.OWNER
    )
    decision = models.CharField(
        max_length=20, choices=Decision.choices, default=Decision.PENDING
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    note = models.TextField(blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Gate {self.stage.get_key_display()} — {self.get_decision_display()}"


# ---------------------------------------------------------------------------
# Actors (AI agents as first-class, auditable identities)
# ---------------------------------------------------------------------------
class AgentIdentity(models.Model):
    class Kind(models.TextChoices):
        SOURCING = "sourcing", "Sourcing agent"
        COMPLIANCE = "compliance", "Compliance agent"
        DFM = "dfm", "DFM agent"
        PM = "pm", "Program-manager agent"
        SPEC = "spec", "Specification agent"
        FIRMWARE = "firmware", "Firmware agent"
        PCB = "pcb", "PCB schematic agent"

    key = models.CharField(max_length=40, unique=True)
    display_name = models.CharField(max_length=120)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    permissions = models.JSONField(default=list, blank=True)
    org_scope = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    is_active = models.BooleanField(default=True)

    # Agents may advance non-gated stages but can NEVER approve gates.
    can_approve_gates = False

    def __str__(self):
        return self.display_name


# ---------------------------------------------------------------------------
# Events & notifications (transactional outbox -> fan-out)
# ---------------------------------------------------------------------------
class Verb(models.TextChoices):
    STAGE_ENTERED = "stage.entered", "Stage entered"
    STAGE_COMPLETED = "stage.completed", "Stage completed"
    STAGE_BLOCKED = "stage.blocked", "Stage blocked"
    GATE_REQUESTED = "gate.requested", "Gate requested"
    GATE_APPROVED = "gate.approved", "Gate approved"
    GATE_REJECTED = "gate.rejected", "Gate rejected"
    SLA_AT_RISK = "sla.at_risk", "SLA at risk"
    SLA_BREACHED = "sla.breached", "SLA breached"
    PARTICIPANT_ADDED = "participant.added", "Participant added"
    COMPONENT_CHANGED = "component.changed", "Component changed"
    TASK_ASSIGNED = "task.assigned", "Task assigned"
    COMMENT_ADDED = "comment.added", "Comment added"
    FILE_UPLOADED = "file.uploaded", "File uploaded"
    REVIEW_DECIDED = "review.decided", "Review decided"
    RFQ_SENT = "rfq.sent", "RFQ sent"
    QUOTE_RECEIVED = "quote.received", "Quote received"
    AWARD_MADE = "award.made", "Award made"
    DFM_REQUESTED = "dfm.requested", "DFM review requested"
    DFM_FINDING = "dfm.finding", "DFM finding raised"


class Event(models.Model):
    """Append-only activity log: audit + notification trigger + analytics source."""

    class Visibility(models.TextChoices):
        PROJECT = "project", "All project participants"
        INTERNAL = "internal", "Internal (engineering side only)"
        ORG = "org", "Single organization"

    project = models.ForeignKey(
        Project, null=True, blank=True, on_delete=models.CASCADE, related_name="events"
    )
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    actor_agent = models.ForeignKey(
        AgentIdentity, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    verb = models.CharField(max_length=40, choices=Verb.choices)
    summary = models.CharField(max_length=300, blank=True)

    target_type = models.ForeignKey(
        ContentType, null=True, blank=True, on_delete=models.SET_NULL
    )
    target_id = models.PositiveIntegerField(null=True, blank=True)
    target = GenericForeignKey("target_type", "target_id")

    metadata = models.JSONField(default=dict, blank=True)
    visibility = models.CharField(
        max_length=20, choices=Visibility.choices, default=Visibility.PROJECT
    )
    visible_org = models.ForeignKey(
        Organization, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    fanned_out = models.BooleanField(default=False)  # outbox flag
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["project", "-created_at"]),
            models.Index(fields=["fanned_out"]),
        ]

    def __str__(self):
        return f"{self.get_verb_display()} ({self.created_at:%Y-%m-%d})"

    @property
    def actor_label(self):
        if self.actor_user:
            return self.actor_user.get_username()
        if self.actor_agent:
            return f"🤖 {self.actor_agent.display_name}"
        return "system"


class Subscription(models.Model):
    """Who listens to which events. Null project/verb = wildcard."""

    class Channel(models.TextChoices):
        IN_APP = "in_app", "In-app"
        EMAIL = "email", "Email"
        DIGEST = "digest", "Digest"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="subscriptions"
    )
    project = models.ForeignKey(
        Project, null=True, blank=True, on_delete=models.CASCADE, related_name="subscriptions"
    )
    verb = models.CharField(max_length=40, blank=True)
    channel = models.CharField(max_length=20, choices=Channel.choices, default=Channel.IN_APP)

    def __str__(self):
        return f"{self.user.get_username()} ⟵ {self.verb or '*'} ({self.channel})"


class Notification(models.Model):
    class State(models.TextChoices):
        UNREAD = "unread", "Unread"
        READ = "read", "Read"
        ARCHIVED = "archived", "Archived"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="notifications")
    channel = models.CharField(max_length=20, default="in_app")
    state = models.CharField(max_length=20, choices=State.choices, default=State.UNREAD)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "state"])]

    def __str__(self):
        return f"→ {self.recipient.get_username()}: {self.event}"


class NotificationPreference(models.Model):
    class Frequency(models.TextChoices):
        OFF = "off", "Off"
        REALTIME = "realtime", "Real-time"
        DAILY = "daily", "Daily digest"
        WEEKLY = "weekly", "Weekly digest"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_pref"
    )
    email_enabled = models.BooleanField(default=True)
    digest_frequency = models.CharField(
        max_length=20, choices=Frequency.choices, default=Frequency.DAILY
    )
    quiet_hours = models.JSONField(default=dict, blank=True)

    def __str__(self):
        return f"Prefs for {self.user.get_username()}"


# ===========================================================================
# Phase 5 — Agent Runtime
# ===========================================================================
class Autonomy(models.TextChoices):
    OFF = "off", "Off (L0)"
    SUGGEST = "suggest", "Suggest (L1)"
    ACT_APPROVAL = "act_approval", "Act with approval (L2)"
    AUTO = "auto", "Auto-bounded (L3)"


class AgentTrigger(models.Model):
    """When an agent should run: on an event verb, on a schedule, or manually."""

    class Kind(models.TextChoices):
        EVENT = "event", "Event-driven"
        SCHEDULE = "schedule", "Scheduled"
        MANUAL = "manual", "Manual"

    agent_key = models.CharField(max_length=40, help_text="Registry key, e.g. 'risk'.")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.EVENT)
    verb = models.CharField(max_length=40, blank=True, help_text="For event kind: pipeline Verb value.")
    cron = models.CharField(max_length=40, blank=True, help_text="For schedule kind.")
    project = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.CASCADE, related_name="agent_triggers",
        help_text="Null = all projects.",
    )
    enabled = models.BooleanField(default=True)
    dedupe_window_s = models.PositiveIntegerField(default=60)

    def __str__(self):
        return f"{self.agent_key} ⟵ {self.get_kind_display()} {self.verb or self.cron}"


class AgentPolicy(models.Model):
    """Autonomy + budget for an agent. project=null is the platform default."""

    agent_key = models.CharField(max_length=40)
    project = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.CASCADE, related_name="agent_policies"
    )
    autonomy = models.CharField(max_length=20, choices=Autonomy.choices, default=Autonomy.SUGGEST)
    monthly_budget_usd = models.DecimalField(max_digits=10, decimal_places=2, default=20)
    max_action_value_usd = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    enabled = models.BooleanField(default=True)

    class Meta:
        unique_together = ("agent_key", "project")
        verbose_name_plural = "agent policies"

    def __str__(self):
        scope = self.project or "default"
        return f"{self.agent_key} @ {scope}: {self.get_autonomy_display()}"


class AgentRun(models.Model):
    """Ledger row for one agent execution — audit, cost, and Command Center feed."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        NEEDS_REVIEW = "needs_review", "Needs review"
        CANCELLED = "cancelled", "Cancelled"

    agent_key = models.CharField(max_length=40)
    project = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.CASCADE, related_name="agent_runs"
    )
    trigger = models.ForeignKey(
        AgentTrigger, null=True, blank=True, on_delete=models.SET_NULL, related_name="runs"
    )
    trigger_event = models.ForeignKey(
        Event, null=True, blank=True, on_delete=models.SET_NULL, related_name="agent_runs"
    )
    mode = models.CharField(max_length=20, default="suggest")  # suggest | act
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    autonomy = models.CharField(max_length=20, choices=Autonomy.choices, default=Autonomy.SUGGEST)
    output_summary = models.TextField(blank=True)
    confidence = models.FloatField(default=0.7)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=4, default=0)
    requires_human = models.BooleanField(default=False)
    chain_depth = models.PositiveIntegerField(default=0)
    idempotency_key = models.CharField(max_length=120, null=True, blank=True, unique=True)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]

    def __str__(self):
        return f"{self.agent_key} run ({self.get_status_display()})"


class AgentAction(models.Model):
    """A bounded action an agent proposes/applies — the only path to domain writes."""

    class State(models.TextChoices):
        PROPOSED = "proposed", "Proposed"
        APPLIED = "applied", "Applied"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        REVERTED = "reverted", "Reverted"

    run = models.ForeignKey(AgentRun, on_delete=models.CASCADE, related_name="actions")
    project = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.CASCADE, related_name="agent_actions"
    )
    agent_key = models.CharField(max_length=40)
    tool_key = models.CharField(max_length=60)
    description = models.CharField(max_length=300)
    params = models.JSONField(default=dict, blank=True)
    state = models.CharField(max_length=20, choices=State.choices, default=State.PROPOSED)
    result = models.JSONField(default=dict, blank=True)
    reversible = models.BooleanField(default=False)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.tool_key}: {self.description[:50]} ({self.get_state_display()})"


class AgentMemory(models.Model):
    agent_key = models.CharField(max_length=40)
    project = models.ForeignKey(
        Product, null=True, blank=True, on_delete=models.CASCADE, related_name="agent_memories"
    )
    key = models.CharField(max_length=80)
    value = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("agent_key", "project", "key")
        verbose_name_plural = "agent memories"

    def __str__(self):
        return f"{self.agent_key}:{self.key}"
