"""Parametric Multi-Part Mechanical CAD, Binary STL, OpenSCAD & 2D SVG Engine.

100% pure Python (zero native C/OpenCASCADE dependencies) so Railway nixpacks
builds cleanly every time. Generates:
  - Per-part binary STL meshes (with configurable FDM/SLA 3D-print clearances)
  - Combined multi-part assembly STL
  - Parametric multi-part OpenSCAD (.scad) source
  - 2D Dimensioned Engineering Drawing (.svg) with tolerances, thread callouts,
    AS568 O-ring gland sizing, and mold draft angles
  - Complete downloadable ZIP bundle with PRINT_SETTINGS.txt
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
        "description": "5-part cylindrical assembly: Body Tube, Threaded Fill Cap, Tapered Mouthpiece, Snap-in Mesh/Nozzle Ring, and O-Ring Seal.",
    },
    "container_cap": {
        "key": "container_cap",
        "name": "Multi-Part Container & Cap",
        "description": "4-part vessel assembly: Closed-Bottom Vessel Body, Threaded Lid, Silicone Gasket Ring, and Snap-in Dispensing Insert.",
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


def triangles_to_binary_stl(tris: list[tuple[tuple[float, float, float], ...]], header_text: str = "SpecForge Mechanical CAD") -> bytes:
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


def _mesh_revolve_profile(profile_rz: list[tuple[float, float]], segs: int = 48, z_offset: float = 0.0) -> list:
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


def _mesh_torus(major_r: float, minor_r: float, z_center: float, segs_u: int = 40, segs_v: int = 16) -> list:
    """Parametric torus (O-ring / gasket) centered on Z axis."""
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
            z0 = z_center + minor_r * math.sin(v0)
            r1 = major_r + minor_r * math.cos(v1)
            z1 = z_center + minor_r * math.sin(v1)
            p00 = (r0 * cu0, r0 * su0, z0)
            p10 = (r0 * cu1, r0 * su1, z0)
            p01 = (r1 * cu0, r1 * su0, z1)
            p11 = (r1 * cu1, r1 * su1, z1)
            tris.append((p00, p10, p11))
            tris.append((p00, p11, p01))
    return tris


def _mesh_box(w: float, d: float, h: float, z_offset: float = 0.0) -> list:
    """Axis-aligned box centered on X/Y, from z_offset to z_offset + h."""
    x0, x1 = -w / 2.0, w / 2.0
    y0, y1 = -d / 2.0, d / 2.0
    z0, z1 = z_offset, z_offset + h
    v = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    faces = [
        (0, 3, 2, 1), (4, 5, 6, 7),
        (0, 1, 5, 4), (2, 3, 7, 6),
        (0, 4, 7, 3), (1, 2, 6, 5),
    ]
    tris = []
    for a, b, c, dd in faces:
        tris.append((v[a], v[b], v[c]))
        tris.append((v[a], v[c], v[dd]))
    return tris


def _mesh_hollow_box(w: float, d: float, h: float, wall: float, z_offset: float = 0.0) -> list:
    """Hollow rectangular housing open at top (4 walls + bottom plate)."""
    tris = []
    tris.extend(_mesh_box(w, d, wall, z_offset))
    # Front/back walls
    wall_h = max(1.0, h - wall)
    for sy in (-1, 1):
        yc = sy * (d / 2.0 - wall / 2.0)
        for t in _mesh_box(w, wall, wall_h, z_offset + wall):
            tris.append(tuple((p[0], p[1] + yc, p[2]) for p in t))
    # Left/right walls
    inner_d = max(1.0, d - 2.0 * wall)
    for sx in (-1, 1):
        xc = sx * (w / 2.0 - wall / 2.0)
        for t in _mesh_box(wall, inner_d, wall_h, z_offset + wall):
            tris.append(tuple((p[0] + xc, p[1], p[2]) for p in t))
    return tris


# ---------------------------------------------------------------------------
# Engineering Calculations (Volume, O-Ring AS568, Thread Callout)
# ---------------------------------------------------------------------------
def _select_as568_oring(id_mm: float) -> tuple[str, float, float]:
    """Return (dash_label, nominal_id_mm, cross_section_mm) closest to bore ID."""
    table = [
        ("AS568-009", 5.28, 1.78),
        ("AS568-010", 6.07, 1.78),
        ("AS568-011", 7.65, 1.78),
        ("AS568-012", 9.25, 1.78),
        ("AS568-013", 10.82, 1.78),
        ("AS568-014", 12.42, 1.78),
        ("AS568-015", 14.00, 1.78),
        ("AS568-016", 15.60, 1.78),
        ("AS568-018", 18.77, 1.78),
        ("AS568-020", 21.95, 1.78),
        ("AS568-024", 28.30, 1.78),
        ("AS568-028", 34.65, 1.78),
        ("AS568-032", 47.35, 1.78),
    ]
    best = min(table, key=lambda row: abs(row[1] - id_mm))
    return best


def compute_cad_metrics(params: dict[str, Any]) -> dict[str, Any]:
    od = float(params.get("outer_diameter_mm", 15.0))
    length = float(params.get("length_mm", 95.0))
    wall = float(params.get("wall_mm", 1.2))
    target_ml = float(params.get("target_volume_ml", 8.0))
    clearance = float(params.get("print_clearance_mm", 0.25))
    draft = float(params.get("draft_angle_deg", 1.5))

    id_mm = max(1.0, od - 2.0 * wall)
    max_bore_ml = math.pi * ((id_mm / 2.0) ** 2) * length / 1000.0
    usable_len = max(10.0, length * 0.72)  # reserve 28% for cap, mouthpiece, seals
    usable_ml = math.pi * ((id_mm / 2.0) ** 2) * usable_len / 1000.0

    # Physics-recommended OD if target_ml > usable_ml
    req_id = 2.0 * math.sqrt((target_ml * 1000.0) / (math.pi * usable_len))
    recommended_od = round(req_id + 2.0 * wall, 1)

    dash, oring_id, oring_cs = _select_as568_oring(id_mm)
    gland_depth = round(oring_cs * 0.80, 2)  # 20% squeeze
    gland_width = round(oring_cs * 1.35, 2)
    thread_nom = max(6, round(od - 1.0))
    thread_pitch = 1.0 if thread_nom <= 18 else 1.5
    thread_callout = f"M{thread_nom}×{thread_pitch:g} (6g/6H)"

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
        "thread_callout": thread_callout,
        "print_clearance_mm": clearance,
        "draft_angle_deg": draft,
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

    r_out = od / 2.0
    r_in = max(1.0, r_out - wall)
    metrics = compute_cad_metrics(params)
    oring_r_minor = min(wall * 0.6, metrics["oring_cs_mm"] / 2.0)

    if template_key == "container_cap":
        body_h = length * 0.78
        cap_h = length * 0.22
        neck_r_out = max(r_in + wall * 0.6, r_out - 0.8)
        body_prof = [
            (0.0, 0.0), (r_out, 0.0), (r_out, body_h - 8.0),
            (neck_r_out, body_h - 8.0), (neck_r_out, body_h),
            (r_in, body_h), (r_in, wall), (0.0, wall),
        ]
        cap_r_in = neck_r_out + clr
        cap_r_out = cap_r_in + wall + 0.6
        cap_prof = [
            (cap_r_in, 0.0), (cap_r_out, 0.0), (cap_r_out, cap_h),
            (0.0, cap_h), (0.0, cap_h - wall), (cap_r_in, cap_h - wall),
        ]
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
                "notes": f"OD {od:g} mm, ID {r_in*2:.2f} mm, wall {wall:g} mm, {metrics['draft_angle_deg']}° draft",
                "triangles": _mesh_revolve_profile(body_prof, segs=48, z_offset=0.0),
            },
            {
                "key": "02_screw_lid",
                "name": "Threaded Cap / Lid",
                "material": "PP / PLA",
                "color": "#f97316",
                "explode_z": 22.0,
                "notes": f"{metrics['thread_callout']} with +{clr:g} mm radial clearance",
                "triangles": _mesh_revolve_profile(cap_prof, segs=48, z_offset=body_h - 6.0),
            },
            {
                "key": "03_gasket_ring",
                "name": f"Silicone Gasket ({metrics['oring_dash']})",
                "material": "Food-grade Silicone 70A",
                "color": "#ef4444",
                "explode_z": 12.0,
                "notes": f"{metrics['oring_dash']} (CS {metrics['oring_cs_mm']} mm, 20% squeeze)",
                "triangles": _mesh_torus(neck_r_out - 0.2, oring_r_minor, body_h - 6.5),
            },
            {
                "key": "04_dispensing_insert",
                "name": "Dispensing Insert",
                "material": "PP / PETG",
                "color": "#22c55e",
                "explode_z": 16.0,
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
                "notes": f"{w:.1f}×{d:.1f}×{body_h:.1f} mm hollow housing, {wall:g} mm wall",
                "triangles": _mesh_hollow_box(w, d, body_h, wall, z_offset=0.0),
            },
            {
                "key": "02_end_cap",
                "name": "Snap-Fit End Cap",
                "material": "ABS / PETG",
                "color": "#f97316",
                "explode_z": -18.0,
                "notes": f"Bottom closure with {clr:g} mm snap clearance",
                "triangles": _mesh_box(w + 0.4, d + 0.4, cap_h, z_offset=-cap_h),
            },
            {
                "key": "03_internal_baffle",
                "name": "Internal Baffle Plate",
                "material": "PP / PETG",
                "color": "#a855f7",
                "explode_z": 14.0,
                "notes": "Anti-backflow / fluid-control internal divider",
                "triangles": _mesh_box(max(4.0, w - 2 * wall - 2 * clr), max(4.0, d - 2 * wall - 2 * clr), 2.0, z_offset=body_h * 0.65),
            },
            {
                "key": "04_nozzle_tip",
                "name": "Tapered Nozzle Tip",
                "material": "ABS / PETG",
                "color": "#22c55e",
                "explode_z": 24.0,
                "notes": f"Tapered output nozzle ({nozzle_h:.1f} mm)",
                "triangles": _mesh_revolve_profile([
                    (max(1.5, d * 0.22), 0.0), (d * 0.42, 0.0),
                    (d * 0.26, nozzle_h), (max(1.2, d * 0.14), nozzle_h),
                ], segs=40, z_offset=body_h),
            },
        ]

    # Default: tubular_device / custom_mechanical (5-part cylindrical assembly like PuffBubble)
    cap_h = max(10.0, length * 0.14)
    mp_h = max(14.0, length * 0.20)
    mesh_h = max(5.0, length * 0.07)
    body_h = max(20.0, length - mp_h * 0.7)
    thread_r = max(r_in + wall * 0.55, r_out - 0.6)
    groove_r = max(r_in + 0.4, r_out - metrics["gland_depth_mm"] * 0.5)

    # 1. Body tube with threaded lower collar + O-ring groove
    body_prof = [
        (r_in, 0.0), (thread_r, 0.0), (thread_r, cap_h * 0.65),
        (groove_r, cap_h * 0.65), (groove_r, cap_h * 0.65 + metrics["gland_width_mm"]),
        (r_out, cap_h * 0.65 + metrics["gland_width_mm"]),
        (r_out, body_h), (r_in, body_h),
    ]

    # 2. Screw-off threaded fill cap (distal / bottom end)
    cap_r_in = thread_r + clr
    cap_r_out = cap_r_in + wall + 0.5
    cap_prof = [
        (0.0, -wall * 1.4), (cap_r_out, -wall * 1.4), (cap_r_out, cap_h * 0.75),
        (cap_r_in, cap_h * 0.75), (cap_r_in, 0.0), (0.0, 0.0),
    ]

    # 3. Tapered blow-in mouthpiece (proximal / top end) with snap-fit spigot
    spigot_r_out = max(1.5, r_in - clr)
    bore_r = max(1.2, spigot_r_out * 0.55)
    mp_tip_r = max(bore_r + 1.0, r_out * 0.72)
    mp_prof = [
        (bore_r, -6.0), (spigot_r_out, -6.0), (spigot_r_out, 0.0),
        (r_out, 0.0), (mp_tip_r, mp_h), (bore_r, mp_h),
    ]

    # 4. Snap-in stainless mesh / nozzle retaining ring
    ring_r_out = max(1.8, r_in - clr)
    ring_r_in = max(1.0, ring_r_out - max(1.0, wall * 0.9))
    ring_prof = [
        (ring_r_in, 0.0), (ring_r_out, 0.0), (ring_r_out, mesh_h),
        (r_out * 0.96, mesh_h), (r_out * 0.96, mesh_h + 1.4), (ring_r_in, mesh_h + 1.4),
    ]

    # 5. Silicone O-ring seal
    oring_z = cap_h * 0.65 + metrics["gland_width_mm"] / 2.0

    return [
        {
            "key": "01_body_tube",
            "name": "Main Body & Reservoir Tube",
            "material": params.get("material", "Tritan TX2001 / PETG"),
            "color": "#38bdf8",
            "explode_z": 0.0,
            "notes": f"OD {od:g} mm, ID {r_in*2:.2f} mm, wall {wall:g} mm, {metrics['usable_ml']} mL usable reservoir",
            "triangles": _mesh_revolve_profile(body_prof, segs=48, z_offset=0.0),
        },
        {
            "key": "02_threaded_cap",
            "name": "Threaded Fill Cap",
            "material": "ABS / PLA+",
            "color": "#f97316",
            "explode_z": -22.0,
            "notes": f"{metrics['thread_callout']} with +{clr:g} mm 3D-print radial clearance",
            "triangles": _mesh_revolve_profile(cap_prof, segs=48, z_offset=0.0),
        },
        {
            "key": "03_mouthpiece",
            "name": "Blow-In Mouthpiece & Baffle",
            "material": "Food-grade ABS / PETG",
            "color": "#22c55e",
            "explode_z": 24.0,
            "notes": f"Tapered ergonomic tip, snap-fit spigot (-{clr:g} mm clearance)",
            "triangles": _mesh_revolve_profile(mp_prof, segs=48, z_offset=body_h),
        },
        {
            "key": "04_mesh_ring",
            "name": "Snap-In Mesh / Nozzle Ring",
            "material": "PP / 316L Mesh Insert",
            "color": "#a855f7",
            "explode_z": 12.0,
            "notes": f"Retains 316L stainless mesh screen (-{clr:g} mm snap clearance)",
            "triangles": _mesh_revolve_profile(ring_prof, segs=40, z_offset=body_h - mesh_h - 4.0),
        },
        {
            "key": "05_oring_seal",
            "name": f"Silicone O-Ring ({metrics['oring_dash']})",
            "material": "Food-grade Silicone 70A",
            "color": "#ef4444",
            "explode_z": -10.0,
            "notes": f"{metrics['oring_dash']} · CS {metrics['oring_cs_mm']} mm · gland {metrics['gland_width_mm']}×{metrics['gland_depth_mm']} mm",
            "triangles": _mesh_torus(groove_r + oring_r_minor * 0.6, oring_r_minor, oring_z),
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
    safe = (project_title or "Product").replace('"', "'")

    return f"""// SpecForge Mechanical CAD — {safe}
