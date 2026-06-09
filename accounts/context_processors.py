from .permissions import get_profile


def current_profile(request):
    """Expose the logged-in user's profile + unread notification count to templates."""
    user = getattr(request, "user", None)
    unread = 0
    if user is not None and user.is_authenticated:
        try:
            unread = user.notifications.filter(state="unread").count()
        except Exception:
            unread = 0
    return {"profile": get_profile(user), "unread_notifications": unread}
