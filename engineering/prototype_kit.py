"""Universal Prototype Build Kit Engine (Make vs. Buy + DIY Assembly + Bench Tests).

Works for ANY product type (mechanical, electronic, or hybrid):
  1. Classifies custom structural/housing parts into 3D Print (Make), linked
     directly to generated per-part STL downloads with material & slicer settings.
  2. Identifies every non-printable off-the-shelf part to Buy Locally / Online,
     synced to exact CAD mating geometry (AS568 O-ring dash size, silicone
     check-valve OD, mesh disc OD, fastener size, electronics dev boards/modules)
     with realistic 1-unit prototype costs, local store aisle hints, and direct
     URL-encoded links to Home Depot, Amazon, McMaster-Carr, Digi-Key, and Mouser.
  3. Generates numbered DIY assembly steps and pass/fail bench test checklists.
  4. Supports 1-click AI enhancement via SpecForge's configured LLM provider.
"""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Any
from urllib.parse import quote_plus

from specs.llm import get_provider
from specs.llm.base import _extract_json
from specs.services.safety_gate import (
    analyze_product_safety,
    build_safety_prompt_block,
    get_safety_bench_tests,
    get_safety_hardware_items,
)

from . import mechanical_cad as mcad
from .models import (
    PrototypeAssemblyStep,
    PrototypeBenchTest,
    PrototypeKit,
    PrototypeKitItem,
)


# ---------------------------------------------------------------------------
# Supplier Search Link Builder
# ---------------------------------------------------------------------------
def build_supplier_links(
    query: str,
    *,
    include_electronics: bool = False,
    include_homedepot: bool = True,
    include_mcmaster: bool = True,
) -> list[dict[str, str]]:
    """Build properly URL-encoded search links for fast local & online sourcing."""
    q = quote_plus(query.strip())
    links: list[dict[str, str]] = []
    if include_homedepot:
        links.append({"label": "Home Depot", "url": f"https://www.homedepot.com/s/{q}"})
    links.append({"label": "Amazon", "url": f"https://www.amazon.com/s?k={q}"})
    if include_mcmaster:
        links.append({"label": "McMaster-Carr", "url": f"https://www.mcmaster.com/?q={q}"})
    if include_electronics:
        links.append({"label": "Digi-Key", "url": f"https://www.digikey.com/en/products/result?keywords={q}"})
        links.append({"label": "Mouser", "url": f"https://www.mouser.com/c/?q={q}"})
    return links


# ---------------------------------------------------------------------------
# Spec & Context Extraction Helpers
# ---------------------------------------------------------------------------
def _gather_spec_text(project) -> str:
    chunks = [project.title or "", project.idea or ""]
    spec = getattr(project, "specification", None)
    if spec:
        for sec in spec.sections.all():
            chunks.append(sec.body or "")
        for bom in spec.bom_items.all():
            chunks.append(f"{bom.component} {bom.category} {getattr(bom, 'notes', '')}")
    return " ".join(chunks).lower()


def _estimate_print_metrics(triangle_count: int, part_key: str) -> tuple[str, float, Decimal]:
    """Return (est_print_time, est_filament_g, est_filament_cost_usd)."""
    if "body" in part_key or "vessel" in part_key or "grip" in part_key:
        return ("1h 35m", 18.0, Decimal("0.55"))
    if "cap" in part_key or "lid" in part_key:
        return ("35m", 6.5, Decimal("0.20"))
    if "mouthpiece" in part_key or "nozzle" in part_key:
        return ("40m", 7.0, Decimal("0.22"))
    return ("20m", 3.5, Decimal("0.12"))


def _is_packaging_or_housing(text: str) -> bool:
    t = text.lower()
    skip_words = (
        "carton", "tray", "box", "packaging", "label", "manual", "insert card",
        "shrink", "blister", "barcode", "polybag", "shipping", "body", "tube",
        "housing", "enclosure", "shell", "cap", "mouthpiece", "lid", "ring",
        "tooling", "mold", "assembly labor",
    )
    return any(w in t for w in skip_words)


