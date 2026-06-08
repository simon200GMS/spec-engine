from .permissions import get_profile


def current_profile(request):
    """Expose the logged-in user's profile to all templates as `profile`."""
    return {"profile": get_profile(getattr(request, "user", None))}
