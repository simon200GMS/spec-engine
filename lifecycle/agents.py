"""Phase 4 — proactive AI agents.

Unlike the reactive assistant (which answers questions), these agents *do work*
between human touchpoints and act as first-class, auditable actors: every action
is attributed to an `AgentIdentity` and recorded as an Event. Each agent combines
deterministic logic (so it works offline) with an LLM narrative summary.
"""

from __future__ import annotations

from decimal import Decimal

from pipeline import engine, events
from pipeline.models import AgentIdentity, StageKey, Verb
from pipeline.services import ensure_project
from specs.llm import get_provider

from .models import ComplianceItem


def _agent(key):
    return AgentIdentity.objects.filter(key=key).first()


def _markets(project):
    markets = getattr(project, "target_markets", None)
    if isinstance(markets, list) and markets:
        return markets
    return ["US", "EU"]


def _is_childrens(project):
    text = (project.idea or "").lower()
    return any(k in text for k in ("child", "children", "kid", "toddler", "age 6", "6-10"))


def _wireless(project):
    spec = getattr(project, "specification", None)
    if not spec:
        return True
    hw = spec.sections.filter(key="hardware_requirements").first()
    return bool(hw and any(k in hw.body.lower() for k in ("ble", "bluetooth", "wifi", "wi-fi", "wireless")))


# ---------------------------------------------------------------------------
# Compliance agent — scope required certifications from markets + product class
# ---------------------------------------------------------------------------
def scope_regimes(project):
    """Read-only: the certification regimes implied by markets + product class."""
    markets = _markets(project)
    regimes = []
    if "US" in markets:
        regimes += [("FCC Part 15", "US")]
        if _is_childrens(project):
            regimes += [("CPSIA", "US"), ("ASTM F963 (toy safety)", "US")]
    if "EU" in markets:
        regimes += [("CE / EMC", "EU"), ("RoHS", "EU"), ("REACH", "EU")]
        if _is_childrens(project):
            regimes += [("EN 71 (toy safety)", "EU")]
    if _wireless(project):
        regimes += [("CE / RED (radio)", "EU")]
    regimes += [("UN 38.3 (battery transport)", "Global")]
    return markets, regimes


def compliance_agent(project, user):
    markets, regimes = scope_regimes(project)
    created = 0
    for regime, market in regimes:
        _, was = ComplianceItem.objects.get_or_create(
            project=project, regime=regime, defaults={"market": market}
        )
        created += was

    proj = ensure_project(project)
    engine.enter_stage(proj, StageKey.COMPLIANCE, actor_user=user)
    summary = (
        f"Scoped {len(regimes)} certifications for {', '.join(markets)} "
        f"({created} newly added). Start lab engagement early — certification is a "
        f"common critical-path item."
    )
    events.emit(Verb.STAGE_ENTERED, project=proj, actor_agent=_agent("compliance_agent"),
                summary=f"Compliance agent scoped {len(regimes)} certifications", target=proj)
    return summary


# ---------------------------------------------------------------------------
# Sourcing agent — draft an RFQ from the BOM and recommend vendors
# ---------------------------------------------------------------------------
def sourcing_agent(project, user):
    from sourcing.models import RFQ
    from sourcing.services import create_rfq_from_bom, invitable_orgs

    if not project.bom_lines.exists():
        return "No BOM yet — import the bill of materials first, then I can draft an RFQ."

    existing = project.rfqs.exclude(status=RFQ.Status.CANCELLED).first()
    if existing:
        return f"An RFQ already exists ('{existing.title}', {existing.get_status_display()}). Review it on the Sourcing tab."

    rfq = create_rfq_from_bom(project, user, title=f"RFQ — {project.title or project} (agent draft)")
    vendors = list(invitable_orgs().values_list("name", flat=True))
    proj = ensure_project(project)
    events.emit(Verb.RFQ_SENT, project=proj, actor_agent=_agent("sourcing_agent"),
                summary=f"Sourcing agent drafted an RFQ with {rfq.line_count} lines", target=rfq)
    return (
        f"Drafted an RFQ with {rfq.line_count} line items from the BOM. "
        f"Recommended vendors to invite: {', '.join(vendors) or 'none seeded yet'}. "
        f"Open the Sourcing tab to review and send."
    )