// Template: {params.get('template_key', 'tubular_device')} | Mode: {params.get('mode', 'print_3d')}
// Thread: {m['thread_callout']} | O-Ring: {m['oring_dash']} (gland {m['gland_width_mm']}x{m['gland_depth_mm']} mm)
// Internal Volume: {m['usable_ml']} mL usable / {m['max_bore_ml']} mL max bore
// Draft Angle (Production): {m['draft_angle_deg']} deg | General Tolerance: +/-0.15 mm (ISO 2768-m)

$fn = 64;
part = "all";       // "all", "body", "cap", "mouthpiece", "mesh_ring", "oring"
exploded = 0;       // 0 = assembled, 1 = exploded view

od = {od};
wall = {wall};
id = od - 2 * wall;
total_len = {length};
clearance = {clr};
cap_h = max(10, total_len * 0.14);
mp_h = max(14, total_len * 0.20);
body_h = total_len - mp_h * 0.7;

module body_tube() {{
    color("DeepSkyBlue")
    difference() {{
        union() {{
            cylinder(d = od - 1.2, h = cap_h * 0.65);
            translate([0, 0, cap_h * 0.65])
                cylinder(d = od, h = body_h - cap_h * 0.65);
        }}
        translate([0, 0, -0.5])
            cylinder(d = id, h = body_h + 1);
    }}
}}

