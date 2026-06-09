"""Require login across the whole app (with a few exempt prefixes).

Django 5.0 has no built-in LoginRequiredMiddleware (added in 5.1), so this small
middleware gates every page. Auth, admin, static/media, and the API are exempt —
the API and admin handle their own authentication.
"""

from django.conf import settings
from django.shortcuts import redirect
from django.urls import reverse

EXEMPT_PREFIXES = ("/accounts/", "/admin/", "/static/", "/media/", "/api/")


class RequireLoginMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if not request.user.is_authenticated and not path.startswith(EXEMPT_PREFIXES):
            login_url = reverse("accounts:login")
            return redirect(f"{login_url}?next={path}")
        return self.get_response(request)
