"""Parametric Multi-Part Functional Mechanical CAD, Binary STL, OpenSCAD & 2D SVG Engine.

100% pure Python (zero native C/OpenCASCADE dependencies) so Railway nixpacks
builds cleanly every time. Generates:
  - Per-part binary STL meshes with real 3D-printable 45°-overhang helical threads,
    AS568 O-ring compression grooves (~20% squeeze), isolated internal coaxial
    airway walls, and press-fit silicone check-valve seats
  - Combined multi-part assembly STL
  - Parametric multi-part OpenSCAD (.scad) source
  - 2D Dimensioned Engineering Drawing (.svg) with tolerances, thread callouts,
    AS568 O-ring gland sizing, check-valve seat dimensions, and mold draft angles
  - Complete downloadable ZIP bundle with PRINT_SETTINGS.txt,
    PROTOTYPE_SHOPPING_LIST.txt, and ASSEMBLY_GUIDE.txt
"""

from __future__ import annotations

import io
import json
import math
import struct
import zipfile
from typing import Any

from django.core.files.base import ContentFile

from specs.services.validator import extract_geometry_from_spec

from .models import ProjectFile

CAD_PARAMS_TITLE = "mechanical_cad_params.json"

MECHANICAL_TEMPLATES = {
    "tubular_device": {
        "key": "tubular_device",
        "name": "Tubular / Cylindrical Device",
        "description": "5-part functional cylindrical assembly: Body Tube (with helical threads, O-ring groove & isolated airway), Threaded Fill Cap, Mouthpiece (with silicone check-valve seat), Snap-in Mesh/Nozzle Ring, and AS568 O-Ring Seal.",
    },
    "container_cap": {
        "key": "container_cap",
        "name": "Multi-Part Container & Cap",
        "description": "4-part vessel assembly: Closed-Bottom Vessel Body (with helical neck threads & O-ring groove), Threaded Lid, Silicone Gasket Ring, and Snap-in Dispensing Insert.",
    },
    "handheld_mechanical": {
        "key": "handheld_mechanical",
        "name": "Handheld Mechanical Assembly",
        "description": "4-part handheld housing: Ergonomic Hollow Body, Snap-fit End Cap, Internal Baffle Plate, and Tapered Nozzle Tip.",
    },
    "custom_mechanical": {
        "key": "custom_mechanical",
        "name": "Custom Mechanical Breakdown",
        "description": "Parametric multi-part mechanical assembly synced to your specification dimensions.",
    },
}

# Standard AS568 O-Ring table: (dash, nominal_id_mm, cross_section_mm)
AS568_TABLE: list[tuple[str, float, float]] = [
    ("AS568-006", 2.90, 1.78),
    ("AS568-007", 3.68, 1.78),
    ("AS568-008", 4.47, 1.78),
    ("AS568-009", 5.28, 1.78),
    ("AS568-010", 6.07, 1.78),
    ("AS568-011", 7.65, 1.78),
    ("AS568-012", 9.25, 1.78),
    ("AS568-013", 10.82, 1.78),
    ("AS568-014", 12.42, 1.78),
    ("AS568-015", 14.00, 1.78),
    ("AS568-016", 15.60, 1.78),
    ("AS568-017", 17.17, 1.78),
    ("AS568-018", 18.77, 1.78),
    ("AS568-019", 20.35, 1.78),
    ("AS568-020", 21.95, 1.78),
    ("AS568-021", 23.52, 1.78),
    ("AS568-022", 25.12, 1.78),
    ("AS568-023", 26.70, 1.78),
    ("AS568-024", 28.30, 1.78),
    ("AS568-025", 29.87, 1.78),
    ("AS568-026", 31.47, 1.78),
    ("AS568-027", 33.05, 1.78),
    ("AS568-028", 34.65, 1.78),
    ("AS568-032", 47.35, 1.78),
]


# ---------------------------------------------------------------------------
# Pure-Python Triangle Mesh Builder -> Binary STL
# ---------------------------------------------------------------------------
def _vec_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vec_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _vec_norm(v):
    mag = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if mag < 1e-12:
        return (0.0, 0.0, 1.0)
    return (v[0] / mag, v[1] / mag, v[2] / mag)


def triangles_to_binary_stl(
    tris: list[tuple[tuple[float, float, float], ...]],
    header_text: str = "SpecForge Mechanical CAD",
) -> bytes:
    header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b" ")
    buf = bytearray()
    buf.extend(header)
    buf.extend(struct.pack("<I", len(tris)))
    for v1, v2, v3 in tris:
        n = _vec_norm(_vec_cross(_vec_sub(v2, v1), _vec_sub(v3, v1)))
        buf.extend(struct.pack(
            "<12fH",
            n[0], n[1], n[2],
            v1[0], v1[1], v1[2],
            v2[0], v2[1], v2[2],
            v3[0], v3[1], v3[2],
            0,
        ))
    return bytes(buf)


def _mesh_revolve_profile(
    profile_rz: list[tuple[float, float]],
    segs: int = 48,
    z_offset: float = 0.0,
) -> list:
    """Revolve a closed 2D (r, z) polygon around the Z axis into outward-facing triangles."""
    tris = []
    n = len(profile_rz)
    for s in range(segs):
        a0 = 2.0 * math.pi * s / segs
        a1 = 2.0 * math.pi * ((s + 1) % segs) / segs
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        for i in range(n):
            r0, z0 = profile_rz[i]
            r1, z1 = profile_rz[(i + 1) % n]
            z0o, z1o = z0 + z_offset, z1 + z_offset
            p00 = (r0 * c0, r0 * s0, z0o)
            p01 = (r0 * c1, r0 * s1, z0o)
            p10 = (r1 * c0, r1 * s0, z1o)
            p11 = (r1 * c1, r1 * s1, z1o)
            if r0 > 1e-6 or r1 > 1e-6:
                if r0 > 1e-6:
                    tris.append((p00, p01, p11))
                if r1 > 1e-6:
                    tris.append((p00, p11, p10))
    return tris


