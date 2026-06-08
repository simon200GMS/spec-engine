"""User profiles and roles for the platform.

Phase 1 used Django's default `auth.User` with no roles. Rather than swap in a
custom user model (painful on an existing migrated DB), Phase 2 attaches a
`Profile` (one-to-one) carrying the role. A post-save signal guarantees every
user has a profile.
"""

from django.conf import settings
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver


class Profile(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Product Owner"
        ENGINEER = "engineer", "Engineer"
        MANAGER = "manager", "Engineering Manager"
        ADMIN = "admin", "Admin"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.ENGINEER)
    title = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.get_username()} ({self.get_role_display()})"

    # Role predicates -------------------------------------------------------
    @property
    def is_owner(self):
        return self.role == self.Role.OWNER

    @property
    def is_engineer(self):
        return self.role == self.Role.ENGINEER

    @property
    def is_manager(self):
        return self.role == self.Role.MANAGER

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN or self.user.is_superuser

    @property
    def can_engineer(self):
        """Can act on engineering work (engineers, managers, admins)."""
        return (
            self.role in {self.Role.ENGINEER, self.Role.MANAGER, self.Role.ADMIN}
            or self.user.is_superuser
        )

    @property
    def can_manage(self):
        """Can assign work and manage the team (managers, admins)."""
        return (
            self.role in {self.Role.MANAGER, self.Role.ADMIN} or self.user.is_superuser
        )

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.get_username()


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_profile(sender, instance, created, **kwargs):
    if created:
        role = Profile.Role.ADMIN if instance.is_superuser else Profile.Role.ENGINEER
        Profile.objects.get_or_create(user=instance, defaults={"role": role})