module threaded_cap() {{
    color("Orange")
    translate([0, 0, exploded ? -22 : 0])
    difference() {{
        translate([0, 0, -wall * 1.4])
            cylinder(d = od + 2 * clearance + 1.0, h = cap_h * 0.75 + wall * 1.4);
        cylinder(d = od - 1.2 + 2 * clearance, h = cap_h);
    }}
}}

module mouthpiece() {{
    color("LimeGreen")
    translate([0, 0, body_h + (exploded ? 24 : 0)])
    difference() {{
        union() {{
            translate([0, 0, -6]) cylinder(d = id - 2 * clearance, h = 6);
            cylinder(d1 = od, d2 = od * 0.72, h = mp_h);
        }}
        translate([0, 0, -7]) cylinder(d = max(2.4, id * 0.55), h = mp_h + 8);
    }}
}}

module mesh_ring() {{
    color("MediumOrchid")
    translate([0, 0, body_h - 10 + (exploded ? 12 : 0)])
    difference() {{
        cylinder(d = id - 2 * clearance, h = 6);
        translate([0, 0, -0.5]) cylinder(d = max(2.0, id - 2 * wall), h = 7);
    }}
}}

module oring_seal() {{
    color("Crimson")
    translate([0, 0, cap_h * 0.65 + 1.2 + (exploded ? -10 : 0)])
    rotate_extrude()
        translate([od / 2 - 0.5, 0, 0])
            circle(d = {m['oring_cs_mm']});
}}