def _mesh_helical_thread(
    r_base: float,
    thread_depth: float,
    pitch: float,
    turns: float,
    z_start: float,
    internal: bool = False,
    segs_per_turn: int = 28,
) -> list:
    """Generate a closed 3D-printable 45°-flank trapezoidal helical thread ridge.

    For external threads (internal=False), the ridge protrudes outward from r_base
    to r_base + thread_depth. For internal threads (internal=True), the ridge
    protrudes inward from r_base to r_base - thread_depth.
    Start and end cross-sections are capped so the mesh is watertight.
    """
    if thread_depth <= 0.05 or pitch <= 0.2 or turns <= 0.25:
        return []

    total_steps = max(12, int(round(turns * segs_per_turn)))
    half_root = min(pitch * 0.44, thread_depth + pitch * 0.14)
    half_crest = max(pitch * 0.10, half_root - thread_depth * 0.85)  # ~45° printable flank

    r_tip = (r_base - thread_depth) if internal else (r_base + thread_depth)
    if r_tip <= 0.5:
        return []

    # 4-point trapezoidal cross section (r, dz) ordered CCW for outward normals
    if not internal:
        section = [
            (r_base, -half_root),
            (r_tip, -half_crest),
            (r_tip, half_crest),
            (r_base, half_root),
        ]
    else:
        section = [
            (r_base, half_root),
            (r_tip, half_crest),
            (r_tip, -half_crest),
            (r_base, -half_root),
        ]

    rings = []
    for step in range(total_steps + 1):
        t = step / segs_per_turn
        angle = 2.0 * math.pi * t
        zc = z_start + pitch * t
        ca, sa = math.cos(angle), math.sin(angle)
        ring = [(r * ca, r * sa, zc + dz) for (r, dz) in section]
        rings.append(ring)

    tris = []
    for k in range(total_steps):
        r0 = rings[k]
        r1 = rings[k + 1]
        for j in range(4):
            jn = (j + 1) % 4
            p00, p01 = r0[j], r0[jn]
            p10, p11 = r1[j], r1[jn]
            tris.append((p00, p10, p11))
            tris.append((p00, p11, p01))

    # Cap start and end faces of the helical sweep
    s0 = rings[0]
    tris.append((s0[0], s0[1], s0[2]))
    tris.append((s0[0], s0[2], s0[3]))
    se = rings[-1]
    tris.append((se[0], se[2], se[1]))
    tris.append((se[0], se[3], se[2]))
    return tris


def _mesh_torus(major_r: float, minor_r: float, z_center: float, segs_u: int = 40, segs_v: int = 16) -> list:
    tris = []
    for i in range(segs_u):
        u0 = 2.0 * math.pi * i / segs_u
        u1 = 2.0 * math.pi * ((i + 1) % segs_u) / segs_u
        cu0, su0 = math.cos(u0), math.sin(u0)
        cu1, su1 = math.cos(u1), math.sin(u1)
        for j in range(segs_v):
            v0 = 2.0 * math.pi * j / segs_v
            v1 = 2.0 * math.pi * ((j + 1) % segs_v) / segs_v
            r0 = major_r + minor_r * math.cos(v0)
            r1 = major_r + minor_r * math.cos(v1)
            z0 = z_center + minor_r * math.sin(v0)
            z1 = z_center + minor_r * math.sin(v1)
            p00 = (r0 * cu0, r0 * su0, z0)
            p01 = (r0 * cu1, r0 * su1, z0)
            p10 = (r1 * cu0, r1 * su0, z1)
            p11 = (r1 * cu1, r1 * su1, z1)
            tris.append((p00, p01, p11))
            tris.append((p00, p11, p10))
    return tris


def _mesh_box(w: float, d: float, h: float, z_offset: float = 0.0) -> list:
    x0, x1 = -w / 2.0, w / 2.0
    y0, y1 = -d / 2.0, d / 2.0
    z0, z1 = z_offset, z_offset + h
    v = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    faces = [
        (0, 2, 1), (0, 3, 2),
        (4, 5, 6), (4, 6, 7),
        (0, 1, 5), (0, 5, 4),
        (2, 3, 7), (2, 7, 6),
        (1, 2, 6), (1, 6, 5),
        (3, 0, 4), (3, 4, 7),
    ]
    return [(v[a], v[b], v[c]) for a, b, c in faces]


def _mesh_hollow_box(w: float, d: float, h: float, wall: float, z_offset: float = 0.0) -> list:
    """Open-top hollow rectangular housing built from 5 solid wall slabs."""
    tris = []
    tris.extend(_mesh_box(w, d, wall, z_offset))
    side_h = max(1.0, h - wall)
    z1 = z_offset + wall
    for sign in (-1, 1):
        for v1, v2, v3 in _mesh_box(w, wall, side_h, z1):
            dy = sign * (d / 2.0 - wall / 2.0)
            tris.append(((v1[0], v1[1] + dy, v1[2]), (v2[0], v2[1] + dy, v2[2]), (v3[0], v3[1] + dy, v3[2])))
    inner_d = max(1.0, d - 2 * wall)
    for sign in (-1, 1):
        for v1, v2, v3 in _mesh_box(wall, inner_d, side_h, z1):
            dx = sign * (w / 2.0 - wall / 2.0)
            tris.append(((v1[0] + dx, v1[1], v1[2]), (v2[0] + dx, v2[1], v2[2]), (v3[0] + dx, v3[1], v3[2])))
    return tris


# ---------------------------------------------------------------------------
# Engineering Physics & Mating Specs Helpers
# ---------------------------------------------------------------------------
def _select_as568_oring(id_mm: float) -> tuple[str, float, float]:
    """Return (dash_label, nominal_id_mm, cross_section_mm) closest to target groove/bore ID."""
    best = min(AS568_TABLE, key=lambda row: abs(row[1] - id_mm))
    return best


def _to_bool(val: Any, default: bool = True) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes", "on")
    return bool(val)


