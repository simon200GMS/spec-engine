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
