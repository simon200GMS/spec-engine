"""Create a Django superuser on first deploy, idempotently.

Reads credentials from env vars (ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_EMAIL).
For safety, does nothing unless ADMIN_PASSWORD is set — so we never ship a known
default password to a live deployment.
"""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create a default admin superuser if none exists (requires ADMIN_PASSWORD)."

    def handle(self, *args, **options):
        User = get_user_model()

        if User.objects.filter(is_superuser=True).exists():
            self.stdout.write("Superuser already exists, skipping.")
            return

        password = os.environ.get("ADMIN_PASSWORD", "")
        if not password:
            self.stdout.write(
                "ADMIN_PASSWORD not set — skipping admin creation. "
                "Set ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_EMAIL to auto-create one."
            )
            return

        username = os.environ.get("ADMIN_USERNAME", "admin")
        email = os.environ.get("ADMIN_EMAIL", "")
        User.objects.create_superuser(username=username, email=email, password=password)
        self.stdout.write(self.style.SUCCESS(f"Superuser created — username: {username}"))