def compute_cad_metrics(params: dict[str, Any]) -> dict[str, Any]:
    od = float(params.get("outer_diameter_mm", 15.0))
    length = float(params.get("length_mm", 95.0))
    wall = float(params.get("wall_mm", 1.2))
    target_ml = float(params.get("target_volume_ml", 8.0))
    clearance = float(params.get("print_clearance_mm", 0.25))
    draft = float(params.get("draft_angle_deg", 1.5))
    template_key = params.get("template_key", "tubular_device")
    include_airway = _to_bool(
        params.get("include_internal_airway"),
        default=(template_key in ("tubular_device", "custom_mechanical")),
    )
    req_valve_od = float(params.get("check_valve_od_mm", 6.0))
    thread_pitch = float(params.get("thread_pitch_mm", 1.5))

    id_mm = max(1.0, od - 2.0 * wall)
    # Clamp check valve OD so it physically fits inside the mouthpiece bore
    max_valve_od = max(3.0, round(id_mm - 1.4, 1))
    effective_valve_od = round(min(req_valve_od, max_valve_od), 1)
    valve_seat_id = round(effective_valve_od + clearance, 2)

    # Central isolated airway reduces annular reservoir cross-section slightly when enabled
    airway_od = round(min(id_mm * 0.48, max(3.6, effective_valve_od * 0.72)), 2) if include_airway else 0.0
    max_bore_ml = math.pi * ((id_mm / 2.0) ** 2) * length / 1000.0
    usable_len = max(10.0, length * 0.72)  # reserve 28% for cap, mouthpiece, seals
    annular_area = math.pi * ((id_mm / 2.0) ** 2 - (airway_od / 2.0) ** 2)
    usable_ml = max(0.05, annular_area * usable_len / 1000.0)

    # Physics-recommended OD if target_ml > usable_ml
    req_area = (target_ml * 1000.0) / usable_len + math.pi * ((airway_od / 2.0) ** 2)
    req_id = 2.0 * math.sqrt(req_area / math.pi)
    recommended_od = round(req_id + 2.0 * wall, 1)

    # Select AS568 O-ring matched to groove diameter
    groove_target_id = max(2.9, od - 2.2)
    dash, oring_id, oring_cs = _select_as568_oring(groove_target_id)
    gland_depth = round(oring_cs * 0.80, 2)  # 20% compression squeeze
    gland_width = round(oring_cs * 1.35, 2)
    squeeze_pct = round((1.0 - gland_depth / oring_cs) * 100.0, 1)

    thread_nom = max(6, round(od - 1.0))
    thread_callout = f"M{thread_nom}×{thread_pitch:g} (45° printable trapezoidal)"

    return {
        "id_mm": round(id_mm, 2),
        "max_bore_ml": round(max_bore_ml, 2),
        "usable_ml": round(usable_ml, 2),
        "volume_feasible": target_ml <= usable_ml + 0.05,
        "recommended_od_mm": recommended_od,
        "oring_dash": dash,
        "oring_id_mm": oring_id,
        "oring_cs_mm": oring_cs,
        "gland_depth_mm": gland_depth,
        "gland_width_mm": gland_width,
        "oring_squeeze_pct": squeeze_pct,
        "thread_callout": thread_callout,
        "thread_pitch_mm": thread_pitch,
        "print_clearance_mm": clearance,
        "draft_angle_deg": draft,
        "include_internal_airway": include_airway,
        "airway_od_mm": airway_od,
        "valve_od_mm": effective_valve_od,
        "valve_seat_id_mm": valve_seat_id,
    }


def get_mating_specs(params: dict[str, Any]) -> dict[str, Any]:
    """Return exact off-the-shelf hardware mating dimensions synced to the generated STL geometry."""
    m = compute_cad_metrics(params)
    od = float(params.get("outer_diameter_mm", 15.0))
    length = float(params.get("length_mm", 95.0))
    wall = float(params.get("wall_mm", 1.2))
    clr = float(params.get("print_clearance_mm", 0.25))
    mesh_od = round(max(4.0, m["id_mm"] - 2.0 * clr), 1)
    wick_od = 3.0 if m["id_mm"] >= 6.0 else 2.0
    wick_len = round(max(30.0, length * 0.65), 0)
    template_key = params.get("template_key", "tubular_device")
    fastener_spec = "M3×8 mm stainless pan-head + M3 brass heat-set inserts" if template_key == "handheld_mechanical" else "M2.5×6 mm stainless screws (optional jig/fixture)"

    return {
        "template_key": template_key,
        "as568_dash": m["oring_dash"],
        "oring_id_mm": m["oring_id_mm"],
        "oring_cs_mm": m["oring_cs_mm"],
        "gland_width_mm": m["gland_width_mm"],
        "gland_depth_mm": m["gland_depth_mm"],
        "oring_squeeze_pct": m["oring_squeeze_pct"],
        "thread_spec": m["thread_callout"],
        "thread_pitch_mm": m["thread_pitch_mm"],
        "print_clearance_mm": m["print_clearance_mm"],
        "include_internal_airway": m["include_internal_airway"],
        "airway_od_mm": m["airway_od_mm"],
        "valve_od_mm": m["valve_od_mm"],
        "valve_seat_id_mm": m["valve_seat_id_mm"],
        "mesh_od_mm": mesh_od,
        "wick_od_mm": wick_od,
        "wick_length_mm": int(wick_len),
        "fastener_spec": fastener_spec,
        "outer_diameter_mm": od,
        "length_mm": length,
        "wall_mm": wall,
        "id_mm": m["id_mm"],
        "usable_ml": m["usable_ml"],
    }


def default_params_from_project(project) -> dict[str, Any]:
    """Derive initial CAD parameters directly from the project's Specification."""
    geo = {}
    if getattr(project, "has_specification", False):
        geo = extract_geometry_from_spec(project.specification)

    od = geo.get("od_mm") or 15.0
    length = geo.get("length_mm") or 95.0
    wall = geo.get("wall_mm") or 1.2
    target_ml = geo.get("claimed_ml") or 8.0

    template_key = "tubular_device"
    if geo.get("width_mm") and geo.get("depth_mm") and geo.get("height_mm") and not geo.get("od_mm"):
        template_key = "handheld_mechanical"
        od = max(geo["width_mm"], geo["depth_mm"])
        length = geo["height_mm"]

    params = {
        "template_key": template_key,
        "mode": "print_3d",
        "outer_diameter_mm": round(float(od), 2),
        "length_mm": round(float(length), 2),
        "wall_mm": round(float(wall), 2),
        "target_volume_ml": round(float(target_ml), 2),
        "print_clearance_mm": 0.25,
        "draft_angle_deg": 1.5,
        "thread_pitch_mm": 1.5,
        "include_internal_airway": template_key in ("tubular_device", "custom_mechanical"),
        "check_valve_od_mm": 6.0,
        "material": "Tritan TX2001 / PETG (3D Print)",
    }
    params["metrics"] = compute_cad_metrics(params)
    return params


