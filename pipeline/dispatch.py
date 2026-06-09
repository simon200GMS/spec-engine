"""Event -> agent dispatch.

Called from the event outbox (events.fan_out). Matches enabled event-triggers to
the event's verb + project scope and runs the agents. Agent-authored events are
skipped so agents can't trigger themselves into a loop.
"""

from __future__ import annotations

MAX_CHAIN_DEPTH = 3


def handle_event(event):
    # Loop guard: never let an agent's own event trigger more agents.
    if event.actor_agent_id:
        return
    from .models import AgentTrigger
    from . import runtime

    product = event.project.product if event.project_id else None
    triggers = AgentTrigger.objects.filter(
        kind=AgentTrigger.Kind.EVENT, enabled=True, verb=event.verb,
    )
    for trig in triggers:
        if trig.project_id and product and trig.project_id != product.id:
            continue
        if trig.project_id and not product:
            continue
        try:
            runtime.run(trig.agent_key, product, trigger=trig, trigger_event=event,
                        chain_depth=1)
        except Exception:
            # Dispatch must never break the originating request.
            pass


def run_scheduled(cron_label="*"):
    """Run schedule-kind triggers (invoked by a cron management command)."""
    from .models import AgentTrigger
    from . import runtime

    count = 0
    qs = AgentTrigger.objects.filter(kind=AgentTrigger.Kind.SCHEDULE, enabled=True)
    if cron_label != "*":
        qs = qs.filter(cron=cron_label)
    for trig in qs:
        products = [trig.project] if trig.project_id else _all_active_products()
        for product in products:
            try:
                runtime.run(trig.agent_key, product, trigger=trig)
                count += 1
            except Exception:
                pass
    return count


def _all_active_products():
    from specs.models import Product
    return Product.objects.filter(specification__isnull=False)
