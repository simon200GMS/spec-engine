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
    json_bytes = json.dumps(data, indent=2).encode("utf-8")
    pf.content = json.dumps(data)  # stored in DB — survives Railway container restarts
    pf.file.save(filename, ContentFile(json_bytes), save=False)
    pf.save()

    return pf, data


def build_kicad_pcb(data: dict, project_title: str = "SpecForge") -> str:
    """Generate a KiCad 7/8/10 .kicad_pcb file with component placement and traces.

    Produces a real PCB layout file the user can open in KiCad PCB Editor,
    inspect component placement, and export Gerber files for manufacturing.
    """
    pins = data.get("pin_assignments", [])
    passives = data.get("passive_components", [])

    # Build net index
    nets = {"": 0, "GND": 1, "VCC_3V3": 2, "VBAT": 3}
    net_id = 4
    for p in pins:
        n = p.get("net_name", "")
        if n and n not in nets:
            nets[n] = net_id
            net_id += 1

    def net_entry(name):
        return f'  (net {nets.get(name, 0)} "{name}")'

    def pad(num, x, y, w=1.6, h=1.6, shape="circle", layer="F.Cu", net_name=""):
        nid = nets.get(net_name, 0)
        net_str = f' (net {nid} "{net_name}")' if net_name else ""
        return (
            f'    (pad "{num}" smd {shape} (at {x:.2f} {y:.2f}) (size {w} {h})'
            f' (layers "{layer}" "F.Paste" "F.Mask"){net_str})'
        )

    def seg(x1, y1, x2, y2, net_name="", width=0.25, layer="F.Cu"):
        nid = nets.get(net_name, 0)
        return (
            f'  (segment (start {x1:.2f} {y1:.2f}) (end {x2:.2f} {y2:.2f})'
            f' (width {width}) (layer "{layer}") (net {nid}))'
        )

    def silk(x, y, text, size=0.8):
        return (
            f'  (gr_text "{text}" (at {x:.2f} {y:.2f} 0) (layer "F.SilkS")'
            f' (effects (font (size {size} {size}))))'
        )

    lines = [
        "(kicad_pcb",
        "  (version 20221018)",
        '  (generator "pcbnew")',
        "  (general (thickness 1.6))",
        '  (paper "A4")',
        "  (layers",
        '    (0 "F.Cu" signal)',
        '    (31 "B.Cu" signal)',
        '    (36 "B.SilkS" user "B.Silkscreen")',
        '    (37 "F.SilkS" user "F.Silkscreen")',
        '    (38 "B.Mask" user)',
        '    (39 "F.Mask" user)',
        '    (44 "Edge.Cuts" user)',
        "  )",
        "  (setup",
        "    (pad_to_mask_clearance 0.05)",
        "  )",
        "",
    ]

    # Net declarations
    lines.append('  (net 0 "")')
    for name, nid in sorted(nets.items(), key=lambda x: x[1]):
        if name:
            lines.append(f'  (net {nid} "{name}")')
    lines.append("")

    # ── Board outline 80×60 mm ──────────────────────────────────────────────
    lines += [
        '  (gr_rect (start 0 0) (end 80 60) (layer "Edge.Cuts") (width 0.1))',
        silk(2, 2, f"{project_title} PCB — SpecForge AI", size=1.2),
        "",
    ]

    # ── ESP32-S3-WROOM-1 module (18×25.5 mm) at centre-left ─────────────────
    mx, my = 20, 15          # module top-left
    mw, mh = 18, 25.5        # module size
    lines += [
        f'  (footprint "RF_Module:ESP32-S3-WROOM-1" (layer "F.Cu") (at {mx + mw/2:.1f} {my + mh/2:.1f})',
        f'    (property "Reference" "U1" (at 0 -14 0) (layer "F.SilkS")'
        f' (effects (font (size 1 1))))',
        f'    (property "Value" "ESP32-S3-WROOM-1" (at 0 14 0) (layer "F.Fab")'
        f' (effects (font (size 1 1))))',
        # Module body outline
        f'    (fp_rect (start {-mw/2:.1f} {-mh/2:.1f}) (end {mw/2:.1f} {mh/2:.1f})'
        f' (layer "F.Fab") (width 0.1))',
    ]

    # Left-side castellated pads (GPIO pins) — 19 pads at 1.27 mm pitch
    left_pins = [
        ("GND", "GND"), ("3V3", "VCC_3V3"), ("EN", ""), ("GPIO4", ""),
        ("GPIO5", ""), ("GPIO6", ""), ("GPIO7", ""), ("GPIO15", ""),
        ("GPIO16", ""), ("GPIO17", ""), ("GPIO18", ""), ("GPIO8", ""),
        ("GPIO19", ""), ("GPIO20", ""), ("GPIO3", ""), ("GPIO46", ""),
        ("GPIO9", ""), ("GPIO10", ""), ("GPIO11", ""),
    ]
    for i, (pname, net_name) in enumerate(left_pins):
        py = -mh / 2 + 1.5 + i * 1.27
        lines.append(pad(f"L{i+1}", -mw/2, py, 1.6, 1.0, "rect", "F.Cu", net_name))

    # Right-side castellated pads
    right_pins = [
        ("GND", "GND"), ("GPIO12", ""), ("GPIO13", ""), ("GPIO14", ""),
        ("GPIO21", ""), ("GPIO47", ""), ("GPIO48", ""), ("GPIO45", ""),
        ("GPIO0", ""), ("GPIO35", ""), ("GPIO36", ""), ("GPIO37", ""),
        ("GPIO38", ""), ("GPIO39", ""), ("GPIO40", ""), ("GPIO41", ""),
        ("GPIO42", ""), ("GPIO2", ""), ("GPIO1", ""),
    ]
    for i, (pname, net_name) in enumerate(right_pins):
        py = -mh / 2 + 1.5 + i * 1.27
        lines.append(pad(f"R{i+1}", mw/2, py, 1.6, 1.0, "rect", "F.Cu", net_name))

    lines.append("  )")
    lines.append("")

    # ── Peripheral components placed around the ESP32 ────────────────────────
    components: dict[str, list] = {}
    for p in pins:
        comp = p.get("component", "Unknown")
        components.setdefault(comp, []).append(p)

    comp_positions = [
        (55, 5),   (55, 20), (55, 35), (55, 50),
        (5,  45),  (20, 45), (35, 45),
    ]
    used = 0
    comp_refs: dict[str, tuple] = {}

    for comp_name, comp_pins in components.items():
        if used >= len(comp_positions):
            break
        cx, cy = comp_positions[used]
        ref = f"U{used + 2}"
        comp_refs[comp_name] = (cx, cy, ref)
        safe_name = comp_name.replace('"', "'")
        lines += [
            f'  (footprint "SpecForge:{ref}" (layer "F.Cu") (at {cx} {cy})',
            f'    (property "Reference" "{ref}" (at 0 -3 0) (layer "F.SilkS")'
            f' (effects (font (size 0.8 0.8))))',
            f'    (property "Value" "{safe_name}" (at 0 3 0) (layer "F.Fab")'
            f' (effects (font (size 0.8 0.8))))',
            f'    (fp_rect (start -4 -2.5) (end 4 2.5) (layer "F.Fab") (width 0.1))',
        ]
        for j, p in enumerate(comp_pins[:8]):
            net_name = p.get("net_name", "")
            px = -3 + j * 0.9
            lines.append(pad(j + 1, px, 0, 0.8, 0.8, "circle", "F.Cu", net_name))
        lines.append("  )")
        lines.append(silk(cx - 3, cy - 4, safe_name[:20], size=0.7))
        used += 1

    lines.append("")

    # ── Power traces: VCC_3V3 and GND buses ──────────────────────────────────
    # GND rail along bottom
    lines.append(seg(2, 57, 78, 57, "GND", width=0.5, layer="B.Cu"))
    # VCC_3V3 rail along top
    lines.append(seg(2, 3, 78, 3, "VCC_3V3", width=0.5, layer="B.Cu"))
    # Connect ESP32 GND pad to bottom rail
    lines.append(seg(mx, my + mh, mx, 57, "GND", width=0.4, layer="B.Cu"))
    # Connect ESP32 VCC pad to top rail
    lines.append(seg(mx, my, mx, 3, "VCC_3V3", width=0.4, layer="B.Cu"))

    # ── Signal traces: ESP32 → peripherals (top 10 pin assignments) ──────────
    for p in pins[:10]:
        gpio = p.get("gpio", 0)
        net_name = p.get("net_name", "")
        comp_name = p.get("component", "")
        if comp_name in comp_refs:
            tx, ty, _ = comp_refs[comp_name]
            # Route from right side of module to component
            ex = mx + mw
            ey = my + 3 + (gpio % 19) * 1.27
            lines.append(seg(ex, ey, tx - 4, ty, net_name, width=0.2))

    lines.append("")

    # ── Decoupling caps near ESP32 ────────────────────────────────────────────
    for i, pc in enumerate(passives[:6]):
        ref = pc.get("ref", f"C{i+1}")
        val = pc.get("value", "100nF")
        net_a = pc.get("net_a", "VCC_3V3")
        cx = mx + mw + 3 + (i % 3) * 5
        cy = my + 2 + (i // 3) * 5
        lines += [
            f'  (footprint "Capacitor_SMD:C_0402" (layer "F.Cu") (at {cx} {cy})',
            f'    (property "Reference" "{ref}" (at 0 -1.5 0) (layer "F.SilkS")'
            f' (effects (font (size 0.6 0.6))))',
            f'    (property "Value" "{val}" (at 0 1.5 0) (layer "F.Fab")'
            f' (effects (font (size 0.6 0.6))))',
            pad("1", -0.5, 0, 0.5, 0.5, "rect", "F.Cu", net_a),
            pad("2",  0.5, 0, 0.5, 0.5, "rect", "F.Cu", "GND"),
            "  )",
        ]
        lines.append(seg(cx - 0.5, cy, mx + mw, cy, net_a, width=0.15))
        lines.append(seg(cx + 0.5, cy, cx + 1.5, cy, "GND", width=0.15))

    lines.append("")
    lines.append(")")
    return "\n".join(lines)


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
    # Prefer DB content (survives Railway ephemeral FS restarts), fall back to file
    if pf.content:
        try:
            data = json.loads(pf.content)
            return pf, data
        except Exception:
            pass
    try:
        data = json.loads(pf.file.read().decode("utf-8"))
    except Exception:
        data = None
    return pf, data