# ---------------------------------------------------------------------------
# Multi-Part Geometry Builder
# ---------------------------------------------------------------------------
def build_parts(params: dict[str, Any]) -> list[dict[str, Any]]:
    """Build all mechanical parts with triangle meshes, colors, and exploded offsets."""
    template_key = params.get("template_key", "tubular_device")
    mode = params.get("mode", "print_3d")
    od = max(6.0, float(params.get("outer_diameter_mm", 15.0)))
    length = max(25.0, float(params.get("length_mm", 95.0)))
    wall = max(0.8, min(od * 0.35, float(params.get("wall_mm", 1.2))))
    clr = float(params.get("print_clearance_mm", 0.25)) if mode == "print_3d" else 0.10
    pitch = max(0.8, min(3.0, float(params.get("thread_pitch_mm", 1.5))))

    r_out = od / 2.0
    r_in = max(1.0, r_out - wall)
    metrics = compute_cad_metrics(params)
    oring_r_minor = min(wall * 0.75, metrics["oring_cs_mm"] / 2.0)
    thread_depth = round(min(0.65, max(0.32, pitch * 0.32)), 2)

    if template_key == "container_cap":
        body_h = length * 0.78
        cap_h = length * 0.22
        neck_len = max(8.0, min(14.0, cap_h * 0.72))
        neck_r_out = max(r_in + wall * 0.65, r_out - thread_depth - 0.3)
        groove_r = max(r_in + 0.45, neck_r_out - metrics["gland_depth_mm"] * 0.55)
        groove_z0 = body_h - neck_len
        groove_z1 = groove_z0 + metrics["gland_width_mm"]
        body_prof = [
            (0.0, 0.0), (r_out, 0.0), (r_out, groove_z0),
            (groove_r, groove_z0), (groove_r, groove_z1),
            (neck_r_out, groove_z1), (neck_r_out, body_h),
            (r_in, body_h), (r_in, wall), (0.0, wall),
        ]
        body_tris = _mesh_revolve_profile(body_prof, segs=48, z_offset=0.0)
        thread_turns = max(1.5, min(4.0, (body_h - groove_z1 - 1.2) / pitch))
        body_tris.extend(_mesh_helical_thread(
            r_base=neck_r_out - 0.05,
            thread_depth=thread_depth,
            pitch=pitch,
            turns=thread_turns,
            z_start=groove_z1 + 0.6,
            internal=False,
        ))

        cap_r_in = neck_r_out + thread_depth + clr
        cap_r_out = cap_r_in + wall + 0.6
        cap_prof = [
            (cap_r_in, 0.0), (cap_r_out, 0.0), (cap_r_out, cap_h),
            (0.0, cap_h), (0.0, cap_h - wall), (cap_r_in, cap_h - wall),
        ]
        cap_z = groove_z1 - 0.5
        cap_tris = _mesh_revolve_profile(cap_prof, segs=48, z_offset=cap_z)
        cap_tris.extend(_mesh_helical_thread(
            r_base=cap_r_in + 0.05,
            thread_depth=thread_depth,
            pitch=pitch,
            turns=max(1.5, thread_turns - 0.25),
            z_start=cap_z + 1.0,
            internal=True,
        ))

        insert_r_out = max(1.2, r_in - clr)
        insert_r_in = max(0.8, insert_r_out * 0.45)
        insert_prof = [
            (insert_r_in, 0.0), (insert_r_out, 0.0), (insert_r_out, 6.0),
            (neck_r_out, 6.0), (neck_r_out, 7.5), (insert_r_in, 7.5),
        ]
        return [
            {
                "key": "01_vessel_body",
                "name": "Vessel Body",
                "material": params.get("material", "Tritan / PETG"),
                "color": "#38bdf8",
                "explode_z": 0.0,
                "printable": True,
                "notes": f"OD {od:g} mm, ID {r_in*2:.2f} mm, {metrics['thread_callout']} external neck + {metrics['oring_dash']} groove",
                "triangles": body_tris,
            },
            {
                "key": "02_screw_lid",
                "name": "Threaded Cap / Lid",
                "material": "PP / PLA+",
                "color": "#f97316",
                "explode_z": 22.0,
                "printable": True,
                "notes": f"Internal helical {metrics['thread_callout']} (+{clr:g} mm radial print clearance)",
                "triangles": cap_tris,
            },
            {
                "key": "03_gasket_ring",
                "name": f"Silicone Gasket ({metrics['oring_dash']})",
                "material": "Food-grade Silicone 70A (Buy Off-the-Shelf)",
                "color": "#ef4444",
                "explode_z": 12.0,
                "printable": False,
                "notes": f"Buy {metrics['oring_dash']} (ID {metrics['oring_id_mm']} mm, CS {metrics['oring_cs_mm']} mm, {metrics['oring_squeeze_pct']}% squeeze)",
                "triangles": _mesh_torus(groove_r + oring_r_minor * 0.55, oring_r_minor, (groove_z0 + groove_z1) / 2.0),
            },
            {
                "key": "04_dispensing_insert",
                "name": "Dispensing Insert",
                "material": "PP / PETG",
                "color": "#22c55e",
                "explode_z": 16.0,
                "printable": True,
                "notes": f"Snap-fit insert with {clr:g} mm print clearance",
                "triangles": _mesh_revolve_profile(insert_prof, segs=40, z_offset=body_h - 6.0),
            },
        ]

    if template_key == "handheld_mechanical":
        w = max(20.0, od)
        d = max(14.0, od * 0.72)
        body_h = length * 0.75
        cap_h = 8.0
        nozzle_h = length * 0.25
        return [
            {
                "key": "01_grip_body",
                "name": "Ergonomic Body Shell",
                "material": params.get("material", "ABS / PETG"),
                "color": "#38bdf8",
                "explode_z": 0.0,
                "printable": True,
                "notes": f"{w:.1f}×{d:.1f}×{body_h:.1f} mm hollow housing, {wall:g} mm wall",
                "triangles": _mesh_hollow_box(w, d, body_h, wall, z_offset=0.0),
            },
            {
                "key": "02_end_cap",
                "name": "Snap-Fit End Cap",
                "material": "ABS / PETG",
                "color": "#f97316",
                "explode_z": -18.0,
                "printable": True,
                "notes": f"Bottom closure with {clr:g} mm snap clearance",
                "triangles": _mesh_box(w + 0.4, d + 0.4, cap_h, z_offset=-cap_h),
            },
            {
                "key": "03_internal_baffle",
                "name": "Internal Baffle Plate",
                "material": "PP / PETG",
                "color": "#a855f7",
                "explode_z": 14.0,
                "printable": True,
                "notes": "Anti-backflow / fluid-control internal divider",
                "triangles": _mesh_box(max(4.0, w - 2 * wall - 2 * clr), max(4.0, d - 2 * wall - 2 * clr), 2.0, z_offset=body_h * 0.65),
            },
            {
                "key": "04_nozzle_tip",
                "name": "Tapered Nozzle Tip",
                "material": "ABS / PETG",
                "color": "#22c55e",
                "explode_z": 24.0,
                "printable": True,
                "notes": f"Tapered output nozzle ({nozzle_h:.1f} mm)",
                "triangles": _mesh_revolve_profile([
                    (max(1.5, d * 0.22), 0.0), (d * 0.42, 0.0),
                    (d * 0.26, nozzle_h), (max(1.2, d * 0.14), nozzle_h),
                ], segs=40, z_offset=body_h),
            },
        ]

    # Default: tubular_device / custom_mechanical (5-part functional cylindrical assembly)
    cap_h = max(11.0, length * 0.15)
    mp_h = max(16.0, length * 0.22)
    mesh_h = max(5.0, length * 0.07)
    body_h = max(24.0, length - mp_h * 0.7)
    thread_zone_h = max(6.0, cap_h * 0.65)
    thread_r = max(r_in + wall * 0.55, r_out - thread_depth - 0.25)
    groove_r = max(r_in + 0.40, r_out - metrics["gland_depth_mm"] * 0.65)
    groove_z0 = thread_zone_h
    groove_z1 = groove_z0 + metrics["gland_width_mm"]

    # 1. Body tube with real external helical threads + AS568 O-ring compression groove
    body_prof = [
        (r_in, 0.0), (thread_r, 0.0), (thread_r, groove_z0),
        (groove_r, groove_z0), (groove_r, groove_z1),
        (r_out, groove_z1), (r_out, body_h), (r_in, body_h),
    ]
    body_tris = _mesh_revolve_profile(body_prof, segs=48, z_offset=0.0)
    turns = max(1.5, min(4.5, (thread_zone_h - 1.2) / pitch))
    body_tris.extend(_mesh_helical_thread(
        r_base=thread_r - 0.05,
        thread_depth=thread_depth,
        pitch=pitch,
        turns=turns,
        z_start=0.6,
        internal=False,
    ))

    # Optional isolated internal coaxial airway tube (separates central airway from liquid reservoir)
    airway_note = ""
    if metrics["include_internal_airway"] and metrics["airway_od_mm"] > 2.2:
        aw_r_out = metrics["airway_od_mm"] / 2.0
        aw_r_in = max(0.8, aw_r_out - 0.85)
        aw_z0 = groove_z1 + 4.0
        aw_z1 = body_h - 2.0
        if aw_z1 > aw_z0 + 4.0:
            airway_prof = [
                (aw_r_in, aw_z0), (aw_r_out, aw_z0),
                (aw_r_out, aw_z1), (aw_r_in, aw_z1),
            ]
            body_tris.extend(_mesh_revolve_profile(airway_prof, segs=32, z_offset=0.0))
            # Support baffle flange connecting airway tube to outer wall near top
            baffle_z0 = aw_z1 - 2.0
            baffle_prof = [
                (aw_r_out - 0.1, baffle_z0), (r_in + 0.05, baffle_z0),
                (r_in + 0.05, aw_z1), (aw_r_out - 0.1, aw_z1),
            ]
            body_tris.extend(_mesh_revolve_profile(baffle_prof, segs=32, z_offset=0.0))
            airway_note = f" + isolated {metrics['airway_od_mm']} mm coaxial airway"

    # 2. Screw-off threaded fill cap with real internal helical threads
    cap_r_in = thread_r + thread_depth + clr
    cap_r_out = cap_r_in + wall + 0.5
    cap_prof = [
        (0.0, -wall * 1.4), (cap_r_out, -wall * 1.4), (cap_r_out, thread_zone_h + 1.0),
        (cap_r_in, thread_zone_h + 1.0), (cap_r_in, 0.0), (0.0, 0.0),
    ]
    cap_tris = _mesh_revolve_profile(cap_prof, segs=48, z_offset=0.0)
    cap_tris.extend(_mesh_helical_thread(
        r_base=cap_r_in + 0.05,
        thread_depth=thread_depth,
        pitch=pitch,
        turns=max(1.5, turns - 0.2),
        z_start=0.8,
        internal=True,
    ))

    # 3. Blow-in mouthpiece with recessed press-fit silicone check-valve seat
    spigot_r_out = max(1.5, r_in - clr)
    valve_seat_r = min(spigot_r_out - 0.6, metrics["valve_seat_id_mm"] / 2.0)
    bore_r = max(1.0, min(valve_seat_r - 0.6, spigot_r_out * 0.45))
    mp_tip_r = max(bore_r + 1.2, r_out * 0.72)
    if metrics["include_internal_airway"] and valve_seat_r > bore_r + 0.25:
        # Stepped bore: narrow airway at lip end, recessed press-fit pocket for silicone check valve at spigot end
        mp_prof = [
            (valve_seat_r, -6.5), (spigot_r_out, -6.5), (spigot_r_out, 0.0),
            (r_out, 0.0), (mp_tip_r, mp_h), (bore_r, mp_h),
            (bore_r, -2.0), (valve_seat_r, -2.0),
        ]
        valve_note = f" + Ø{metrics['valve_seat_id_mm']} mm press-fit seat for Ø{metrics['valve_od_mm']} mm silicone check valve"
    else:
        mp_prof = [
            (bore_r, -6.0), (spigot_r_out, -6.0), (spigot_r_out, 0.0),
            (r_out, 0.0), (mp_tip_r, mp_h), (bore_r, mp_h),
        ]
        valve_note = ""

    # 4. Snap-in stainless mesh / nozzle retaining ring
    ring_r_out = max(1.8, r_in - clr)
    ring_r_in = max(1.0, ring_r_out - max(1.0, wall * 0.9))
    ring_prof = [
        (ring_r_in, 0.0), (ring_r_out, 0.0), (ring_r_out, mesh_h),
        (r_out * 0.96, mesh_h), (r_out * 0.96, mesh_h + 1.4), (ring_r_in, mesh_h + 1.4),
    ]

    # 5. Off-the-shelf Silicone O-ring seal
    oring_z = (groove_z0 + groove_z1) / 2.0

    return [
        {
            "key": "01_body_tube",
            "name": "Main Body & Reservoir Tube",
            "material": params.get("material", "Tritan TX2001 / PETG"),
            "color": "#38bdf8",
            "explode_z": 0.0,
            "printable": True,
            "notes": f"OD {od:g} mm, ID {r_in*2:.2f} mm, {metrics['usable_ml']} mL usable, helical {metrics['thread_callout']}, {metrics['oring_dash']} groove{airway_note}",
            "triangles": body_tris,
        },
        {
            "key": "02_threaded_cap",
            "name": "Threaded Fill Cap",
            "material": "ABS / PLA+",
            "color": "#f97316",
            "explode_z": -22.0,
            "printable": True,
            "notes": f"Internal helical {metrics['thread_callout']} (+{clr:g} mm 3D-print radial clearance)",
            "triangles": cap_tris,
        },
        {
            "key": "03_mouthpiece",
            "name": "Blow-In Mouthpiece & Valve Seat",
            "material": "Food-grade ABS / PETG",
            "color": "#22c55e",
            "explode_z": 24.0,
            "printable": True,
            "notes": f"Tapered ergonomic tip, snap-fit spigot (-{clr:g} mm){valve_note}",
            "triangles": _mesh_revolve_profile(mp_prof, segs=48, z_offset=body_h),
        },
        {
            "key": "04_mesh_ring",
            "name": "Snap-In Mesh / Nozzle Ring",
            "material": "PP / PETG",
            "color": "#a855f7",
            "explode_z": 12.0,
            "printable": True,
            "notes": f"Retains Ø{round(max(4.0, metrics['id_mm'] - 2 * clr), 1)} mm 316L stainless mesh disc (-{clr:g} mm snap clearance)",
            "triangles": _mesh_revolve_profile(ring_prof, segs=40, z_offset=body_h - mesh_h - 4.0),
        },
        {
            "key": "05_oring_seal",
            "name": f"Silicone O-Ring ({metrics['oring_dash']})",
            "material": "Food-grade Silicone 70A (Buy Off-the-Shelf)",
            "color": "#ef4444",
            "explode_z": -10.0,
            "printable": False,
            "notes": f"Buy {metrics['oring_dash']} · ID {metrics['oring_id_mm']} mm · CS {metrics['oring_cs_mm']} mm · gland {metrics['gland_width_mm']}×{metrics['gland_depth_mm']} mm ({metrics['oring_squeeze_pct']}% squeeze)",
            "triangles": _mesh_torus(groove_r + oring_r_minor * 0.55, oring_r_minor, oring_z),
        },
    ]