# ---------------------------------------------------------------------------
# DFM agent — pre-screen the design and raise draft findings
# ---------------------------------------------------------------------------
def dfm_agent(project, user):
    from sourcing.models import DFMFinding, DFMReview

    review = DFMReview.objects.create(project=project, requested_by=user,
                                      status=DFMReview.Status.IN_PROGRESS,
                                      summary="Automated DFM pre-screen")
    checks = [
        (DFMFinding.Severity.MINOR, "Enclosure", "Confirm draft angles (≥1°) and uniform wall thickness for injection molding."),
        (DFMFinding.Severity.MINOR, "PCBA", "Add test points and fiducials for automated test and assembly."),
        (DFMFinding.Severity.MAJOR, "Sourcing", "Flag any single-source or long-lead components and qualify a second source."),
        (DFMFinding.Severity.INFO, "Packaging", "Confirm packaging passes drop/transit testing for the chosen carton."),
    ]
    for sev, cat, desc in checks:
        DFMFinding.objects.create(review=review, severity=sev, category=cat, description=desc, raised_by=user)

    proj = ensure_project(project)
    engine.enter_stage(proj, StageKey.MANUFACTURING_REVIEW, actor_user=user)
    events.emit(Verb.DFM_REQUESTED, project=proj, actor_agent=_agent("dfm_agent"),
                summary=f"DFM agent raised {len(checks)} pre-screen findings", target=review)
    return f"Ran a DFM pre-screen and raised {len(checks)} findings for the manufacturer to confirm. See the DFM tab."


# ---------------------------------------------------------------------------
# PM / risk agent — scan the project and post a risk summary
# ---------------------------------------------------------------------------
def scan_risks(project):
    """Read-only: list current risk strings for the project."""
    proj = ensure_project(project)
    risks = []
    overdue = [s.get_key_display() for s in proj.stages.all() if s.is_overdue]
    if overdue:
        risks.append(f"Overdue stages: {', '.join(overdue)}.")
    single_source = project.bom_lines.filter(supplier__isnull=True).count()
    if single_source:
        risks.append(f"{single_source} BOM line(s) have no qualified supplier - single-source risk.")
    open_tasks = project.tasks.exclude(status="done").count()
    if open_tasks:
        risks.append(f"{open_tasks} engineering task(s) still open.")
    failed = project.compliance_items.filter(status="failed").count() if hasattr(project, "compliance_items") else 0
    if failed:
        risks.append(f"{failed} compliance item(s) failed.")
    if not risks:
        risks.append("No major schedule, sourcing, or compliance risks detected right now.")
    return risks


def pm_agent(project, user):
    proj = ensure_project(project)
    risks = scan_risks(project)
    overdue = any("Overdue" in r for r in risks)
    body = "AI program-manager scan:\n" + "\n".join(f"- {r}" for r in risks)
    project.discussions.create(source="ai", body=body, internal_only=False)
    events.emit(Verb.SLA_AT_RISK if overdue else Verb.COMMENT_ADDED, project=proj,
                actor_agent=_agent("pm_agent"), summary="PM agent posted a risk scan", target=proj)
    return body