# ---------------------------------------------------------------------------
# Core Generator
# ---------------------------------------------------------------------------
def generate_prototype_kit(project, *, preserve_custom: bool = True) -> PrototypeKit:
    """Build or regenerate the complete Prototype Build Kit for any product."""
    kit, _ = PrototypeKit.objects.get_or_create(project=project)

    # Clear previously auto-generated rows (optionally preserve user custom items)
    if preserve_custom:
        kit.items.filter(is_custom=False).delete()
    else:
        kit.items.all().delete()
    kit.assembly_steps.all().delete()
    kit.bench_tests.all().delete()

    ptype = getattr(project, "product_type", "electronic") or "electronic"
    is_mech = ptype == "mechanical"
    is_hybrid = ptype == "hybrid"
    is_elec = ptype == "electronic"

    spec_text = _gather_spec_text(project)
    is_fluid_device = any(
        k in spec_text
        for k in ("bubble", "liquid", "fluid", "reservoir", "ml", "blow", "valve", "seal", "o-ring", "water", "soap")
    )

    # Always pull mechanical CAD params + mating specs for mechanical & hybrid (or if saved)
    saved_cad = mcad.get_latest_params(project)
    use_mech_cad = is_mech or is_hybrid or (saved_cad is not None)
    cad_params = saved_cad or mcad.default_params_from_project(project)
    mating = mcad.get_mating_specs(cad_params)
    cad_parts = mcad.build_parts(cad_params) if use_mech_cad else []

    make_items: list[dict[str, Any]] = []
    buy_items: list[dict[str, Any]] = []

    # -----------------------------------------------------------------------
    # 1. MAKE (3D PRINT) ITEMS
    # -----------------------------------------------------------------------
    if use_mech_cad and cad_parts:
        for part in cad_parts:
            if not part.get("printable", True):
                continue
            ptime, grams, fcost = _estimate_print_metrics(len(part.get("triangles", [])), part["key"])
            make_items.append({
                "name": part["name"],
                "category": "3D Printed Mechanical Part",
                "standard_spec": f"Custom STL ({part['key']}.stl) · {mating['print_clearance_mm']} mm clearance",
                "qty_for_one": "1",
                "est_proto_cost": fcost,
                "mating_note": part.get("notes", ""),
                "stl_part_key": part["key"],
                "print_material": "PETG (water-tight / food-safe)" if is_fluid_device else "PETG or PLA+",
                "print_settings": "0.16 mm layer · 0.4 mm nozzle · 3 walls · 20% gyroid · upright on Z (no supports)",
                "est_print_time": ptime,
                "est_filament_g": grams,
            })
    else:
        # Electronic product without mechanical CAD -> standard 2-shell PCB enclosure
        make_items.extend([
            {
                "name": "Top Enclosure Shell",
                "category": "3D Printed Enclosure",
                "standard_spec": "Custom OpenSCAD/STL top housing with display/button cutouts",
                "qty_for_one": "1",
                "est_proto_cost": Decimal("0.90"),
                "mating_note": "Snaps onto bottom shell; houses UI cutouts & light pipes",
                "stl_part_key": "",
                "print_material": "PLA+ or PETG",
                "print_settings": "0.20 mm layer · 3 walls · 20% gyroid · print face-down, no supports",
                "est_print_time": "2h 10m",
                "est_filament_g": 32.0,
            },
            {
                "name": "Bottom Enclosure Shell & PCB Bosses",
                "category": "3D Printed Enclosure",
                "standard_spec": "Custom OpenSCAD/STL base with 4× M2.5 mounting bosses",
                "qty_for_one": "1",
                "est_proto_cost": Decimal("0.85"),
                "mating_note": "Accepts M2.5×6 mm screws or brass heat-set inserts for PCB mounting",
                "stl_part_key": "",
                "print_material": "PLA+ or PETG",
                "print_settings": "0.20 mm layer · 3 walls · 20% gyroid · 3-line brim",
                "est_print_time": "2h 00m",
                "est_filament_g": 30.0,
            },
        ])

    # -----------------------------------------------------------------------
    # 2. BUY OFF-THE-SHELF ITEMS (LOCAL / FAST ONLINE)
    # -----------------------------------------------------------------------
    added_buy_keys: set[str] = set()

    if use_mech_cad:
        # A. Exact CAD-synced AS568 Silicone O-Ring
        if mating["template_key"] in ("tubular_device", "container_cap", "custom_mechanical") or is_fluid_device:
            dash = mating["as568_dash"]
            buy_items.append({
                "name": f"Silicone O-Ring ({dash})",
                "category": "Seals & Gaskets",
                "standard_spec": f"{dash} · Food-grade Silicone 70A · ID {mating['oring_id_mm']} mm × CS {mating['oring_cs_mm']} mm",
                "qty_for_one": "1 (buy 10-pack)",
                "est_proto_cost": Decimal("4.99"),
                "mating_note": f"Seats in body O-ring gland ({mating['gland_width_mm']}×{mating['gland_depth_mm']} mm, {mating['oring_squeeze_pct']}% compression squeeze)",
                "local_hint": "Home Depot / Lowe's plumbing O-ring aisle (Danco assortment) or Ace Hardware O-ring drawer",
                "buy_links": build_supplier_links(f"{dash} silicone o-ring"),
            })
            added_buy_keys.add("oring")

        # B. Exact CAD-synced One-Way Silicone Check Valve (prevents accidental inhalation / backflow)
        if mating["include_internal_airway"] or any(k in spec_text for k in ("blow", "inhale", "valve", "check valve", "bubble", "backflow")):
            vod = mating["valve_od_mm"]
            vseat = mating["valve_seat_id_mm"]
            buy_items.append({
                "name": f"Miniature Silicone One-Way Check Valve (Ø{vod} mm)",
                "category": "Fluid & Airflow Control",
                "standard_spec": f"Food-grade silicone duckbill or umbrella check valve, Ø{vod} mm OD",
                "qty_for_one": "1 (buy 5-pack)",
                "est_proto_cost": Decimal("8.99"),
                "mating_note": f"Press-fits into mouthpiece recessed seat (Ø{vseat} mm pocket with {mating['print_clearance_mm']} mm clearance)",
                "local_hint": "Local aquarium shop (air-line check valve) or medical/baby bottle valve; fastest exact size on Amazon / McMaster",
                "buy_links": build_supplier_links(f"silicone duckbill check valve {vod}mm", include_homedepot=False),
            })
            added_buy_keys.add("valve")

        # C. Stainless Mesh Disc / Nozzle Screen
        if any(k in spec_text for k in ("mesh", "screen", "filter", "bubble", "nozzle", "sieve")):
            mod = mating["mesh_od_mm"]
            buy_items.append({
                "name": f"316L Stainless Steel Fine Mesh Disc (Ø{mod} mm)",
                "category": "Nozzle & Filtration",
                "standard_spec": f"316L stainless steel woven wire mesh, 100–150 µm (100–150 mesh), cut to Ø{mod} mm",
                "qty_for_one": "1 disc (buy 1 sheet or aerator pack)",
                "est_proto_cost": Decimal("6.50"),
                "mating_note": f"Clamped inside Snap-In Mesh / Nozzle Ring (04_mesh_ring, Ø{mod} mm bore)",
                "local_hint": "Home Depot plumbing faucet aerator screen pack, or fine stainless tea-strainer cut with tin snips",
                "buy_links": build_supplier_links("316 stainless steel 100 mesh screen"),
            })
            added_buy_keys.add("mesh")

        # D. Capillary Wick Rod
        if any(k in spec_text for k in ("wick", "capillary", "cotton", "absorb", "bubble", "diffuser")):
            buy_items.append({
                "name": f"Capillary Wick Rod (Ø{mating['wick_od_mm']:g} mm × {mating['wick_length_mm']} mm)",
                "category": "Fluid Delivery",
                "standard_spec": f"Porous PP or cotton diffuser wick rod, Ø{mating['wick_od_mm']:g} mm (trim to {mating['wick_length_mm']} mm)",
                "qty_for_one": "1 rod (buy 10-pack)",
                "est_proto_cost": Decimal("5.99"),
                "mating_note": "Runs inside annular liquid reservoir from base to nozzle mesh ring",
                "local_hint": "Craft store (Michaels / Hobby Lobby) essential-oil diffuser refill wicks or cotton swabs",
                "buy_links": build_supplier_links(f"{mating['wick_od_mm']:g}mm cotton diffuser wick rod", include_homedepot=False, include_mcmaster=False),
            })
            added_buy_keys.add("wick")

        # E. Bubble Solution / Food-Grade Test Fluid
        if any(k in spec_text for k in ("bubble", "glycerin", "surfactant", "soap")):
            buy_items.append({
                "name": "Food-Grade Vegetable Glycerin & Mild Surfactant (Test Solution)",
                "category": "Consumables / Test Fluid",
                "standard_spec": "USP Food-grade vegetable glycerin (10%) + mild dish surfactant (10%) + distilled water (80%)",
                "qty_for_one": "100 mL test batch",
                "est_proto_cost": Decimal("7.50"),
                "mating_note": f"Fills main reservoir ({mating['usable_ml']} mL usable volume) for bench testing",
                "local_hint": "Local pharmacy (CVS / Walgreens skincare aisle for USP glycerin) + grocery store dish soap & distilled water",
                "buy_links": build_supplier_links("food grade vegetable glycerin usp", include_homedepot=False, include_mcmaster=False),
            })
            added_buy_keys.add("solution")

        # F. Fasteners for handheld / boxed mechanical assemblies
        if mating["template_key"] == "handheld_mechanical" or any(k in spec_text for k in ("screw", "bolt", "fastener", "hinge", "spring")):
            buy_items.append({
                "name": "M3×8 mm Stainless Screws & Brass Heat-Set Inserts",
                "category": "Fasteners & Hardware",
                "standard_spec": "M3×8 mm 304 stainless pan-head machine screws + M3×4 mm brass heat-set inserts",
                "qty_for_one": "4 screws + 4 inserts (small pack)",
                "est_proto_cost": Decimal("6.99"),
                "mating_note": "Secures snap-fit end cap & internal baffle for repeatable prototype teardowns",
                "local_hint": "Home Depot / Lowe's / Ace Hardware metric fastener drawers (screws); Amazon / McMaster for heat-set inserts",
                "buy_links": build_supplier_links("M3x8 stainless machine screw heat set insert"),
            })
            added_buy_keys.add("fasteners")

    # Electronic & Hybrid off-the-shelf modules
    if is_elec or is_hybrid:
        proj_components = list(project.components.select_related("component").all())
        for pc in proj_components:
            if getattr(pc, "is_na", False):
                continue
            comp = pc.component
            label = pc.custom_category_label or pc.get_category_display()
            comp_name = comp.name if comp else f"{label} Module"
            comp_spec = (
                f"{comp.manufacturer} {comp.part_number}"
                if comp and (comp.manufacturer or comp.part_number)
                else f"Standard {label} breakout / dev module"
            )
            # 1-unit prototype retail cost is typically ~3-5x 10k-unit cost (min $2.50)
            unit_c = Decimal(str(comp.unit_cost)) if (comp and comp.unit_cost) else Decimal("3.50")
            proto_cost = max(Decimal("2.50"), (unit_c * Decimal("3")).quantize(Decimal("0.01")))
            buy_items.append({
                "name": f"{comp_name} ({label})",
                "category": "Electronics Module",
                "standard_spec": comp_spec,
                "qty_for_one": str(pc.quantity or 1),
                "est_proto_cost": proto_cost,
                "mating_note": f"Mounts inside enclosure / breadboard for functional {label.lower()} bench verification",
                "local_hint": "Micro Center (if nearby) for dev boards & sensors; fastest online via Digi-Key, Mouser, or Amazon",
                "buy_links": build_supplier_links(comp_name, include_electronics=True, include_homedepot=False, include_mcmaster=False),
            })

        # Always add essential electronics prototyping hardware
        if not proj_components:
            buy_items.append({
                "name": "MCU Development Board (ESP32-S3 / RP2040 / STM32)",
                "category": "Electronics Module",
                "standard_spec": "USB-C microcontroller dev board matching firmware pinout",
                "qty_for_one": "1",
                "est_proto_cost": Decimal("11.99"),
                "mating_note": "Mounts on bottom enclosure PCB bosses for bench prototype",
                "local_hint": "Micro Center maker aisle or next-day on Amazon / Digi-Key",
                "buy_links": build_supplier_links("ESP32-S3 dev board USB-C", include_electronics=True, include_homedepot=False, include_mcmaster=False),
            })

        buy_items.extend([
            {
                "name": "M2.5×6 mm Screws & Brass Heat-Set Inserts",
                "category": "Fasteners & Hardware",
                "standard_spec": "M2.5×6 mm stainless pan-head screws + M2.5 brass heat-set inserts",
                "qty_for_one": "4 screws + 4 inserts (assortment)",
                "est_proto_cost": Decimal("6.99"),
                "mating_note": "Fastens PCB / dev board to 3D-printed M2.5 mounting posts",
                "local_hint": "Ace Hardware / Home Depot metric fastener drawer (screws) + Amazon for inserts",
                "buy_links": build_supplier_links("M2.5x6 screw brass heat set insert", include_electronics=False),
            },
            {
                "name": "22 AWG Silicone Hookup Wire & JST-PH 2.0 Connectors",
                "category": "Wiring & Power",
                "standard_spec": "22 AWG stranded silicone wire kit + JST-PH 2-pin/4-pin pigtails",
                "qty_for_one": "1 starter kit",
                "est_proto_cost": Decimal("8.99"),
                "mating_note": "Connects battery, speaker, switches, and display inside printed housing",
                "local_hint": "Home Depot electrical aisle (hookup wire) / Micro Center / Amazon",
                "buy_links": build_supplier_links("22 AWG silicone wire JST PH connector", include_electronics=True, include_mcmaster=False),
            },
        ])

    # Pull any additional non-housing, non-packaging BOM items from the Specification
    spec = getattr(project, "specification", None)
    if spec:
        existing_names = " ".join(b["name"].lower() for b in buy_items)
        for bom in spec.bom_items.all()[:12]:
            cname = (bom.component or "").strip()
            if not cname or _is_packaging_or_housing(f"{cname} {bom.category}"):
                continue
            low = cname.lower()
            if any(tok in existing_names for tok in (low[:12], "o-ring", "silicone seal") if tok in low):
                continue
            if "o-ring" in low and "oring" in added_buy_keys:
                continue
            if "mesh" in low and "mesh" in added_buy_keys:
                continue
            if "wick" in low and "wick" in added_buy_keys:
                continue
            if ("solution" in low or "glycerin" in low or "pod" in low) and "solution" in added_buy_keys:
                continue
            if "valve" in low and "valve" in added_buy_keys:
                continue
            proto_c = max(Decimal("3.00"), (Decimal(str(bom.unit_cost or 1)) * Decimal("4")).quantize(Decimal("0.01")))
            buy_items.append({
                "name": cname,
                "category": bom.category or "Spec BOM Part",
                "standard_spec": (getattr(bom, 'notes', '') or f"Single-unit prototype substitute for {cname}")[:240],
                "qty_for_one": str(bom.quantity or 1),
                "est_proto_cost": min(proto_c, Decimal("45.00")),
                "mating_note": "From Specification BOM — verify fit against 3D-printed housing before assembly",
                "local_hint": "Local hardware / specialty store or fast online delivery",
                "buy_links": build_supplier_links(cname, include_electronics=(is_elec or is_hybrid)),
            })
            existing_names += " " + low

    # Universal Safety & Misuse-Prevention Gate: ensure mandatory safety hardware for triggered hazards
    safety_analysis = analyze_product_safety(project, spec_text=spec_text)
    existing_buy_lower = " ".join(b["name"].lower() for b in buy_items)
    if "bms" in existing_buy_lower or "pcm" in existing_buy_lower or "protection" in existing_buy_lower:
        added_buy_keys.add("bms")
    if "o-ring" in existing_buy_lower or "oring" in existing_buy_lower:
        added_buy_keys.add("oring")
    if "check valve" in existing_buy_lower or "duckbill" in existing_buy_lower:
        added_buy_keys.add("valve")

    for s_item in get_safety_hardware_items(
        safety_analysis,
        mating=mating,
        existing_keys=added_buy_keys,
        link_builder=build_supplier_links,
    ):
        s_key = s_item.pop("key", None)
        buy_items.append(s_item)
        if s_key:
            added_buy_keys.add(s_key)

    # Persist Make & Buy items
    for idx, item in enumerate(make_items, start=1):
        PrototypeKitItem.objects.create(
            kit=kit,
            kind=PrototypeKitItem.Kind.MAKE_3D_PRINT,
            order=idx,
            **item,
        )
    for idx, item in enumerate(buy_items, start=1):
        PrototypeKitItem.objects.create(
            kit=kit,
            kind=PrototypeKitItem.Kind.BUY_OFF_SHELF,
            order=idx,
            **item,
        )

    # -----------------------------------------------------------------------
    # 3. DIY ASSEMBLY STEPS
    # -----------------------------------------------------------------------
    if is_mech or (use_mech_cad and is_fluid_device):
        steps = [
            (
                "Print & clean all custom structural parts",
                f"Print all {len(make_items)} custom STL parts upright at 0.16 mm layer height (PETG recommended for water-tightness). Remove any elephant's foot or stringing from the helical threads and O-ring groove.",
                ", ".join(m["name"] for m in make_items),
            ),
            (
                "Dry-fit helical threads & snap tolerances",
                f"Screw the Threaded Cap onto the Main Body ({mating['thread_spec']}) 3–4 times to burnish the 45° printed threads until smooth. Verify the Mouthpiece spigot and Mesh Ring snap cleanly into the bore.",
                "Main Body, Threaded Cap, Mouthpiece, Mesh Ring",
            ),
            (
                f"Install {mating['as568_dash']} Silicone O-Ring",
                f"Roll the {mating['as568_dash']} silicone O-ring (CS {mating['oring_cs_mm']} mm) into the body's {mating['gland_width_mm']}×{mating['gland_depth_mm']} mm compression groove. Apply a light coat of food-grade glycerin so it doesn't pinch when threading the cap.",
                f"Main Body, {mating['as568_dash']} O-Ring",
            ),
            (
                "Press-fit one-way silicone check valve into mouthpiece",
                f"Insert the Ø{mating['valve_od_mm']} mm silicone check valve into the mouthpiece's Ø{mating['valve_seat_id_mm']} mm recessed pocket with flow oriented OUTWARD (away from lips) so accidental inhalation seals shut immediately.",
                "Mouthpiece, Silicone Check Valve",
            ),
            (
                "Assemble nozzle mesh & capillary wick",
                f"Trim the 316L stainless mesh to Ø{mating['mesh_od_mm']} mm, seat it inside the Snap-In Mesh Ring, and snap into the distal bore. Insert the Ø{mating['wick_od_mm']:g} mm capillary wick rod into the annular reservoir so it contacts the mesh.",
                "Mesh Ring, 316L Mesh Disc, Capillary Wick Rod",
            ),
            (
                "Load test fluid & close assembly",
                f"Fill the reservoir with up to {mating['usable_ml']} mL of test solution, thread the fill cap snug against the {mating['as568_dash']} O-ring, press-fit the mouthpiece, and proceed to Bench Tests.",
                "Complete Prototype Assembly",
            ),
        ]
    elif is_mech:
        steps = [
            (
                "Print & deburr custom mechanical parts",
                f"Print all {len(make_items)} custom STL parts in PETG or PLA+ at 0.16–0.20 mm layers with 3 walls. Clean any brim or seam bumps on mating faces.",
                ", ".join(m["name"] for m in make_items),
            ),
            (
                "Install heat-set inserts & hardware",
                "Press brass heat-set inserts into boss holes using a soldering iron at ~220 °C, keeping each insert flush and perpendicular.",
                "Printed Housing, Fasteners & Inserts",
            ),
            (
                "Fit internal baffles, seals & moving parts",
                "Seat gaskets/O-rings and internal dividers into their molded pockets; verify free travel with no binding.",
                "Internal Baffle, Seals",
            ),
            (
                "Final closure & mechanical check",
                "Fasten the end cap / nozzle tip, torque screws snug (do not strip plastic bosses), and proceed to Bench Tests.",
                "Complete Assembly",
            ),
        ]
    else:
        steps = [
            (
                "Print top & bottom enclosure shells",
                "Print both enclosure shells face-down at 0.20 mm layer height (3 walls, 20% gyroid). Clear all display, button, and port cutouts.",
                "Top Enclosure Shell, Bottom Enclosure Shell",
            ),
            (
                "Install M2.5 brass heat-set inserts",
                "Press M2.5 brass heat-set inserts into the 4 PCB mounting bosses in the bottom shell using a soldering iron at ~210 °C.",
                "Bottom Enclosure Shell, M2.5 Heat-Set Inserts",
            ),
            (
                "Bench-wire electronics outside the enclosure",
                "Connect the MCU dev board, power/battery module, display, speaker, and switches on the bench with 22 AWG silicone wire & JST-PH pigtails. Flash starter firmware and confirm basic operation before mounting.",
                "MCU Board, Electronics Modules, Hookup Wire",
            ),
            (
                "Mount electronics & close enclosure",
                "Fasten the PCB/dev board to the bottom shell with M2.5×6 mm screws, route wires clear of snap tabs, snap the top shell closed, and run Bench Tests.",
                "Complete Prototype Assembly",
            ),
        ]

    for idx, (title, instr, parts_used) in enumerate(steps, start=1):
        PrototypeAssemblyStep.objects.create(
            kit=kit, order=idx, title=title, instructions=instr, parts_used=parts_used
        )

    # -----------------------------------------------------------------------
    # 4. PROTOTYPE BENCH TESTS (PASS/FAIL)
    # -----------------------------------------------------------------------
    if is_mech or (use_mech_cad and is_fluid_device):
        tests = [
            (
                "Thread & Snap Clearance Fit Test",
                "Thread and unthread the cap 5 full cycles; snap-fit mouthpiece and mesh ring in and out.",
                "Smooth engagement without cracking, cross-threading, or excessive wobble.",
            ),
            (
                "Water / Inverted Pocket Leak Test",
                f"Fill reservoir with {mating['usable_ml']} mL dyed water, tighten cap against {mating['as568_dash']} O-ring, invert and shake gently over a paper towel for 15 minutes.",
                "Zero visible drips or weeping around threads, O-ring gland, or mouthpiece seam.",
            ),
            (
                "Anti-Inhale One-Way Check-Valve Test",
                "With plain water in the reservoir, apply gentle suction at the mouthpiece (simulating an accidental smoker inhale reflex).",
                "Check valve seals immediately; zero liquid reaches the mouthpiece tip.",
            ),
            (
                "Airflow & Functional Output Test",
                "Blow steadily through the mouthpiece at normal exhale pressure and observe output rate, priming time, and ergonomics.",
                "Consistent output without sputtering, excessive back-pressure, or hand fatigue.",
            ),
        ]
    else:
        tests = [
            (
                "Power-On & Rail Voltage Check",
                "Measure 5V / 3.3V rails with a multimeter before and after connecting battery/USB-C.",
                "Stable regulated rails within ±5%, zero shorts or abnormal heat.",
            ),
            (
                "Functional I/O & Firmware Test",
                "Exercise every button, sensor, display, and audio output with the unit assembled.",
                "All inputs register cleanly and outputs match specification behavior.",
            ),
            (
                "Enclosure Fit & Ergonomics Test",
                "Verify port alignment, button travel, screw tension, and comfortable hand-feel.",
                "No pinched wires, crisp button clicks, and zero shell rattle.",
            ),
        ]

    # Append hazard-specific misuse-prevention bench tests (deduplicated by topic)
    existing_test_text = " ".join(f"{n} {p}".lower() for n, p, _ in tests)
    for s_name, s_proc, s_crit in get_safety_bench_tests(safety_analysis, mating=mating):
        low_name = s_name.lower()
        if "anti-inhale" in low_name and "anti-inhale" in existing_test_text:
            continue
        if "leak" in low_name and "leak" in existing_test_text:
            continue
        if "choke-tube" in low_name and "choke-tube" in existing_test_text:
            continue
        if "thermal" in low_name and "thermal" in existing_test_text:
            continue
        if "pinch-point" in low_name and "pinch-point" in existing_test_text:
            continue
        tests.append((s_name, s_proc, s_crit))
        existing_test_text += " " + low_name

    for idx, (name, proc, criteria) in enumerate(tests, start=1):
        PrototypeBenchTest.objects.create(
            kit=kit, order=idx, name=name, procedure=proc, pass_criteria=criteria
        )

    kit.summary = (
        f"{len(make_items)} custom parts to 3D print + {len(buy_items)} off-the-shelf parts to buy "
        f"locally/online for a working 1-unit {ptype} prototype."
    )
    kit.ai_enhanced = False
    kit.save()
    return kit