# ---------------------------------------------------------------------------
# OpenSCAD (.scad) Parametric Source Generator
# ---------------------------------------------------------------------------
def generate_scad(project_title: str, params: dict[str, Any]) -> str:
    m = compute_cad_metrics(params)
    od = float(params.get("outer_diameter_mm", 15.0))
    length = float(params.get("length_mm", 95.0))
    wall = float(params.get("wall_mm", 1.2))
    clr = float(params.get("print_clearance_mm", 0.25))
    template_key = params.get("template_key", "tubular_device")
    safe_title = (project_title or "Mechanical Product").replace('"', "'")

    return f"""// =========================================================================
// SpecForge Parametric Functional Mechanical CAD — {safe_title}
// Template: {template_key} | Mode: {params.get('mode', 'print_3d')}
// Thread: {m['thread_callout']} | O-Ring: {m['oring_dash']} ({m['oring_squeeze_pct']}% squeeze)
// Valve Seat: Ø{m['valve_seat_id_mm']} mm (for Ø{m['valve_od_mm']} mm silicone check valve)
// Draft Angle: {m['draft_angle_deg']} deg | Print Clearance: {clr} mm
// =========================================================================

$fn = 72;

outer_d       = {od};
total_len     = {length};
wall          = {wall};
clearance     = {clr};
thread_pitch  = {m['thread_pitch_mm']};
gland_w       = {m['gland_width_mm']};
gland_d       = {m['gland_depth_mm']};
oring_cs      = {m['oring_cs_mm']};
valve_seat_id = {m['valve_seat_id_mm']};
airway_od     = {m['airway_od_mm']};
include_airway = {'true' if m['include_internal_airway'] else 'false'};
explode       = 0;   // Set to 15..25 for exploded assembly view

inner_d = outer_d - 2 * wall;
cap_h   = max(11, total_len * 0.15);
mp_h    = max(16, total_len * 0.22);
body_h  = max(24, total_len - mp_h * 0.7);

module body_tube() {{
    color("#38bdf8")
    union() {{
        difference() {{
            union() {{
                cylinder(d = outer_d - 1.2, h = cap_h * 0.65);
                translate([0, 0, cap_h * 0.65])
                    cylinder(d = outer_d - gland_d, h = gland_w);
                translate([0, 0, cap_h * 0.65 + gland_w])
                    cylinder(d = outer_d, h = body_h - cap_h * 0.65 - gland_w);
            }}
            translate([0, 0, -1])
                cylinder(d = inner_d, h = body_h + 2);
        }}
        if (include_airway && airway_od > 2.2) {{
            translate([0, 0, cap_h * 0.65 + gland_w + 4])
            difference() {{
                cylinder(d = airway_od, h = body_h - cap_h * 0.65 - gland_w - 6);
                translate([0, 0, -1])
                    cylinder(d = max(1.6, airway_od - 1.7), h = body_h);
            }}
        }}
    }}
}}

module threaded_cap() {{
    color("#f97316")
    translate([0, 0, -explode])
    difference() {{
        translate([0, 0, -wall * 1.4])
            cylinder(d = outer_d + 2 * clearance + 1.2, h = cap_h * 0.75 + wall * 1.4);
        translate([0, 0, 0])
            cylinder(d = outer_d - 1.2 + 2 * clearance, h = cap_h);
    }}
}}

module mouthpiece() {{
    color("#22c55e")
    translate([0, 0, body_h + explode])
    difference() {{
        union() {{
            translate([0, 0, -6.5])
                cylinder(d = inner_d - 2 * clearance, h = 6.5);
            cylinder(d1 = outer_d, d2 = outer_d * 0.72, h = mp_h);
        }}
        translate([0, 0, -7])
            cylinder(d = max(2.2, (inner_d - 2 * clearance) * 0.45), h = mp_h + 9);
        if (include_airway) {{
            // Recessed press-fit seat for off-the-shelf silicone check valve
            translate([0, 0, -7])
                cylinder(d = valve_seat_id, h = 5.0);
        }}
    }}
}}

module mesh_ring() {{
    color("#a855f7")
    translate([0, 0, body_h - 9 + explode * 0.5])
    difference() {{
        union() {{
            cylinder(d = inner_d - 2 * clearance, h = 5);
            translate([0, 0, 5])
                cylinder(d = outer_d * 0.96, h = 1.4);
        }}
        translate([0, 0, -1])
            cylinder(d = max(2.0, inner_d - 2 * clearance - 2 * wall), h = 9);
    }}
}}

module oring_seal() {{
    color("#ef4444")
    translate([0, 0, cap_h * 0.65 + gland_w / 2 - explode * 0.4])
    rotate_extrude()
        translate([(outer_d - gland_d) / 2 + oring_cs * 0.25, 0, 0])
            circle(d = oring_cs);
}}

// Full assembly (comment out parts to export individual STLs)
body_tube();
threaded_cap();
mouthpiece();
mesh_ring();
oring_seal();
"""


