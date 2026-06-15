"""Idempotent bootstrap for the Phase 2.5 lifecycle foundation.

Seeds StageDefinitions + AI agent identities, then backfills the collaboration
graph from existing data:
  - one owner Organization per distinct product owner (+ a platform org)
  - a Project per Product that has a Specification
  - ProjectParticipants from product owner + legacy engineering assignments
  - ProjectStage rows and the starting phase

Safe to run repeatedly; wired into start.sh so production self-heals on deploy.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from accounts.models import Organization, OrganizationMembership, Profile
from engineering.models import ProjectAssignment
from pipeline import services
from pipeline.engine import STAGE_CONFIG
from pipeline.models import AgentIdentity, ProjectRole, StageDefinition
from specs.models import Product

User = get_user_model()

AGENTS = [
    ("spec_agent", "Specification Agent", AgentIdentity.Kind.SPEC),
    ("sourcing_agent", "Sourcing Agent", AgentIdentity.Kind.SOURCING),
    ("compliance_agent", "Compliance Agent", AgentIdentity.Kind.COMPLIANCE),
    ("dfm_agent", "DFM Agent", AgentIdentity.Kind.DFM),
    ("pm_agent", "Program-Manager Agent", AgentIdentity.Kind.PM),
    ("firmware_agent", "Firmware Agent", AgentIdentity.Kind.FIRMWARE),
    ("pcb_agent", "PCB Agent", AgentIdentity.Kind.PCB),
]

# Map an owner Profile.role onto a participant role for backfill.
_DISCIPLINE_TO_PROJECT_ROLE = {
    Profile.Role.MANAGER: ProjectRole.PROGRAM_MANAGER,
    Profile.Role.PM: ProjectRole.PROGRAM_MANAGER,
    Profile.Role.ENGINEER: ProjectRole.ENGINEER,
    Profile.Role.SOURCING: ProjectRole.SOURCING,
    Profile.Role.COMPLIANCE: ProjectRole.COMPLIANCE,
    Profile.Role.MANUFACTURER: ProjectRole.MANUFACTURER,
    Profile.Role.SUPPLIER: ProjectRole.SUPPLIER,
}


class Command(BaseCommand):
    help = "Seed lifecycle stage definitions/agents and backfill projects + participants."

    def handle(self, *args, **opts):
        # 1) Stage definitions
        for key, order, days, owner_role, has_gate, parallel in STAGE_CONFIG:
            StageDefinition.objects.update_or_create(
                key=key,
                defaults={
                    "order": order,
                    "target_duration_days": days,
                    "default_owner_role": owner_role,
                    "has_gate": has_gate,
                    "can_run_parallel_with": parallel,
                },
            )
        # 2) AI agents
        for key, name, kind in AGENTS:
            AgentIdentity.objects.get_or_create(
                key=key, defaults={"display_name": name, "kind": kind}
            )

        # 2b) Agent runtime: default policies (L1 SUGGEST) + day-1 triggers
        from pipeline.models import AgentPolicy, AgentTrigger, Autonomy
        for agent_key in ["compliance", "sourcing", "dfm", "pm", "firmware", "pcb"]:
            AgentPolicy.objects.get_or_create(
                agent_key=agent_key, project=None,
                defaults={"autonomy": Autonomy.SUGGEST, "monthly_budget_usd": 20},
            )
        AgentTrigger.objects.get_or_create(
            agent_key="pm", kind=AgentTrigger.Kind.EVENT, verb="component.changed",
            project=None, defaults={"enabled": True})
        AgentTrigger.objects.get_or_create(
            agent_key="sourcing", kind=AgentTrigger.Kind.EVENT, verb="stage.entered",
            project=None, defaults={"enabled": False})  # opt-in (broad)
        AgentTrigger.objects.get_or_create(
            agent_key="pm", kind=AgentTrigger.Kind.SCHEDULE, cron="6h",
            project=None, defaults={"enabled": True})
        # Firmware agent: suggest when MCU component is selected/changed
        AgentTrigger.objects.get_or_create(
            agent_key="firmware", kind=AgentTrigger.Kind.EVENT, verb="component.changed",
            project=None, defaults={"enabled": True})
        # PCB agent: suggest when a file (firmware) is uploaded
        AgentTrigger.objects.get_or_create(
            agent_key="pcb", kind=AgentTrigger.Kind.EVENT, verb="file.uploaded",
            project=None, defaults={"enabled": True})

        # 3) Platform org + a couple of vetted vendor orgs (so RFQ invites have options)
        platform, _ = Organization.objects.get_or_create(
            name="SpecForge Platform",
            defaults={"kind": Organization.Kind.PLATFORM},
        )
        Organization.objects.get_or_create(
            name="Shenzhen Precision Mfg",
            defaults={"kind": Organization.Kind.MANUFACTURER, "country": "China"},
        )
        Organization.objects.get_or_create(
            name="Global Components Supply",
            defaults={"kind": Organization.Kind.SUPPLIER, "country": "USA"},
        )

        # 4) Projects + participants for every spec'd product
        projects = participants = 0
        for product in Product.objects.filter(specification__isnull=False):
            project = services.ensure_project(product)
            projects += 1

            # Owner org + owner participant
            if product.owner_id:
                org = self._owner_org(product.owner)
                project.owner_org = org
                project.save(update_fields=["owner_org"])
                p = services.add_participant(
                    project, user=product.owner, organization=org,
                    role=ProjectRole.OWNER, can_approve_gates=True,
                )
                participants += 1 if p else 0

            # Engineers from legacy assignments
            for a in ProjectAssignment.objects.filter(project=product).select_related("engineer"):
                role = (ProjectRole.LEAD_ENGINEER
                        if a.role == ProjectAssignment.Role.LEAD else ProjectRole.ENGINEER)
                services.add_participant(
                    project, user=a.engineer, role=role,
                    can_approve_gates=(role == ProjectRole.LEAD_ENGINEER),
                )
                participants += 1

        self.stdout.write(self.style.SUCCESS(
            f"Pipeline ready: {StageDefinition.objects.count()} stages, "
            f"{AgentIdentity.objects.count()} agents, {projects} projects, "
            f"{participants} participant links."
        ))

    def _owner_org(self, user):
        """Get/create an owner Organization for a product-owner user."""
        membership = user.org_memberships.filter(
            organization__kind=Organization.Kind.OWNER
        ).first()
        if membership:
            return membership.organization
        name = (user.get_full_name() or user.get_username()) + " (Owner)"
        org, _ = Organization.objects.get_or_create(
            name=name, defaults={"kind": Organization.Kind.OWNER}
        )
        OrganizationMembership.objects.get_or_create(
            organization=org, user=user,
            defaults={"org_role": OrganizationMembership.OrgRole.ORG_ADMIN, "is_default": True},
        )
        return org