# ---------------------------------------------------------------------------
# Firmware agent — generate chip-specific firmware from spec + BOM
# ---------------------------------------------------------------------------
def firmware_agent(project, user):
    from engineering.firmware import generate as generate_firmware

    try:
        pf, mcu_name = generate_firmware(project, user)
    except RuntimeError as exc:
        return str(exc)

    from engineering.models import DesignDecision
    DesignDecision.objects.create(
        project=project,
        title=f"AI firmware generated for {mcu_name}",
        original_value="",
        new_value=pf.title,
        reason=(
            f"SpecForge Firmware Agent generated a complete firmware bundle "
            f"for the selected MCU ({mcu_name}). Review and adapt before flashing."
        ),
        engineer=user,
    )
    project.discussions.create(
        source="ai",
        body=(
            f"**Firmware generated for {mcu_name}.**\n\n"
            f"The AI Firmware Agent has written a complete firmware bundle based on "
            f"the product spec and BOM. It covers peripheral init (display, audio, "
            f"power management) and the must-have feature loop.\n\n"
            f"Download it from the **Files tab** → *{pf.title}*. "
            f"Open it in your IDE, verify pin assignments against your schematic, "
            f"then build and flash."
        ),
        internal_only=False,
    )
    events.emit(
        Verb.FILE_UPLOADED,
        project=ensure_project(project),
        actor_agent=_agent("firmware_agent"),
        summary=f"Firmware Agent generated firmware for {mcu_name}",
        target=pf,
    )
    return (
        f"Generated a complete firmware bundle for **{mcu_name}**. "
        f"The code covers peripheral init, FreeRTOS tasks / main loop, "
        f"display, audio, and power management. Available on the Files tab."
    )


# ---------------------------------------------------------------------------
# PCB agent — generate schematic package from spec + BOM + firmware pins
# ---------------------------------------------------------------------------
def pcb_agent(project, user):
    from engineering.pcb import generate as generate_pcb

    try:
        pf, data = generate_pcb(project, user)
    except RuntimeError as exc:
        return str(exc)

    mcu = project.components.filter(
        category__in=["mcu"]
    ).first()
    mcu_name = mcu.display_name if mcu else "selected MCU"
    pin_count = len(data.get("pin_assignments", []))
    check_count = len(data.get("checklist", []))

    from engineering.models import DesignDecision
    DesignDecision.objects.create(
        project=project,
        title=f"AI PCB schematic package generated for {mcu_name}",
        original_value="",
        new_value=pf.title,
        reason=(
            f"SpecForge PCB Agent generated a schematic package with "
            f"{pin_count} pin assignments and {check_count} design checklist items, "
            f"including a KiCad .net netlist."
        ),
        engineer=user,
    )
    project.discussions.create(
        source="ai",
        body=(
            f"**PCB schematic package generated for {mcu_name}.**\n\n"
            f"The AI PCB Agent has produced:\n"
            f"- {pin_count} GPIO pin assignments with net names\n"
            f"- Recommended passive components (decoupling caps, pull-ups)\n"
            f"- {check_count} design checklist items (power, RF, signal integrity, safety)\n"
            f"- A KiCad .net S-expression netlist ready to import\n\n"
            f"Download the JSON package from the **PCB tab** or **Files tab** → *{pf.title}*. "
            f"Import the `kicad_netlist` string into KiCad 7/8 via File → Import Netlist."
        ),
        internal_only=False,
    )
    events.emit(
        Verb.FILE_UPLOADED,
        project=ensure_project(project),
        actor_agent=_agent("pcb_agent"),
        summary=f"PCB Agent generated schematic package for {mcu_name}",
        target=pf,
    )
    return (
        f"Generated a PCB schematic package for **{mcu_name}**: "
        f"{pin_count} pin assignments, {check_count} checklist items, "
        f"and a KiCad .net netlist. Available on the PCB tab."
    )


AGENTS = {
    "compliance": ("Compliance Agent", compliance_agent),
    "sourcing": ("Sourcing Agent", sourcing_agent),
    "dfm": ("DFM Agent", dfm_agent),
    "pm": ("Program-Manager Agent", pm_agent),
    "firmware": ("Firmware Agent", firmware_agent),
    "pcb": ("PCB Agent", pcb_agent),
}


def run_agent(project, kind, user) -> str:
    """Dispatch to an agent; returns a human-readable result summary."""
    entry = AGENTS.get(kind)
    if not entry:
        return "Unknown agent."
    _, fn = entry
    result = fn(project, user)
    # Optional LLM polish of the result narrative (mock returns generic guidance).
    try:
        provider = get_provider()
        if provider.name != "mock":
            result = provider.answer(
                system="You are a concise engineering program manager. Tighten this update to 2-3 sentences.",
                user=result, max_tokens=300,
            )
    except Exception:
        pass
    return result