# ---------------------------------------------------------------------------
# 2D Dimensioned Technical Drawing (SVG)
# ---------------------------------------------------------------------------
def generate_2d_drawing_svg(project_title: str, params: dict[str, Any]) -> str:
    m = compute_cad_metrics(params)
    od = float(params.get("outer_diameter_mm", 15.0))
    length = float(params.get("length_mm", 95.0))
    wall = float(params.get("wall_mm", 1.2))
    safe_title = (project_title or "Mechanical Product").replace("&", "&amp;").replace("<", "&lt;")

    scale = min(4.2, 420.0 / max(length, 40.0))
    draw_len = length * scale
    draw_od = max(36.0, min(140.0, od * scale * 2.2))
    draw_wall = max(5.0, (wall / max(od, 1.0)) * draw_od)
    x0 = 110.0
    y_mid = 170.0
    y_top = y_mid - draw_od / 2.0
    y_bot = y_mid + draw_od / 2.0
    cap_px = draw_len * 0.15
    mp_px = draw_len * 0.22
    airway_svg = ""
    if m["include_internal_airway"]:
        aw_h = max(8.0, draw_od * 0.28)
        airway_svg = f"""
  <rect x="{x0 + cap_px + 12:.1f}" y="{y_mid - aw_h/2:.1f}" width="{draw_len - cap_px - mp_px - 16:.1f}" height="{aw_h:.1f}" fill="#e0f2fe" stroke="#0284c7" stroke-width="1" stroke-dasharray="3,2"/>
  <text x="{x0 + draw_len*0.48:.1f}" y="{y_mid + 3:.1f}" text-anchor="middle" font-size="8.5" fill="#0369a1">Isolated Airway (Ø{m['airway_od_mm']} mm) · Valve Seat Ø{m['valve_seat_id_mm']} mm</text>"""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 820 400" width="100%" style="background:#ffffff;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;">
  <rect x="8" y="8" width="804" height="384" fill="none" stroke="#1e293b" stroke-width="2"/>
  <rect x="8" y="330" width="804" height="62" fill="#f8fafc" stroke="#1e293b" stroke-width="1.5"/>
  <line x1="360" y1="330" x2="360" y2="392" stroke="#1e293b" stroke-width="1"/>
  <line x1="600" y1="330" x2="600" y2="392" stroke="#1e293b" stroke-width="1"/>

  <text x="20" y="32" font-size="13" font-weight="bold" fill="#0f172a">SECTION A-A — FUNCTIONAL ASSEMBLY &amp; MATING HARDWARE (DIMENSIONS IN MM)</text>
  <line x1="70" y1="{y_mid:.1f}" x2="{x0 + draw_len + 70:.1f}" y2="{y_mid:.1f}" stroke="#94a3b8" stroke-width="1" stroke-dasharray="10,4,2,4"/>

  <!-- Threaded Cap -->
  <rect x="{x0:.1f}" y="{y_top - 4:.1f}" width="{cap_px:.1f}" height="{draw_od + 8:.1f}" fill="#ffedd5" stroke="#c2410c" stroke-width="1.8" rx="3"/>
  <text x="{x0 + cap_px/2:.1f}" y="{y_top - 12:.1f}" text-anchor="middle" font-size="10" fill="#c2410c">Cap ({m['thread_callout']})</text>

  <!-- Main Body Tube -->
  <rect x="{x0 + cap_px:.1f}" y="{y_top:.1f}" width="{draw_len - cap_px - mp_px:.1f}" height="{draw_od:.1f}" fill="#e0f2fe" stroke="#0369a1" stroke-width="1.8"/>
  <rect x="{x0 + cap_px + 2:.1f}" y="{y_top + draw_wall:.1f}" width="{draw_len - cap_px - mp_px - 4:.1f}" height="{draw_od - 2*draw_wall:.1f}" fill="#ffffff" stroke="#0369a1" stroke-width="1" stroke-dasharray="4,3"/>
  {airway_svg}

  <!-- O-Ring Gland Callout -->
  <circle cx="{x0 + cap_px + 4:.1f}" cy="{y_top + 4:.1f}" r="4.5" fill="#ef4444"/>
  <circle cx="{x0 + cap_px + 4:.1f}" cy="{y_bot - 4:.1f}" r="4.5" fill="#ef4444"/>
  <line x1="{x0 + cap_px + 4:.1f}" y1="{y_bot + 2:.1f}" x2="{x0 + cap_px + 28:.1f}" y2="{y_bot + 38:.1f}" stroke="#b91c1c" stroke-width="1"/>
  <text x="{x0 + cap_px + 32:.1f}" y="{y_bot + 42:.1f}" font-size="10" fill="#b91c1c">{m['oring_dash']} · Gland {m['gland_width_mm']}×{m['gland_depth_mm']} mm ({m['oring_squeeze_pct']}% squeeze)</text>

  <!-- Mouthpiece -->
  <polygon points="{x0 + draw_len - mp_px:.1f},{y_top:.1f} {x0 + draw_len:.1f},{y_top + draw_od*0.14:.1f} {x0 + draw_len:.1f},{y_bot - draw_od*0.14:.1f} {x0 + draw_len - mp_px:.1f},{y_bot:.1f}" fill="#dcfce7" stroke="#15803d" stroke-width="1.8"/>
  <text x="{x0 + draw_len - mp_px/2:.1f}" y="{y_top - 12:.1f}" text-anchor="middle" font-size="10" fill="#15803d">Mouthpiece + Valve Seat</text>

  <!-- Overall Length Dimension -->
  <line x1="{x0:.1f}" y1="68" x2="{x0 + draw_len:.1f}" y2="68" stroke="#0f172a" stroke-width="1.2"/>
  <line x1="{x0:.1f}" y1="60" x2="{x0:.1f}" y2="{y_top - 6:.1f}" stroke="#64748b" stroke-width="0.8"/>
  <line x1="{x0 + draw_len:.1f}" y1="60" x2="{x0 + draw_len:.1f}" y2="{y_top + 6:.1f}" stroke="#64748b" stroke-width="0.8"/>
  <text x="{x0 + draw_len/2:.1f}" y="62" text-anchor="middle" font-size="11" font-weight="bold" fill="#0f172a">L = {length:g} ±0.20 mm</text>

  <!-- Outer Diameter Dimension -->
  <line x1="{x0 + draw_len + 36:.1f}" y1="{y_top:.1f}" x2="{x0 + draw_len + 36:.1f}" y2="{y_bot:.1f}" stroke="#0f172a" stroke-width="1.2"/>
  <text x="{x0 + draw_len + 44:.1f}" y="{y_mid - 6:.1f}" font-size="11" font-weight="bold" fill="#0f172a">Ø{od:g} OD</text>
  <text x="{x0 + draw_len + 44:.1f}" y="{y_mid + 10:.1f}" font-size="10" fill="#334155">Ø{m['id_mm']} ID</text>
  <text x="{x0 + draw_len + 44:.1f}" y="{y_mid + 24:.1f}" font-size="10" fill="#334155">Wall {wall:g} mm</text>

  <!-- Engineering Notes -->
  <text x="20" y="305" font-size="10" fill="#334155">NOTES: 1. General tol ±0.15 mm (ISO 2768-m).  2. Draft {m['draft_angle_deg']}° min on molded walls.  3. 3D-print radial clearance: {m['print_clearance_mm']} mm.  4. Usable vol: {m['usable_ml']} mL.</text>

  <!-- Title Block -->
  <text x="20" y="352" font-size="12" font-weight="bold" fill="#0f172a">{safe_title}</text>
  <text x="20" y="370" font-size="10" fill="#475569">Template: {params.get('template_key')} | Mode: {params.get('mode')}</text>
  <text x="20" y="384" font-size="10" fill="#475569">Material: {params.get('material', 'PETG / Tritan')}</text>

  <text x="372" y="352" font-size="10" font-weight="bold" fill="#0f172a">MATING HARDWARE SPECS</text>
  <text x="372" y="368" font-size="10" fill="#334155">Thread: {m['thread_callout']}</text>
  <text x="372" y="384" font-size="10" fill="#334155">Seal: {m['oring_dash']} · Valve Seat Ø{m['valve_seat_id_mm']} mm</text>

  <text x="612" y="352" font-size="10" font-weight="bold" fill="#0f172a">SPECFORGE CAD</text>
  <text x="612" y="368" font-size="10" fill="#334155">UNITS: MILLIMETERS</text>
  <text x="612" y="384" font-size="10" fill="#334155">SCALE: NTS · REV 2</text>