def get_or_create_kit(project) -> PrototypeKit:
    kit = PrototypeKit.objects.filter(project=project).first()
    if kit is None or not kit.items.exists():
        return generate_prototype_kit(project)
    return kit


# ---------------------------------------------------------------------------
# 1-Click AI Enhancement
# ---------------------------------------------------------------------------
AI_ENHANCE_SYSTEM = """You are a hands-on hardware & mechanical prototyping engineer.
Given a product specification, its current 3D-printed CAD mating dimensions, and its
current Make-vs-Buy Prototype Kit, return a JSON object that enriches the kit with
product-specific off-the-shelf parts, local hardware-store aisle hints, tailored
DIY assembly steps, and concrete pass/fail bench tests.

Return ONLY valid JSON with this exact schema:
{
  "summary": "1-2 sentence practical prototyping strategy for this exact product",
  "extra_buy_items": [
    {
      "name": "Specific off-the-shelf part name",
      "category": "Category",
      "standard_spec": "Exact real-world standard size/spec",
      "qty_for_one": "1",
      "est_proto_cost": 6.50,
      "mating_note": "Where/how it fits the 3D-printed parts",
      "local_hint": "Exact local store & aisle (e.g. Home Depot plumbing aisle)",
      "search_query": "clean search terms for Home Depot / Amazon / McMaster"
    }
  ],
  "assembly_steps": [
    {"title": "Short step title", "instructions": "Clear hands-on step", "parts_used": "Part A, Part B"}
  ],
  "bench_tests": [
    {"name": "Test name", "procedure": "Exact bench test steps", "pass_criteria": "Measurable pass/fail threshold"}
  ]
}"""


