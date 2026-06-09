from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect, render

from .permissions import get_profile


def root(request):
    """Single entry point after login — route to the right home by role."""
    profile = get_profile(request.user)
    if profile and (profile.is_supplier or profile.is_manufacturer) and not profile.is_admin:
        return redirect("sourcing:vendor_inbox")
    return redirect("engineering:dashboard")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("root")

    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        get_profile(request.user)  # ensure a profile exists
        return redirect(request.GET.get("next") or "root")
    return render(request, "accounts/login.html", {"form": form})


@login_required
def profile_view(request):
    return render(request, "accounts/profile.html", {"viewer": request.user})
