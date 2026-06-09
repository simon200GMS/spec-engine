"""Stage state-machine engine.

Declarative config (not hard-coded conditionals) describing the lifecycle, plus
operations to enter/complete stages, request and decide gates, and compute SLAs.
Every operation emits an Event (which drives notifications + analytics).
"""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import events
from .models import (
    Gate,
    Project,
    ProjectStage,
    StageDefinition,
    StageKey,
    StageTransition,
    Verb,
)

# Ordered lifecycle with SLA budgets, owner roles, gates, and concurrency rules.
# (key, order, target_days, owner_role, has_gate, can_run_parallel_with)
STAGE_CONFIG = [
    (StageKey.IDEA, 1, 2, "owner", False, []),
    (StageKey.REQUIREMENTS, 2, 3, "program_manager", True, ["compliance"]),
    (StageKey.ENGINEERING, 3, 14, "lead_engineer", True,
        ["supplier_selection", "compliance", "manufacturing_review"]),
    (StageKey.PROTOTYPING, 4, 14, "lead_engineer", True, ["manufacturing_review"]),
    (StageKey.MANUFACTURING_REVIEW, 5, 5, "manufacturer", False,
        ["engineering", "prototyping", "supplier_selection"]),
    (StageKey.SUPPLIER_SELECTION, 6, 7, "sourcing", True,
        ["engineering", "cost_optimization"]),
    (StageKey.COST_OPTIMIZATION, 7, 5, "sourcing", True, ["supplier_selection"]),
    (StageKey.COMPLIANCE, 8, 10, "compliance", True, ["engineering", "prototyping"]),
    (StageKey.PRODUCTION, 9, 21, "manufacturer", True, []),
    (StageKey.LAUNCH, 10, 5, "owner", True, []),
]

_BY_KEY = {c[0]: c for c in STAGE_CONFIG}
STAGE_ORDER = [c[0] for c in STAGE_CONFIG]


def stage_target_days(key) -> int:
    c = _BY_KEY.get(key)
    return c[2] if c else 7


def parallel_with(key) -> list[str]:
    c = _BY_KEY.get(key)
    return list(c[5]) if c else []


def ensure_stages(project: Project):
    """Create the ProjectStage rows for a project from StageDefinition order."""
    for key, order, *_ in STAGE_CONFIG:
        ProjectStage.objects.get_or_create(
            project=project, key=key, defaults={"order": order}
        )


@transaction.atomic
def enter_stage(project: Project, key: str, actor_user=None, actor_agent=None) -> ProjectStage:
    """Activate a stage (does not close others — supports concurrency)."""
    stage, _ = ProjectStage.objects.get_or_create(
        project=project, key=key, defaults={"order": _BY_KEY[key][1] if key in _BY_KEY else 0}
    )
    if stage.status in {ProjectStage.Status.COMPLETE, ProjectStage.Status.SKIPPED}:
        return stage
    now = timezone.now()
    stage.status = ProjectStage.Status.ACTIVE
    stage.started_at = stage.started_at or now
    stage.sla_due_at = (stage.started_at or now) + timedelta(days=stage_target_days(key))
    stage.save()

    StageTransition.objects.create(
        project=project, from_key="", to_key=key,
        actor_user=actor_user, actor_agent=actor_agent, reason="entered",
    )
    # Advance the headline phase if this stage is further along.
    _maybe_advance_phase(project, key)
    events.emit(
        Verb.STAGE_ENTERED, project=project, actor_user=actor_user, actor_agent=actor_agent,
        summary=f"Entered {stage.get_key_display()}", target=stage,
    )
    return stage


@transaction.atomic
def complete_stage(project, key, actor_user=None, actor_agent=None) -> ProjectStage:
    stage = ProjectStage.objects.get(project=project, key=key)
    stage.status = ProjectStage.Status.COMPLETE
    stage.completed_at = timezone.now()
    stage.save()
    StageTransition.objects.create(
        project=project, from_key=key, to_key=key,
        actor_user=actor_user, actor_agent=actor_agent, reason="completed",
    )
    events.emit(
        Verb.STAGE_COMPLETED, project=project, actor_user=actor_user, actor_agent=actor_agent,
        summary=f"Completed {stage.get_key_display()}", target=stage,
    )
    return stage


def has_gate(key) -> bool:
    c = _BY_KEY.get(key)
    return bool(c and c[4])


@transaction.atomic
def request_gate(stage: ProjectStage, actor_user=None, actor_agent=None) -> Gate:
    """Mark a stage ready and open a pending gate for human approval."""
    stage.status = ProjectStage.Status.READY_FOR_GATE
    stage.save(update_fields=["status"])
    cfg = _BY_KEY.get(stage.key)
    required = cfg[3] if cfg else "owner"
    gate = Gate.objects.create(stage=stage, required_role=required)
    events.emit(
        Verb.GATE_REQUESTED, project=stage.project, actor_user=actor_user, actor_agent=actor_agent,
        summary=f"Gate requested for {stage.get_key_display()}", target=stage,
    )
    return gate


@transaction.atomic
def decide_gate(gate: Gate, user, decision: str, note: str = "") -> Gate:
    """Human-only gate decision. Approving completes the stage and opens the next."""
    gate.decision = decision
    gate.approver = user
    gate.note = note
    gate.decided_at = timezone.now()
    gate.save()

    stage = gate.stage
    if decision == Gate.Decision.APPROVED:
        complete_stage(stage.project, stage.key, actor_user=user)
        events.emit(
            Verb.GATE_APPROVED, project=stage.project, actor_user=user,
            summary=f"{stage.get_key_display()} approved", target=stage,
        )
        nxt = next_stage_key(stage.key)
        if nxt:
            enter_stage(stage.project, nxt, actor_user=user)
    else:
        stage.status = ProjectStage.Status.ACTIVE
        stage.save(update_fields=["status"])
        events.emit(
            Verb.GATE_REJECTED, project=stage.project, actor_user=user,
            summary=f"{stage.get_key_display()}: {gate.get_decision_display()}", target=stage,
        )
    return gate


def next_stage_key(key):
    try:
        i = STAGE_ORDER.index(key)
    except ValueError:
        return None
    return STAGE_ORDER[i + 1] if i + 1 < len(STAGE_ORDER) else None


def _maybe_advance_phase(project, key):
    if key not in STAGE_ORDER:
        return
    cur = project.current_phase
    cur_i = STAGE_ORDER.index(cur) if cur in STAGE_ORDER else -1
    new_i = STAGE_ORDER.index(key)
    if new_i > cur_i:
        project.current_phase = key
        project.save(update_fields=["current_phase"])


def sweep_slas():
    """Emit SLA events for overdue active stages (run on a schedule)."""
    now = timezone.now()
    overdue = ProjectStage.objects.filter(
        sla_due_at__lt=now,
        status__in=[ProjectStage.Status.ACTIVE, ProjectStage.Status.BLOCKED,
                    ProjectStage.Status.READY_FOR_GATE],
    ).select_related("project")
    count = 0
    for stage in overdue:
        events.emit(
            Verb.SLA_BREACHED, project=stage.project,
            summary=f"SLA breached: {stage.get_key_display()}", target=stage,
        )
        if stage.project.health != Project.Health.BLOCKED:
            stage.project.health = Project.Health.AT_RISK
            stage.project.save(update_fields=["health"])
        count += 1
    return count