def enhance_kit_with_ai(project) -> tuple[bool, str]:
    """Use SpecForge's configured LLM provider to tailor the Prototype Build Kit."""
    kit = get_or_create_kit(project)
    provider = get_provider()
    if getattr(provider, "name", "") == "mock":
        return (
            False,
            "AI enhancement requires a live LLM API key (currently using offline mock provider). "
            "Your deterministic CAD-synced Prototype Kit is ready to use.",
        )

    cad_params = mcad.get_latest_params(project) or mcad.default_params_from_project(project)
    mating = mcad.get_mating_specs(cad_params)
    existing_make = [i.name for i in kit.items.filter(kind=PrototypeKitItem.Kind.MAKE_3D_PRINT)]
    existing_buy = [f"{i.name} ({i.standard_spec})" for i in kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF)]

    spec_excerpt = _gather_spec_text(project)[:2500]
    safety_brief = build_safety_prompt_block(project, extra_text=spec_excerpt, mode="spec")
    user_prompt = (
        f"PRODUCT: {project.title} ({project.product_type})\n"
        f"{safety_brief}\n\n"
        f"IDEA: {project.idea}\n"
        f"CAD MATING SPECS: {mating}\n"
        f"3D-PRINTED PARTS: {existing_make}\n"
        f"EXISTING BUY PARTS: {existing_buy}\n"
        f"SPEC EXCERPT:\n{spec_excerpt}\n\n"
        "Suggest up to 3 high-value additional off-the-shelf items (skip duplicates already in EXISTING BUY PARTS), "
        "plus 5-7 product-specific DIY assembly steps and 4-5 measurable bench tests."
    )

    try:
        raw = provider.complete(system=AI_ENHANCE_SYSTEM, user=user_prompt, max_tokens=2200)
        data = _extract_json(raw)
        if not isinstance(data, dict):
            return False, "AI returned an unreadable response; kept your existing Prototype Kit."
    except Exception as exc:
        return False, f"AI enhancement could not complete ({exc}); kept your existing Prototype Kit."

    is_elec = project.product_type in ("electronic", "hybrid")
    existing_lower = {i.name.lower() for i in kit.items.all()}
    next_order = kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF).count() + 1

    added = 0
    for row in (data.get("extra_buy_items") or [])[:4]:
        name = str(row.get("name") or "").strip()[:200]
        if not name or name.lower() in existing_lower:
            continue
        try:
            cost = Decimal(str(row.get("est_proto_cost", 5.00))).quantize(Decimal("0.01"))
        except Exception:
            cost = Decimal("5.00")
        q = str(row.get("search_query") or name)
        PrototypeKitItem.objects.create(
            kit=kit,
            kind=PrototypeKitItem.Kind.BUY_OFF_SHELF,
            order=next_order,
            name=name,
            category=str(row.get("category") or "AI Recommended")[:80],
            standard_spec=str(row.get("standard_spec") or "")[:250],
            qty_for_one=str(row.get("qty_for_one") or "1")[:60],
            est_proto_cost=max(Decimal("0.00"), cost),
            mating_note=str(row.get("mating_note") or "")[:300],
            local_hint=str(row.get("local_hint") or "Local hardware store or online")[:250],
            buy_links=build_supplier_links(q, include_electronics=is_elec),
        )
        existing_lower.add(name.lower())
        next_order += 1
        added += 1

    ai_steps = data.get("assembly_steps") or []
    if ai_steps:
        kit.assembly_steps.all().delete()
        for idx, s in enumerate(ai_steps[:10], start=1):
            PrototypeAssemblyStep.objects.create(
                kit=kit,
                order=idx,
                title=str(s.get("title") or f"Step {idx}")[:200],
                instructions=str(s.get("instructions") or ""),
                parts_used=str(s.get("parts_used") or "")[:300],
            )

    ai_tests = data.get("bench_tests") or []
    if ai_tests:
        kit.bench_tests.all().delete()
        for idx, t in enumerate(ai_tests[:8], start=1):
            PrototypeBenchTest.objects.create(
                kit=kit,
                order=idx,
                name=str(t.get("name") or f"Bench Test {idx}")[:200],
                procedure=str(t.get("procedure") or ""),
                pass_criteria=str(t.get("pass_criteria") or "")[:300],
            )

    if data.get("summary"):
        kit.summary = str(data["summary"])[:600]
    kit.ai_enhanced = True
    kit.save()
    return True, f"Prototype Kit enhanced with AI (+{added} tailored buy items, updated assembly & bench tests)."