if (part == "all" || part == "body") body_tube();
if (part == "all" || part == "cap") threaded_cap();
if (part == "all" || part == "mouthpiece") mouthpiece();
if (part == "all" || part == "mesh_ring") mesh_ring();
if (part == "all" || part == "oring") oring_seal();
"""


# ---------------------------------------------------------------------------
# 2D Dimensioned Technical Drawing (.svg)
# ---------------------------------------------------------------------------
def generate_2d_drawing_svg(project_title: str, params: dict[str, Any]) -> str:
    m = compute_cad_metrics(params)
    od = float(params.get("outer_diameter_mm", 15.0))
    length = float(params.get("length_mm", 95.0))
    wall = float(params.get("wall_mm", 1.2))
    id_mm = m["id_mm"]
    safe_title = (project_title or "Mechanical Assembly").replace("&", "&amp;").replace("<", "&lt;")

    # Scale cylinder side section cleanly into 760x440 sheet
    scale = min(420.0 / max(length, 20.0), 140.0 / max(od, 6.0))
    draw_l = length * scale
    draw_od = od * scale
    draw_id = id_mm * scale
    x0 = 90.0
    yc = 175.0
    y_top = yc - draw_od / 2.0
    y_bot = yc + draw_od / 2.0
    yi_top = yc - draw_id / 2.0
    yi_bot = yc + draw_id / 2.0

    # End view circle
    ex = 620.0
    er_out = min(58.0, max(24.0, draw_od / 2.0))
    er_in = er_out * (id_mm / od) if od > 0 else er_out * 0.7

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 440" width="760" height="440">
  <defs>
    <style>
      .sheet {{ fill: #ffffff; stroke: #0f172a; stroke-width: 2; }}
      .outline {{ fill: #e0f2fe; stroke: #0f172a; stroke-width: 1.8; }}
      .bore {{ fill: #ffffff; stroke: #0284c7; stroke-width: 1.2; stroke-dasharray: 5 3; }}
      .center {{ stroke: #94a3b8; stroke-width: 0.9; stroke-dasharray: 8 4 2 4; }}
      .dim {{ stroke: #334155; stroke-width: 1; }}
      .txt {{ font-family: system-ui, -apple-system, sans-serif; font-size: 11px; fill: #0f172a; }}
      .hdr {{ font-family: system-ui, -apple-system, sans-serif; font-size: 13px; font-weight: 700; fill: #0f172a; }}
      .sub {{ font-family: system-ui, -apple-system, sans-serif; font-size: 10px; fill: #475569; }}
    </style>
  </defs>

  <rect x="8" y="8" width="744" height="424" class="sheet" rx="4"/>
  <line x1="8" y1="330" x2="752" y2="330" stroke="#0f172a" stroke-width="1.2"/>

  <!-- Section A-A Longitudinal View -->
  <text x="{x0}" y="38" class="hdr">SECTION A-A · LONGITUDINAL ASSEMBLY (mm)</text>
  <line x1="{x0 - 20}" y1="{yc}" x2="{x0 + draw_l + 20}" y2="{yc}" class="center"/>

  <!-- Outer body -->
  <rect x="{x0}" y="{y_top}" width="{draw_l}" height="{draw_od}" class="outline" rx="3"/>
  <!-- Inner bore -->
  <rect x="{x0 + 12}" y="{yi_top}" width="{max(10.0, draw_l - 24)}" height="{draw_id}" class="bore"/>
  <!-- Cap & Mouthpiece zone dividers -->
  <line x1="{x0 + draw_l * 0.16}" y1="{y_top}" x2="{x0 + draw_l * 0.16}" y2="{y_bot}" stroke="#f97316" stroke-width="2"/>
  <line x1="{x0 + draw_l * 0.80}" y1="{y_top}" x2="{x0 + draw_l * 0.80}" y2="{y_bot}" stroke="#16a34a" stroke-width="2"/>
  <!-- O-Ring dots -->
  <circle cx="{x0 + draw_l * 0.16}" cy="{y_top + 2}" r="3.5" fill="#ef4444"/>
  <circle cx="{x0 + draw_l * 0.16}" cy="{y_bot - 2}" r="3.5" fill="#ef4444"/>

  <!-- Length dimension -->
  <line x1="{x0}" y1="{y_bot + 26}" x2="{x0 + draw_l}" y2="{y_bot + 26}" class="dim"/>
  <line x1="{x0}" y1="{y_bot + 4}" x2="{x0}" y2="{y_bot + 32}" class="dim"/>
  <line x1="{x0 + draw_l}" y1="{y_bot + 4}" x2="{x0 + draw_l}" y2="{y_bot + 32}" class="dim"/>
  <text x="{x0 + draw_l / 2}" y="{y_bot + 42}" text-anchor="middle" class="txt">L = {length:g} ± 0.15 mm</text>

  <!-- OD dimension -->
  <line x1="{x0 - 24}" y1="{y_top}" x2="{x0 - 24}" y2="{y_bot}" class="dim"/>
  <line x1="{x0 - 30}" y1="{y_top}" x2="{x0 - 4}" y2="{y_top}" class="dim"/>
  <line x1="{x0 - 30}" y1="{y_bot}" x2="{x0 - 4}" y2="{y_bot}" class="dim"/>
  <text x="{x0 - 32}" y="{yc + 4}" text-anchor="end" class="txt">Ø{od:g}</text>

  <!-- Callouts -->
  <text x="{x0 + draw_l * 0.08}" y="{y_top - 14}" text-anchor="middle" class="sub">Fill Cap ({m['thread_callout']})</text>
  <text x="{x0 + draw_l * 0.48}" y="{y_top - 14}" text-anchor="middle" class="sub">Reservoir Bore Ø{id_mm} mm · Wall {wall:g} mm</text>
  <text x="{x0 + draw_l * 0.90}" y="{y_top - 14}" text-anchor="middle" class="sub">Mouthpiece</text>

  <!-- End View -->
  <text x="{ex}" y="38" text-anchor="middle" class="hdr">END VIEW</text>
  <circle cx="{ex}" cy="{yc}" r="{er_out}" class="outline"/>
  <circle cx="{ex}" cy="{yc}" r="{er_in}" class="bore"/>
  <line x1="{ex - er_out - 12}" y1="{yc}" x2="{ex + er_out + 12}" y2="{yc}" class="center"/>
  <line x1="{ex}" y1="{yc - er_out - 12}" x2="{ex}" y2="{yc + er_out + 12}" class="center"/>
  <text x="{ex}" y="{yc + er_out + 22}" text-anchor="middle" class="txt">OD Ø{od:g} / ID Ø{id_mm} mm</text>
  <text x="{ex}" y="{yc + er_out + 38}" text-anchor="middle" class="sub">Wall: {wall:g} ± 0.05 mm</text>

  <!-- Title Block & Factory Notes -->
  <text x="24" y="352" class="hdr">{safe_title} — Mechanical Engineering Drawing</text>
  <text x="24" y="370" class="txt">Thread: {m['thread_callout']}   |   Seal: {m['oring_dash']} (Gland {m['gland_width_mm']}×{m['gland_depth_mm']} mm, 20% squeeze)</text>
  <text x="24" y="388" class="txt">Volume: {m['usable_ml']} mL usable ({m['max_bore_ml']} mL max bore)   |   Draft Angle: {m['draft_angle_deg']}° (textured +1°)</text>
  <text x="24" y="406" class="sub">Tolerances: ISO 2768-m (±0.15 mm general, ±0.05 mm sealing surfaces) · 3D-Print Clearance: {m['print_clearance_mm']} mm · Mode: {params.get('mode', 'print_3d')}</text>
  <text x="736" y="418" text-anchor="end" class="sub">SpecForge CAD</text>
</svg>"""


