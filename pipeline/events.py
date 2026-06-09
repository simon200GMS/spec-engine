"""Event emission + notification fan-out (transactional outbox).

`emit()` writes an Event in the caller's transaction. Fan-out to Notifications
runs eagerly here when no async broker is configured (decision E's fallback); the
same `fan_out` function is what a Celery/RQ worker would call. To move async,
flip PIPELINE_ASYNC on and enqueue `fan_out(event.id)` instead of calling inline.
"""

from __future__ import annotations

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone


def emit(verb, *, project=None, actor_user=None, actor_agent=None, summary="",
         target=None, visibility=None, visible_org=None, metadata=None):
    from .models import Event

    target_type = target_id = None
    if target is not None:
        target_type = ContentType.objects.get_for_model(type(target))
        target_id = target.pk

    event = Event.objects.create(
        project=project,
        actor_user=actor_user,
        actor_agent=actor_agent,
        verb=verb,
        summary=summary,
        target_type=target_type,
        target_id=target_id,
        visibility=visibility or Event.Visibility.PROJECT,
        visible_org=visible_org,
        metadata=metadata or {},
    )
    # Eager fan-out (synchronous fallback). Swap for an async enqueue later.
    try:
        fan_out(event)
    except Exception:
        # Never let notification delivery break the originating action.
        pass
    return event


def _recipients(event):
    """Users who should be notified, honoring visibility, minus the actor."""
    from .models import Event, ProjectRole

    if not event.project_id:
        return []
    participants = event.project.participants.select_related("user")
    users = {}
    for p in participants:
        if p.user_id is None:
            continue
        if event.visibility == Event.Visibility.INTERNAL and p.project_role == ProjectRole.OWNER:
            continue
        if event.visibility == Event.Visibility.ORG and event.visible_org_id \
                and p.organization_id != event.visible_org_id:
            continue
        users[p.user_id] = p.user
    if event.actor_user_id:
        users.pop(event.actor_user_id, None)
    return list(users.values())


def fan_out(event):
    """Materialize Notification rows for an event's recipients."""
    from .models import Notification

    recipients = _recipients(event)
    Notification.objects.bulk_create([
        Notification(recipient=u, event=event, channel="in_app") for u in recipients
    ])
    event.fanned_out = True
    event.save(update_fields=["fanned_out"])

    # Phase 5: also dispatch the event to any matching agent triggers (eager;
    # a worker would call this same path). Never let it break the caller.
    try:
        from . import dispatch
        dispatch.handle_event(event)
    except Exception:
        pass
    return len(recipients)