# ---------------------------------------------------------------------------
# Stats & Export Renderers (CSV + ZIP Bundle TXT files)
# ---------------------------------------------------------------------------
def get_kit_stats(kit: PrototypeKit) -> dict[str, Any]:
    make_qs = list(kit.items.filter(kind=PrototypeKitItem.Kind.MAKE_3D_PRINT))
    buy_qs = list(kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF))
    steps = list(kit.assembly_steps.all())
    tests = list(kit.bench_tests.all())

    est_total = sum((i.est_proto_cost for i in make_qs + buy_qs), Decimal("0.00"))
    return {
        "print_done": sum(1 for i in make_qs if i.is_acquired),
        "print_total": len(make_qs),
        "buy_done": sum(1 for i in buy_qs if i.is_acquired),
        "buy_total": len(buy_qs),
        "est_total_cost": est_total.quantize(Decimal("0.01")),
        "steps_done": sum(1 for s in steps if s.is_done),
        "steps_total": len(steps),
        "tests_passed": sum(1 for t in tests if t.status == PrototypeBenchTest.Status.PASS),
        "tests_failed": sum(1 for t in tests if t.status == PrototypeBenchTest.Status.FAIL),
        "tests_total": len(tests),
    }


def render_shopping_list_csv(kit: PrototypeKit) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Type", "Status", "Part Name", "Category", "Standard Spec",
        "Qty (1-Unit Proto)", "Est. Cost (USD)", "CAD Mating Note",
        "Local Store / Aisle Hint", "Primary Buy Link",
    ])
    for item in kit.items.all():
        primary_url = item.buy_links[0]["url"] if item.buy_links else ""
        status = "Printed" if (item.kind == PrototypeKitItem.Kind.MAKE_3D_PRINT and item.is_acquired) else (
            "Bought" if item.is_acquired else "Needed"
        )
        writer.writerow([
            item.get_kind_display(),
            status,
            item.name,
            item.category,
            item.standard_spec,
            item.qty_for_one,
            f"{item.est_proto_cost:.2f}",
            item.mating_note,
            item.local_hint,
            primary_url,
        ])
    return buf.getvalue()