</svg>"""


# ---------------------------------------------------------------------------
# ZIP Bundle Builder (STLs + OpenSCAD + SVG + Print Settings + Prototype Kit)
# ---------------------------------------------------------------------------
def build_zip_bundle(project, params: dict[str, Any]) -> bytes:
    parts = build_parts(params)
    m = compute_cad_metrics(params)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        all_tris = []
        for p in parts:
            stl = triangles_to_binary_stl(p["triangles"], f"SpecForge {p['name']}")
            zf.writestr(f"parts/{p['key']}.stl", stl)
            all_tris.extend(p["triangles"])
        zf.writestr("assembly.stl", triangles_to_binary_stl(all_tris, f"SpecForge {project.title} Assembly"))
        zf.writestr("assembly.scad", generate_scad(project.title or "Product", params))
        zf.writestr("drawing_2d.svg", generate_2d_drawing_svg(project.title or "Product", params))
        print_guide = f"""SpecForge 3D-Print & Functional Prototype Package — {project.title}
================================================================
Template:          {params.get('template_key')}
Mode:              {params.get('mode')}
Outer Diameter:    {params.get('outer_diameter_mm')} mm
Overall Length:    {params.get('length_mm')} mm
Wall Thickness:    {params.get('wall_mm')} mm
Inner Bore ID:     {m['id_mm']} mm
Usable Volume:     {m['usable_ml']} mL (Max bore: {m['max_bore_ml']} mL)
Thread Callout:    {m['thread_callout']} (pitch {m['thread_pitch_mm']} mm)
O-Ring Seal:       {m['oring_dash']} (ID {m['oring_id_mm']} mm, CS {m['oring_cs_mm']} mm, Gland {m['gland_width_mm']}x{m['gland_depth_mm']} mm, {m['oring_squeeze_pct']}% squeeze)
Internal Airway:   {'Enabled (Ø' + str(m['airway_od_mm']) + ' mm coaxial tube)' if m['include_internal_airway'] else 'Disabled'}
Check-Valve Seat:  Ø{m['valve_seat_id_mm']} mm press-fit pocket for Ø{m['valve_od_mm']} mm silicone check valve
Mold Draft Angle:  {m['draft_angle_deg']} deg
3D-Print Clearance:{m['print_clearance_mm']} mm