# ---------------------------------------------------------------------------
# ZIP Bundle Builder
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
        print_guide = f"""SpecForge 3D-Print & Production Package — {project.title}
================================================================
Template:          {params.get('template_key')}
Mode:              {params.get('mode')}
Outer Diameter:    {params.get('outer_diameter_mm')} mm
Overall Length:    {params.get('length_mm')} mm
Wall Thickness:    {params.get('wall_mm')} mm
Inner Bore ID:     {m['id_mm']} mm
Usable Volume:     {m['usable_ml']} mL (Max bore: {m['max_bore_ml']} mL)
Thread Callout:    {m['thread_callout']}
O-Ring Seal:       {m['oring_dash']} (CS {m['oring_cs_mm']} mm, Gland {m['gland_width_mm']}x{m['gland_depth_mm']} mm)
Mold Draft Angle:  {m['draft_angle_deg']} deg
3D-Print Clearance:{m['print_clearance_mm']} mm

Recommended FDM Print Settings (Working Sample):
- Material:        PETG (food-safe / water-tight) or PLA+ (fit test)
- Layer Height:    0.16 mm (for smooth threads & O-ring gland)
- Nozzle:          0.4 mm
- Perimeters:      3 walls (100% solid thin walls)
- Infill:          20% gyroid
- Orientation:     Print body tube & cap upright on Z axis, no supports needed
- O-Ring:          Install standard {m['oring_dash']} silicone 70A O-ring (or print TPU)

Recommended SLA Resin Settings (High-Precision Prototype):
- Material:        Tough / Clear Engineering Resin (0.05 mm layers)
- Clearance:       Set print_clearance_mm = 0.15 mm for tighter SLA fit
"""
        zf.writestr("PRINT_SETTINGS.txt", print_guide)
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
        data["metrics"] = compute_cad_metrics(data)
        return data
    except Exception:
        return None


def save_params(project, params: dict[str, Any], user=None) -> dict[str, Any]:
    clean = {
        "template_key": params.get("template_key") if params.get("template_key") in MECHANICAL_TEMPLATES else "tubular_device",
        "mode": params.get("mode") if params.get("mode") in ("print_3d", "production") else "print_3d",
        "outer_diameter_mm": round(max(6.0, float(params.get("outer_diameter_mm", 15.0))), 2),
        "length_mm": round(max(25.0, float(params.get("length_mm", 95.0))), 2),
        "wall_mm": round(max(0.8, float(params.get("wall_mm", 1.2))), 2),
        "target_volume_ml": round(max(0.5, float(params.get("target_volume_ml", 8.0))), 2),
        "print_clearance_mm": round(max(0.05, min(1.0, float(params.get("print_clearance_mm", 0.25)))), 2),
        "draft_angle_deg": round(max(0.5, min(5.0, float(params.get("draft_angle_deg", 1.5)))), 2),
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