def render_shopping_list_txt(project) -> str:
    kit = get_or_create_kit(project)
    stats = get_kit_stats(kit)
    lines = [
        f"SpecForge Prototype Build Kit — Shopping & Print List ({project.title})",
        "=" * 72,
        f"Estimated 1-Unit Working Prototype Cost: ${stats['est_total_cost']:.2f} USD",
        "",
        "1. PARTS TO 3D PRINT (MAKE)",
        "-" * 72,
    ]
    for item in kit.items.filter(kind=PrototypeKitItem.Kind.MAKE_3D_PRINT):
        lines.append(f"[{'x' if item.is_acquired else ' '}] {item.name} (Qty: {item.qty_for_one})")
        if item.stl_part_key:
            lines.append(f"    STL File:  parts/{item.stl_part_key}.stl")
        lines.append(f"    Material:  {item.print_material}  |  Time: {item.est_print_time or 'N/A'}")
        lines.append(f"    Settings:  {item.print_settings}")
        if item.mating_note:
            lines.append(f"    Notes:     {item.mating_note}")
        lines.append("")

    lines.extend([
        "2. OFF-THE-SHELF PARTS TO BUY LOCALLY / ONLINE (BUY)",
        "-" * 72,
    ])
    for item in kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF):
        lines.append(f"[{'x' if item.is_acquired else ' '}] {item.name} — Qty: {item.qty_for_one} — Est. ${item.est_proto_cost:.2f}")
        lines.append(f"    Spec:      {item.standard_spec}")
        if item.mating_note:
            lines.append(f"    Fits:      {item.mating_note}")
        if item.local_hint:
            lines.append(f"    Local:     {item.local_hint}")
        for lnk in (item.buy_links or []):
            lines.append(f"    {lnk['label']}: {lnk['url']}")
        lines.append("")

    return "\n".join(lines)


def render_assembly_guide_txt(project) -> str:
    kit = get_or_create_kit(project)
    lines = [
        f"SpecForge DIY Prototype Assembly & Bench Test Guide — {project.title}",
        "=" * 72,
        "",
        "STEP-BY-STEP DIY ASSEMBLY",
        "-" * 72,
    ]
    for step in kit.assembly_steps.all():
        lines.append(f"{step.order}. [{'x' if step.is_done else ' '}] {step.title}")
        if step.parts_used:
            lines.append(f"   Parts: {step.parts_used}")
        lines.append(f"   {step.instructions}")
        lines.append("")

    lines.extend([
        "PROTOTYPE BENCH TEST CHECKLIST (PASS / FAIL)",
        "-" * 72,
    ])
    for t in kit.bench_tests.all():
        lines.append(f"{t.order}. [{t.status.upper()}] {t.name}")
        lines.append(f"   Procedure:     {t.procedure}")
        lines.append(f"   Pass Criteria: {t.pass_criteria}")
        if t.notes:            lines.append(f"   Notes:         {t.notes}")
        lines.append("")

    return "\n".join(lines)
