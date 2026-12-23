"""Role-based access helpers for views (HTMX) and the DRF API."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission, SAFE_METHODS

from .models import Profile


def get_profile(user) -> Profile | None:
    """Return the user's profile, creating one lazily if missing."""
    if not user or not user.is_authenticated:
        return None
    profile = getattr(user, "profile", None)
    if profile is None:
        role = Profile.Role.ADMIN if user.is_superuser else Profile.Role.ENGINEER
        profile, _ = Profile.objects.get_or_create(user=user, defaults={"role": role})
    return profile


def can_delete_product(user, product) -> bool:
    """Only the product's owner, managers/PMs, and admins may delete a project."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or product.owner_id == user.id:
        return True
    profile = get_profile(user)
    return bool(profile and profile.can_manage)


def role_required(*predicates):
    """View decorator: require login and that one of the named profile predicates
    (e.g. "can_engineer", "can_manage", "is_admin") is True.
    """

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            profile = get_profile(request.user)
            if profile and any(getattr(profile, p, False) for p in predicates):
                return view(request, *args, **kwargs)
            raise PermissionDenied("You do not have access to this area.")

        return wrapper

    return decorator


# --- DRF permissions -------------------------------------------------------
class IsEngineer(BasePermission):
    """Read for any authenticated user; write requires engineering rights."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return bool(request.user and request.user.is_authenticated)
        profile = get_profile(request.user)
        return bool(profile and profile.can_engineer)


class IsManager(BasePermission):
    def has_permission(self, request, view):
        profile = get_profile(request.user)
        return bool(profile and profile.can_manage)
