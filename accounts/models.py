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


class Organization(models.Model):
    """A company on the platform. Projects are collaborated on by several orgs."""

    class Kind(models.TextChoices):
        OWNER = "owner_company", "Owner / Inventor company"
        ENGINEERING = "engineering_firm", "Engineering firm"
        MANUFACTURER = "manufacturer", "Manufacturer"
        SUPPLIER = "supplier", "Supplier"
        COMPLIANCE = "compliance_lab", "Compliance lab"
        LOGISTICS = "logistics", "Logistics"
        PLATFORM = "platform", "Platform"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        PENDING = "pending_verification", "Pending verification"
        SUSPENDED = "suspended", "Suspended"

    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=30, choices=Kind.choices, default=Kind.OWNER)
    status = models.CharField(max_length=30, choices=Status.choices, default=Status.ACTIVE)
    country = models.CharField(max_length=80, blank=True)
    website = models.URLField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def is_platform(self):
        return self.kind == self.Kind.PLATFORM


class OrganizationMembership(models.Model):
    class OrgRole(models.TextChoices):
        ORG_ADMIN = "org_admin", "Org admin"
        MEMBER = "member", "Member"
        BILLING = "billing", "Billing"

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="org_memberships"
    )
    org_role = models.CharField(
        max_length=20, choices=OrgRole.choices, default=OrgRole.MEMBER
    )
    is_default = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("organization", "user")

    def __str__(self):
        return f"{self.user.get_username()} @ {self.organization}"


class Profile(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Product Owner"
        ENGINEER = "engineer", "Engineer"
        MANAGER = "manager", "Engineering Manager"
        ADMIN = "admin", "Admin"
        # Phase 2.5 additions (disciplines / external parties)
        PM = "pm", "Program Manager"
        SOURCING = "sourcing", "Sourcing / Procurement"
        COMPLIANCE = "compliance", "Compliance Specialist"
        MANUFACTURER = "manufacturer", "Manufacturer"
        SUPPLIER = "supplier", "Supplier"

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
    def is_pm(self):
        return self.role == self.Role.PM

    @property
    def is_manufacturer(self):
        return self.role == self.Role.MANUFACTURER

    @property
    def is_supplier(self):
        return self.role == self.Role.SUPPLIER

    @property
    def can_engineer(self):
        """Can act on engineering work (engineers, managers, PMs, admins)."""
        return (
            self.role in {self.Role.ENGINEER, self.Role.MANAGER, self.Role.PM, self.Role.ADMIN}
            or self.user.is_superuser
        )

    @property
    def can_manage(self):
        """Can assign work and manage the team (managers, PMs, admins)."""
        return (
            self.role in {self.Role.MANAGER, self.Role.PM, self.Role.ADMIN}
            or self.user.is_superuser
        )

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.get_username()

    @property
    def default_organization(self):
        m = self.user.org_memberships.filter(is_default=True).first() \
            or self.user.org_memberships.first()
        return m.organization if m else None


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_profile(sender, instance, created, **kwargs):
    if created:
        role = Profile.Role.ADMIN if instance.is_superuser else Profile.Role.ENGINEER
        Profile.objects.get_or_create(user=instance, defaults={"role": role})