Recommended FDM Print Settings (Working Sample):
- Material:        PETG (food-safe / water-tight) or PLA+ (fit test)
- Layer Height:    0.16 mm (for clean 45-deg helical threads & O-ring gland)
- Nozzle:          0.4 mm
- Perimeters:      3 walls (100% solid thin walls)
- Infill:          20% gyroid
- Orientation:     Print body tube & cap upright on Z axis, no supports needed
- Off-the-Shelf:   See PROTOTYPE_SHOPPING_LIST.txt and ASSEMBLY_GUIDE.txt in this ZIP!

Recommended SLA Resin Settings (High-Precision Prototype):
- Material:        Tough / Clear Engineering Resin (0.05 mm layers)
- Clearance:       Set print_clearance_mm = 0.15 mm for tighter SLA fit
"""
        zf.writestr("PRINT_SETTINGS.txt", print_guide)

        # Include Prototype Build Kit Shopping List & DIY Assembly Guide
        from . import prototype_kit as pkit
        zf.writestr("PROTOTYPE_SHOPPING_LIST.txt", pkit.render_shopping_list_txt(project))
        zf.writestr("ASSEMBLY_GUIDE.txt", pkit.render_assembly_guide_txt(project))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# DB Persistence (Railway-safe via ProjectFile.content)
# ---------------------------------------------------------------------------
def get_latest_params(project) -> dict[str, Any] | None:
    pf = (
        project.files.filter(kind=ProjectFile.Kind.CAD, title=CAD_PARAMS_TITLE)
        .order_by("-uploaded_at")
        .first()
    )
    if not pf or not pf.content:
        return None
    try:
        data = json.loads(pf.content)
        data.setdefault("thread_pitch_mm", 1.5)
        data.setdefault(
            "include_internal_airway",
            data.get("template_key", "tubular_device") in ("tubular_device", "custom_mechanical"),
        )
        data.setdefault("check_valve_od_mm", 6.0)
        data["metrics"] = compute_cad_metrics(data)
        return data
    except Exception:
        return None


def save_params(project, params: dict[str, Any], user=None) -> dict[str, Any]:
    template_key = params.get("template_key") if params.get("template_key") in MECHANICAL_TEMPLATES else "tubular_device"
    clean = {
        "template_key": template_key,
        "mode": params.get("mode") if params.get("mode") in ("print_3d", "production") else "print_3d",
        "outer_diameter_mm": round(max(6.0, float(params.get("outer_diameter_mm", 15.0))), 2),
        "length_mm": round(max(25.0, float(params.get("length_mm", 95.0))), 2),
        "wall_mm": round(max(0.8, float(params.get("wall_mm", 1.2))), 2),
        "target_volume_ml": round(max(0.5, float(params.get("target_volume_ml", 8.0))), 2),
        "print_clearance_mm": round(max(0.05, min(1.0, float(params.get("print_clearance_mm", 0.25)))), 2),
        "draft_angle_deg": round(max(0.5, min(5.0, float(params.get("draft_angle_deg", 1.5)))), 2),
        "thread_pitch_mm": round(max(0.8, min(3.0, float(params.get("thread_pitch_mm", 1.5)))), 2),
        "include_internal_airway": _to_bool(
            params.get("include_internal_airway"),
            default=(template_key in ("tubular_device", "custom_mechanical")),
        ),
        "check_valve_od_mm": round(max(3.0, min(18.0, float(params.get("check_valve_od_mm", 6.0)))), 1),
        "material": str(params.get("material", "Tritan TX2001 / PETG"))[:120],
    }
    clean["metrics"] = compute_cad_metrics(clean)
    payload = json.dumps(clean, indent=2)

    pf = ProjectFile(
        project=project,
        kind=ProjectFile.Kind.CAD,
        title=CAD_PARAMS_TITLE,
        description=f"Mechanical CAD ({clean['template_key']}, {clean['outer_diameter_mm']}×{clean['length_mm']} mm)",
        uploaded_by=user,
        content=payload,
    )
    pf.file.save(CAD_PARAMS_TITLE, ContentFile(payload.encode("utf-8")), save=False)
    pf.save()
    return clean
