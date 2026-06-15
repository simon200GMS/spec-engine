"""Register the built-in agents into the runtime registry (suggest + act)."""

from __future__ import annotations

from pipeline.registry import AgentSpec, register

from . import agents


# --- read-only suggest functions ------------------------------------------
def _compliance_suggest(project):
    markets, regimes = agents.scope_regimes(project)
    names = ", ".join(r for r, _ in regimes)
    return (f"Would scope {len(regimes)} certifications for {', '.join(markets)}: "
            f"{names}. Recommend engaging a lab early — certification is often critical-path.")


def _sourcing_suggest(project):
    from sourcing.models import RFQ
    if not project.bom_lines.exists():
        return "No BOM yet — import the bill of materials first, then I can draft an RFQ."
    rfq = project.rfqs.exclude(status=RFQ.Status.CANCELLED).first()
    if rfq:
        return f"An RFQ already exists ('{rfq.title}'). Review it on the Sourcing tab."
    return (f"Would draft an RFQ with {project.bom_lines.count()} line items from the BOM "
            f"and recommend inviting the vetted vendor organizations.")


def _dfm_suggest(project):
    return ("Would run a DFM pre-screen and raise ~4 standard manufacturability findings "
            "(enclosure draft angles, PCBA test points, single-source flags, packaging).")


def _risk_suggest(project):
    risks = agents.scan_risks(project)
    return "Risk scan:\n" + "\n".join(f"- {r}" for r in risks)


def _firmware_suggest(project):
    from engineering.firmware import detect_mcu_family
    from engineering.models import ComponentCategory
    mcu = project.components.filter(category=ComponentCategory.MCU).first()
    if not mcu:
        return "No MCU selected yet. Add a microcontroller on the Hardware tab, then I can generate firmware."
    from engineering.firmware import detect_mcu_family
    family = detect_mcu_family(mcu.display_name)
    existing = project.files.filter(kind="firmware").first()
    if existing:
        return (
            f"Firmware already generated for {mcu.display_name} ({family}). "
            f"Run again to regenerate with the latest spec and BOM."
        )
    return (
        f"Would generate a complete firmware bundle for **{mcu.display_name}** "
        f"using the **{family}** SDK — covering peripheral init (display, audio, "
        f"power management), FreeRTOS tasks, and the must-have feature loop."
    )


def _pcb_suggest(project):
    from engineering.models import ComponentCategory, ProjectFile
    mcu = project.components.filter(category=ComponentCategory.MCU).first()
    if not mcu:
        return "No MCU selected yet. Add a microcontroller on the Hardware tab first."
    existing = project.files.filter(kind=ProjectFile.Kind.SCHEMATIC).first()
    if existing:
        return (
            f"PCB schematic already generated for {mcu.display_name}. "
            f"Run again to regenerate with the latest spec and BOM."
        )
    pin_count = project.components.count()
    return (
        f"Would generate a PCB schematic package for **{mcu.display_name}** — "
        f"GPIO pin table, decoupling network, design checklist, and a KiCad netlist "
        f"covering {pin_count} selected component(s)."
    )


def register_all():
    register(AgentSpec("compliance", "Compliance Agent",
                       "Scope required certifications from markets & product class.",
                       _compliance_suggest, agents.compliance_agent))
    register(AgentSpec("sourcing", "Sourcing Agent",
                       "Draft an RFQ from the BOM and recommend vendors.",
                       _sourcing_suggest, agents.sourcing_agent))
    register(AgentSpec("dfm", "DFM Agent",
                       "Pre-screen the design and raise manufacturability findings.",
                       _dfm_suggest, agents.dfm_agent))
    register(AgentSpec("pm", "Program-Manager / Risk Agent",
                       "Scan for schedule, sourcing & compliance risks.",
                       _risk_suggest, agents.pm_agent))
    register(AgentSpec("firmware", "Firmware Agent",
                       "Generate chip-specific firmware from the product spec and BOM.",
                       _firmware_suggest, agents.firmware_agent))
    register(AgentSpec("pcb", "PCB Agent",
                       "Generate GPIO pin table, passive components, checklist, and KiCad netlist.",
                       _pcb_suggest, agents.pcb_agent))
