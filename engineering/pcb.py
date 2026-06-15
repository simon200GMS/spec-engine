"""AI PCB Schematic Generation Service.

Reads the project's selected MCU, components, firmware pin data, and BOM,
then calls the configured LLM provider to generate:
  - GPIO pin assignment table
  - Power net diagram data
  - PCB design checklist (power, RF, signal, safety)
  - Passive components list (decoupling caps, pull-ups, etc.)
  - KiCad .net S-expression netlist
  - Schematic design notes

The result JSON is saved as a ProjectFile (kind=schematic) so it can be
downloaded and imported into KiCad 7/8.
"""

from __future__ import annotations

import json

from django.core.files.base import ContentFile

from specs.llm import get_provider

from .firmware import _bom_summary, _spec_section, detect_mcu_family
from .models import ComponentCategory, ProjectFile


def _components_list(project) -> str:
    lines = []
    for c in project.components.all():
        lines.append(f"- {c.get_category_display()}: {c.display_name}")
    return "\n".join(lines) if lines else "No components selected yet."


def _firmware_pins(project) -> str:
    """Extract pin info from the most recent firmware file (best-effort)."""
    fw = project.files.filter(kind=ProjectFile.Kind.FIRMWARE).first()
    if not fw:
        return "No firmware generated yet — AI will propose pin assignments."
    try:
        text = fw.file.read().decode("utf-8")
    except Exception:
        return "Firmware file unreadable."
    lines = [l for l in text.splitlines() if "GPIO" in l or "gpio" in l or "PIN" in l or "#define" in l]
    if not lines:
        return "No explicit pin definitions found in firmware."
    return "\n".join(lines[:60])


def generate(project, user) -> tuple[ProjectFile, dict]:
    """Generate PCB schematic data for the project's selected MCU.

    Returns (ProjectFile, schematic_dict).
    Raises RuntimeError if no MCU is selected.
    """
    mcu_sel = project.components.filter(category=ComponentCategory.MCU).first()
    if not mcu_sel:
        raise RuntimeError(
            "No microcontroller selected. Add an MCU on the Hardware tab first."
        )
    mcu_name = mcu_sel.display_name
    mcu_family = detect_mcu_family(mcu_name)

    components_list = _components_list(project)
    bom = _bom_summary(project)
    hw_spec = _spec_section(project, "hardware_requirements") or "Not specified."
    firmware_pins = _firmware_pins(project)

    provider = get_provider()
    data = provider.generate_pcb_schematic(
        mcu_name=mcu_name,
        mcu_family=mcu_family,
        components_list=components_list,
        bom_summary=bom,
        hw_spec=hw_spec,
        firmware_pins=firmware_pins,
    )

    # Save the full JSON as a downloadable file
    filename = f"schematic_{project.pk}_{mcu_name.replace(' ', '_')}.json"
    pf = ProjectFile(
        project=project,
        kind=ProjectFile.Kind.SCHEMATIC,
        title=f"PCB Schematic Package — {mcu_name}",
        description=f"KiCad netlist + pin table + checklist · {mcu_family}",
        uploaded_by=user,
    )
    pf.file.save(filename, ContentFile(json.dumps(data, indent=2).encode("utf-8")), save=True)

    return pf, data


def build_kicad_sch(data: dict, project_title: str = "SpecForge") -> str:
    """Convert PCB schematic data into a KiCad 10 .kicad_sch file.

    Uses only text elements — no symbol library lookups required,
    so the file opens in KiCad 6/7/8/10 without any missing-symbol errors.
    """
    pins = data.get("pin_assignments", [])
    passives = data.get("passive_components", [])
    power_nets = data.get("power_nets", [])

    def txt(x, y, content, bold=False, size=1.27):
        safe = content.replace('"', "'").replace("\\", "")
        bold_str = " bold" if bold else ""
        return (
            f'  (text "{safe}"\n'
            f'    (at {x} {y} 0)\n'
            f'    (effects (font (size {size} {size}){bold_str}))\n'
            f'  )'
        )

    lines = [
        "(kicad_sch",
        "  (version 20231120)",
        '  (generator "eeschema")',
        '  (generator_version "8.0")',
        '  (paper "A3")',
        "  (title_block",
        f'    (title "{project_title} - AI Schematic")',
        '    (date "2026-06-15")',
        '    (rev "1")',
        '    (company "SpecForge AI")',
        "  )",
        "",
    ]

    # --- Column 1: Power rails (x=20) ---
    lines.append(txt(20, 20, "POWER RAILS", bold=True, size=1.8))
    y = 30
    for pn in power_nets:
        net = pn.get("net", "")
        voltage = pn.get("voltage", "")
        source = pn.get("source", "")
        consumers = ", ".join(pn.get("consumers", []))
        lines.append(txt(20, y, f"{net}  ({voltage})  from: {source}", bold=True, size=1.4))
        y += 6
        lines.append(txt(22, y, f"  -> {consumers}", size=1.1))
        y += 8

    # --- Column 1: Pin assignments grouped by component ---
    components: dict[str, list] = {}
    for p in pins:
        comp = p.get("component", "Unknown")
        components.setdefault(comp, []).append(p)

    y += 5
    lines.append(txt(20, y, "PIN ASSIGNMENTS", bold=True, size=1.8))
    y += 10

    for comp_name, comp_pins in components.items():
        lines.append(txt(20, y, comp_name, bold=True, size=1.5))
        y += 7
        for p in comp_pins:
            gpio = p.get("gpio", "?")
            net = p.get("net_name", "")
            pin_name = p.get("component_pin", "")
            direction = p.get("direction", "")
            notes = p.get("notes", "")
            line = f"GPIO{gpio}  ->  {pin_name}  [{net}]  {direction}  {notes}"
            lines.append(txt(22, y, line, size=1.1))
            y += 6
        y += 5

    # --- Column 2: Passive components (x=160) ---
    if passives:
        lines.append(txt(160, 20, "PASSIVE COMPONENTS", bold=True, size=1.8))
        py = 30
        for pc in passives:
            ref = pc.get("ref", "")
            val = pc.get("value", "")
            net_a = pc.get("net_a", "")
            net_b = pc.get("net_b", "")
            purpose = pc.get("purpose", "")
            lines.append(txt(160, py, f"{ref}  {val}  {net_a} - {net_b}", bold=True, size=1.2))
            py += 5
            lines.append(txt(162, py, purpose, size=1.0))
            py += 7

    lines.append(")")
    return "\n".join(lines)


def get_latest(project) -> tuple[ProjectFile | None, dict | None]:
    """Return the most recently generated schematic file + parsed data."""
    pf = project.files.filter(kind=ProjectFile.Kind.SCHEMATIC).first()
    if not pf:
        return None, None
    try:
        data = json.loads(pf.file.read().decode("utf-8"))
    except Exception:
        data = None
    return pf, data
