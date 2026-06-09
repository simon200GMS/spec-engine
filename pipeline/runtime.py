"""Agent runtime: execute an agent under its autonomy policy, with guardrails,
and write the ledger. The single place agents are run."""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from . import events, registry
from .models import AgentAction, AgentPolicy, AgentRun, Autonomy, Verb

# autonomy -> default execution mode
_MODE_BY_AUTONOMY = {
    Autonomy.SUGGEST: "suggest",
    Autonomy.ACT_APPROVAL: "propose",
    Autonomy.AUTO: "act",
}


def resolve_policy(agent_key, product):
    return (AgentPolicy.objects.filter(agent_key=agent_key, project=product).first()
            or AgentPolicy.objects.filter(agent_key=agent_key, project=None).first())


def _agent_identity(agent_key):
    from .models import AgentIdentity
    return AgentIdentity.objects.filter(key=f"{agent_key}_agent").first() \
        or AgentIdentity.objects.filter(kind=agent_key).first()


def _month_spend(agent_key, product) -> Decimal:
    agg = AgentRun.objects.filter(
        agent_key=agent_key, project=product,
        created_at__year=timezone.now().year, created_at__month=timezone.now().month,
    ).aggregate(s=Sum("cost_usd"))
    return agg["s"] or Decimal("0")


def run(agent_key, product, *, user=None, trigger=None, trigger_event=None,
        mode=None, chain_depth=0):
    """Execute one agent run. Returns the AgentRun (or None if skipped)."""
    spec = registry.get(agent_key)
    if spec is None:
        return None

    policy = resolve_policy(agent_key, product)
    autonomy = policy.autonomy if policy else Autonomy.SUGGEST
    enabled = policy.enabled if policy else True
    budget = policy.monthly_budget_usd if policy else Decimal("20")

    if not enabled or autonomy == Autonomy.OFF:
        if mode != "act":  # an explicit human "Act now" overrides OFF
            return None

    effective_mode = mode or _MODE_BY_AUTONOMY.get(autonomy, "suggest")

    # Idempotency: don't run the same agent twice for the same event.
    idem = f"{agent_key}:evt{trigger_event.id}" if trigger_event else None
    if idem and AgentRun.objects.filter(idempotency_key=idem).exists():
        return None

    run = AgentRun.objects.create(
        agent_key=agent_key, project=product, trigger=trigger, trigger_event=trigger_event,
        mode=effective_mode, autonomy=autonomy, status=AgentRun.Status.RUNNING,
        chain_depth=chain_depth, triggered_by=user, idempotency_key=idem,
    )

    # Budget guardrail (fail-safe: needs human, do not act).
    if _month_spend(agent_key, product) >= budget:
        run.status = AgentRun.Status.NEEDS_REVIEW
        run.requires_human = True
        run.output_summary = "Monthly AI budget reached — paused for human review."
        run.finished_at = timezone.now()
        run.save()
        return run

    agent_identity = _agent_identity(agent_key)
    try:
        if effective_mode == "act":
            text = spec.act(product, user)
            run.output_summary = text
            run.status = AgentRun.Status.SUCCEEDED
        elif effective_mode == "propose":
            text = spec.suggest(product)
            AgentAction.objects.create(
                run=run, project=product, agent_key=agent_key,
                tool_key=f"{agent_key}.act", description=text[:300],
                reversible=False,
            )
            run.output_summary = text
            run.requires_human = True
            run.status = AgentRun.Status.NEEDS_REVIEW
        else:  # suggest
            text = spec.suggest(product)
            run.output_summary = text
            run.status = AgentRun.Status.SUCCEEDED
            # Surface suggestions in the activity feed (agent-authored => won't re-trigger).
            if agent_identity:
                events.emit(Verb.COMMENT_ADDED, project=getattr(product, "project", None),
                            actor_agent=agent_identity,
                            summary=f"{spec.name} suggestion: {text[:120]}")
    except Exception as exc:  # pragma: no cover
        run.status = AgentRun.Status.FAILED
        run.error = str(exc)

    run.finished_at = timezone.now()
    run.save()
    return run


def apply_action(action: AgentAction, user):
    """Human approves a proposed L2 action -> execute the agent's act()."""
    spec = registry.get(action.agent_key)
    if spec and action.project:
        spec.act(action.project, user)
    action.state = AgentAction.State.APPLIED
    action.approved_by = user
    action.applied_at = timezone.now()
    action.save()
    if action.run:
        action.run.status = AgentRun.Status.SUCCEEDED
        action.run.requires_human = False
        action.run.save(update_fields=["status", "requires_human"])
    return action
