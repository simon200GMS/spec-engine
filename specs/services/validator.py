"""Automated Engineering Validator & Product-Type Auto-Detector.

Runs deterministic physics, geometry, internal consistency, mechanical
factory-readiness, and programmatic per-unit BOM math checks on a generated
Specification. Results are stored in Specification.validation_report.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from ..models import Product, Specification
from .safety_gate import evaluate_spec_safety

# ---------------------------------------------------------------------------
# 1. Product-type auto-detection
# ---------------------------------------------------------------------------
_PASSIVE_PHRASES = (
    "no electronics",
    "non-electronic",
    "passive design",
    "passive mechanical",
    "no pcb",
    "no firmware",
    "no battery",
    "no microcontroller",
    "no mcu",
    "without electronics",
    "purely mechanical",
    "mechanical only",
    "no software",
    "no electrical",
    "zero electronics",
)

_ELECTRONIC_KEYWORDS = (
    "microcontroller",
    "mcu",
    "stm32",
    "esp32",
    "nrf52",
    "rp2040",
    "pcb",
    "pcba",
    "lithium",
    "li-ion",
    "lipo",
    "battery pack",
    "bluetooth",
    "wi-fi",
    "wifi",
    "zigbee",
    "oled",
    "lcd display",
    "ips lcd",
    "usb-c charging",
    "firmware",
    "accelerometer",
    "speaker driver",
)

_MECHANICAL_KEYWORDS = (
    "injection mold",
    "injection-mold",
    "tritan",
    "o-ring",
    "gasket",
    "mouthpiece",
    "reservoir",
    "threaded cap",
    "screw cap",
    "silicone seal",
    "stainless mesh",
    "nozzle",
    "wick",
    "bubble",
    "bottle",
    "container",
    "tube",
    "housing",
    "snap-fit",
    "baffle",
)


def detect_product_type(spec: Specification) -> str:
    """Classify a Specification as mechanical, electronic, or hybrid."""
    sections = {s.key: (s.body or "") for s in spec.sections.all()}
    hw_text = sections.get("hardware_requirements", "").lower()
    sw_text = sections.get("software_requirements", "").lower()
    ov_text = sections.get("overview", "").lower()
    idea_text = (spec.product.idea or "").lower()
    combined = f"{idea_text}\n{ov_text}\n{hw_text}\n{sw_text}"

    passive_hits = sum(1 for p in _PASSIVE_PHRASES if p in combined)

    bom_text = " ".join(
        f"{b.component} {b.category} {b.description}".lower()
        for b in spec.bom_items.all()
    )
    elec_bom_hits = sum(1 for kw in _ELECTRONIC_KEYWORDS if kw in bom_text)
    elec_text_hits = sum(1 for kw in _ELECTRONIC_KEYWORDS if kw in hw_text)
    mech_hits = sum(1 for kw in _MECHANICAL_KEYWORDS if kw in (combined + " " + bom_text))

    if passive_hits >= 1 and elec_bom_hits == 0:
        return Product.ProductType.MECHANICAL
    if elec_bom_hits == 0 and elec_text_hits <= 1 and mech_hits >= 2:
        return Product.ProductType.MECHANICAL
    if elec_bom_hits >= 1 and mech_hits >= 4:
        return Product.ProductType.HYBRID
    if elec_bom_hits >= 1 or elec_text_hits >= 2:
        return Product.ProductType.ELECTRONIC
    return Product.ProductType.MECHANICAL if mech_hits >= 1 else Product.ProductType.ELECTRONIC


# ---------------------------------------------------------------------------
# 2. Geometry & Internal Volume Parser + Sanity Check
# ---------------------------------------------------------------------------
# Tokens that identify a dimension as belonging to an INTERNAL sub-part
# (airway tube, wick, nozzle, valve, fastener, seal...) rather than the outer body.
_INNER_PART_RE = re.compile(
    r"inner\s+(?:tube|airway|pipe|channel|bore|diameter|sleeve|core)|airway|air\s+tube|ptfe|"
    r"\bwick\b|\bnozzle\b|orifice|capillar|check[-\s]?valve|\bvalve\b|\bscrews?\b|"
    r"o[-\s]?rings?|\bgland\b|\bseat\b|mouthpiece\s+(?:tip|insert)|dowel|\brod\b|\bpin\b|"
    r"\bspring\b|\bmesh\b|\bfilter\b|coaxial\s+tube|dip\s+tube",
    re.IGNORECASE,
)
# Tokens that identify a dimension as the OUTER body / overall envelope.
_OUTER_BODY_RE = re.compile(
    r"outer\s+body|outer\s+tube|outer\s+shell|outer\s+diameter|outer\s+housing|overall|"
    r"\bhousing\b|enclosure|\bbody\b|\bOD\b|external|total\s+length|body\s+length|"
    r"main\s+tube|\bshell\b|\bcasing\b",
    re.IGNORECASE,
)
_OD_TAG_RE = re.compile(r"\bOD\b|outer\s+diameter|\bdia(?:meter|\.)?\b|Ø", re.IGNORECASE)
_LEN_TAG_RE = re.compile(r"\blong\b|\blength\b|\btall\b|\bheight\b|\bL\b", re.IGNORECASE)
_ID_TAG_RE = re.compile(r"\bID\b|inner\s+(?:diameter|bore)|\bbore\b", re.IGNORECASE)
_WALL_TAG_RE = re.compile(r"\bwall\b|thick", re.IGNORECASE)

_NUM = r"(\d+(?:\.\d+)?)"
_PAIR_RE = re.compile(
    _NUM + r"\s*(mm)?\s*([A-Za-zØ.]{0,14}(?:\s+[A-Za-zØ.]{1,14})?)\s*[×xX*]\s*"
    + _NUM + r"\s*(mm)?\s*([A-Za-zØ.]{0,14})",
)
_TRIPLE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*[×xX]\s*(\d+(?:\.\d+)?)\s*(?:mm)?\s*[×xX]\s*(\d+(?:\.\d+)?)\s*mm",
)


def _clause_before(text: str, pos: int, span: int = 60) -> str:
    """Text immediately before pos, limited to the current clause / list item."""
    chunk = text[max(0, pos - span):pos]
    chunk = re.split(r"[.;\n•]|\s[-–—]\s|,\s*(?=[A-Za-z])", chunk)[-1]
    return chunk


def _tag_after(text: str, pos: int) -> str:
    """Short descriptor right after a number (e.g. ' OD', ' long', ' inner bore')."""
    chunk = text[pos:pos + 22]
    chunk = re.split(r"[,;()\n×xX]", chunk)[0]
    return chunk


def _classify_tag(tag: str) -> str:
    if _WALL_TAG_RE.search(tag):
        return "wall"
    if _ID_TAG_RE.search(tag):
        return "id"
    if _OD_TAG_RE.search(tag):
        return "od"
    if _LEN_TAG_RE.search(tag):
        return "length"
    return ""


def _pair_candidates(text: str) -> list[dict[str, Any]]:
    triples = [m.span() for m in _TRIPLE_RE.finditer(text)]
    cands: list[dict[str, Any]] = []
    for m in _PAIR_RE.finditer(text):
        a_raw, a_mm, mid, b_raw, b_mm, b_tag_raw = m.groups()
        # Require the second value to carry a unit (or an OD/length tag) so ratios,
        # thread callouts (M12x1.0) and dates are not mistaken for dimensions.
        mid = (mid or "").strip()
        # 'mid' captures words between a and the × (e.g. "long", "OD", "long ×"?)
        a_tag = _classify_tag(mid) or _classify_tag(_tag_after(text, m.end(1) + (len(a_mm) + 1 if a_mm else 0)))
        b_tag = _classify_tag(b_tag_raw or "")
        if not b_mm and b_tag not in ("od", "length"):
            continue
        # Skip a pair that is part of an A × B × C triple (handled separately).
        if any(s <= m.start() and m.end() <= e + 2 or (m.start() < e and s < m.end() and _inside_triple(text, m, s, e)) for s, e in triples):
            continue
        a, b = float(a_raw), float(b_raw)
        if a <= 0 or b <= 0:
            continue
        before = _clause_before(text, m.start())
        prefix_tag = _classify_tag(before[-18:]) if re.search(r"(?:OD|Ø|diameter)\s*[:=≈~]?\s*$", before, re.I) else ""
        if prefix_tag == "od" and not a_tag:
            a_tag = "od"
        if a_tag in ("wall",) or b_tag in ("wall",):
            continue
        # Inner bore pairs (e.g. "8.6 mm ID × 90 mm") are not the outer body.
        if a_tag == "id" or b_tag == "id":
            continue

        if a_tag == "od" or b_tag == "length":
            od, length = a, b
        elif a_tag == "length" or b_tag == "od":
            length, od = a, b
        else:
            length, od = max(a, b), min(a, b)

        window = before + " " + m.group(0) + " " + _tag_after(text, m.end())
        inner = bool(_INNER_PART_RE.search(before)) or bool(_INNER_PART_RE.search(mid))
        outer = bool(_OUTER_BODY_RE.search(before)) or a_tag in ("od",) or b_tag in ("od",) or prefix_tag == "od"
        explicit = a_tag in ("od", "length") or b_tag in ("od", "length") or bool(prefix_tag)
        score = 0
        if outer:
            score += 4
        if explicit:
            score += 3
        if inner and not (a_tag == "od" or b_tag == "od"):
            score -= 8
        if length <= od:
            score -= 2
        cands.append({
            "od": od, "length": length, "score": score, "inner": inner and not outer,
            "pos": m.start(), "text": window.strip(),
        })
    return cands


def _inside_triple(text: str, m: re.Match, s: int, e: int) -> bool:
    return s <= m.start() and m.start() < e


def _single_labeled(text: str, pattern: str, want: str) -> float | None:
    best: tuple[int, int, float] | None = None
    for idx, m in enumerate(re.finditer(pattern, text, re.IGNORECASE)):
        val = next((g for g in m.groups() if g), None)
        if val is None:
            continue
        before = _clause_before(text, m.start())
        after = _tag_after(text, m.end())
        inner = bool(_INNER_PART_RE.search(before)) or bool(_INNER_PART_RE.search(after)) or bool(_INNER_PART_RE.search(m.group(0)))
        outer = bool(_OUTER_BODY_RE.search(before))
        score = (3 if outer else 0) - (8 if inner and not outer else 0)
        cand = (score, -idx, float(val))
        if best is None or cand > best:
            best = cand
    if best is None or best[0] < 0:
        return None
    return best[2]


_VOL_SKIP_RE = re.compile(
    r"refill|sachet|pouch|bottle|\bpack(?:s|age|aging)?\b|starter|included\s+solution|"
    r"carton|display\s+tray|\btray\b|\bcase\b|per\s+bottle|replacement",
    re.IGNORECASE,
)
_VOL_WORKING_RE = re.compile(
    r"working\s+(?:fill|volume|capacity)|usable|working|fill\s+volume|nominal\s+fill|target\s+fill",
    re.IGNORECASE,
)
_VOL_RESERVOIR_RE = re.compile(
    r"reservoir|tank|chamber|internal\s+volume|capacity|\bgross\b|holds|volume",
    re.IGNORECASE,
)


def _extract_volume_ml(text: str) -> float | None:
    working: list[float] = []
    reservoir: list[float] = []
    other: list[float] = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*m[lL]\b", text):
        val = float(m.group(1))
        if val <= 0:
            continue
        # Immediate descriptor after the unit, stopping before the next number,
        # and the label immediately before it within the same clause.
        after = text[m.end():m.end() + 40]
        after = re.split(r"\d", after, maxsplit=1)[0]
        after = re.split(r"[.;\n]", after, maxsplit=1)[0]
        before = _clause_before(text, m.start(), span=40)
        near = before + " | " + after
        labelled_working = bool(_VOL_WORKING_RE.search(near))
        labelled_res = bool(_VOL_RESERVOIR_RE.search(near))
        if _VOL_SKIP_RE.search(near) and not labelled_working:
            continue
        if labelled_working:
            working.append(val)
        elif labelled_res:
            reservoir.append(val)
        else:
            other.append(val)
    if working:
        return min(working)
    if reservoir:
        # Prefer the gross reservoir capacity when several reservoir figures exist.
        return max(reservoir)
    if other:
        return max(other)
    return None


def extract_geometry_from_spec(spec: Specification) -> dict[str, Any]:
    """Extract outer body dimensions (mm), wall thickness (mm), and claimed volume (mL).

    Prioritizes dimensions explicitly describing the outer body / overall envelope
    (e.g. "100 mm long × 11 mm OD", "11 mm OD × 100 mm") and ignores internal
    sub-part dimensions (inner airway / PTFE tube, wick, nozzle, valve, O-ring,
    screws). Volume ignores refill sachets / bottles / packaging and prefers the
    working fill, then the reservoir capacity.
    """
    sections = {s.key: (s.body or "") for s in spec.sections.all()}
    text = "\n".join([
        spec.product.idea or "",
        sections.get("overview", ""),
        sections.get("hardware_requirements", ""),
        sections.get("manufacturing_requirements", ""),
        sections.get("prototype_requirements", ""),
    ])
    text = text.replace("\u00d7", "×")

    length_mm: float | None = None
    od_mm: float | None = None
    width_mm: float | None = None
    depth_mm: float | None = None
    height_mm: float | None = None
    wall_mm: float | None = None

    m3 = _TRIPLE_RE.search(text)
    if m3:
        width_mm, depth_mm, height_mm = float(m3.group(1)), float(m3.group(2)), float(m3.group(3))

    cands = _pair_candidates(text)
    usable = [c for c in cands if not c["inner"] or c["score"] >= 0]
    if usable:
        best = max(usable, key=lambda c: (c["score"], -c["pos"]))
        # With no 3-axis box, or when the best pair is clearly an outer tube, use it.
        if not m3 or best["score"] > 0:
            length_mm, od_mm = best["length"], best["od"]
            if m3 and best["score"] > 0:
                width_mm = depth_mm = height_mm = None

    if od_mm is None:
        od_mm = _single_labeled(
            text,
            r"(?:outer\s+diameter|\bOD\b|Ø)\s*[:=≈~]?\s*(\d+(?:\.\d+)?)\s*mm"
            r"|(\d+(?:\.\d+)?)\s*mm\s*(?:OD\b|outer\s+diameter)",
            "od",
        )
    if od_mm is None and not m3:
        od_mm = _single_labeled(
            text,
            r"(?:diameter|dia\.?)\s*[:=≈~]?\s*(\d+(?:\.\d+)?)\s*mm"
            r"|(\d+(?:\.\d+)?)\s*mm\s*(?:diameter|dia\b)",
            "od",
        )
    if length_mm is None:
        length_mm = _single_labeled(
            text,
            r"(?:overall\s+length|total\s+length|body\s+length|length|height)\s*[:=≈~]?\s*(\d+(?:\.\d+)?)\s*mm"
            r"|(\d+(?:\.\d+)?)\s*mm\s*(?:long\b|in\s+length|overall\s+length)",
            "length",
        )

    wall_best: tuple[int, float] | None = None
    for m in re.finditer(
        r"wall\s*(?:thickness)?\s*[:=≈~]?\s*(\d+(?:\.\d+)?)\s*mm"
        r"|(\d+(?:\.\d+)?)\s*mm(?:\s+[A-Za-z][A-Za-z\-]*){0,2}\s+wall",
        text,
        re.IGNORECASE,
    ):
        val = float(m.group(1) or m.group(2))
        before = _clause_before(text, m.start())
        inner = bool(_INNER_PART_RE.search(before)) and not bool(_OUTER_BODY_RE.search(before))
        score = -1 if inner else 1
        if wall_best is None or score > wall_best[0]:
            wall_best = (score, val)
    if wall_best is not None:
        wall_mm = wall_best[1]

    claimed_ml = _extract_volume_ml(text)

    return {
        "length_mm": length_mm,
        "od_mm": od_mm,
        "width_mm": width_mm,
        "depth_mm": depth_mm,
        "height_mm": height_mm,
        "wall_mm": wall_mm,
        "claimed_ml": claimed_ml,
    }


def _check_geometry(spec: Specification) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    geo = extract_geometry_from_spec(spec)
    wall = geo["wall_mm"] if geo["wall_mm"] is not None else 1.2
    computed: dict[str, Any] = dict(geo)

    if geo["length_mm"] and geo["od_mm"]:
        L = geo["length_mm"]
        OD = geo["od_mm"]
        ID = max(0.0, OD - 2.0 * wall)
        max_vol_ml = math.pi * ((ID / 2.0) ** 2) * L / 1000.0
        computed["id_mm"] = round(ID, 2)
        computed["max_internal_volume_ml"] = round(max_vol_ml, 2)

        if ID <= 0:
            checks.append({
                "id": "geo_wall_exceeds_od",
                "category": "Geometry & Physics",
                "severity": "fail",
                "title": "Wall thickness exceeds outer diameter",
                "detail": f"OD {OD:.1f} mm with {wall:.2f} mm wall leaves {ID:.2f} mm inner bore.",
                "suggestion": f"Increase OD or reduce wall thickness below {OD / 2.5:.2f} mm.",
            })
        elif geo["claimed_ml"]:
            claimed = geo["claimed_ml"]
            if claimed > max_vol_ml:
                req_len = (claimed * 1000.0) / (math.pi * ((ID / 2.0) ** 2))
                req_id = 2.0 * math.sqrt((claimed * 1000.0) / (math.pi * L * 0.75))
                req_od = req_id + 2.0 * wall
                computed["recommended_od_mm"] = round(req_od, 1)
                computed["required_length_at_current_od_mm"] = round(req_len, 1)
                checks.append({
                    "id": "geo_impossible_volume",
                    "category": "Geometry & Physics",
                    "severity": "fail",
                    "title": f"Physically impossible reservoir volume ({claimed:g} mL vs {max_vol_ml:.2f} mL max)",
                    "detail": (
                        f"A {L:g} × {OD:g} mm cylinder with {wall:g} mm walls has an inner bore of "
                        f"{ID:.2f} mm, giving a maximum internal volume of {max_vol_ml:.2f} mL even if "
                        f"100% empty. It cannot hold the specified {claimed:g} mL reservoir."
                    ),
                    "suggestion": (
                        f"Either increase OD to ~{req_od:.1f} mm (at {L:g} mm length, leaving 25% for "
                        f"cap/mouthpiece/seals), lengthen the tube to ~{req_len:.0f} mm, or reduce "
                        f"reservoir capacity to ≤{max_vol_ml * 0.7:.1f} mL."
                    ),
                })
            elif claimed > max_vol_ml * 0.85:
                checks.append({
                    "id": "geo_tight_volume",
                    "category": "Geometry & Physics",
                    "severity": "warning",
                    "title": f"Tight internal volume headroom ({claimed:g} mL of {max_vol_ml:.2f} mL max)",
                    "detail": (
                        f"Claimed {claimed:g} mL uses {(claimed / max_vol_ml) * 100:.0f}% of total "
                        f"internal cylinder volume ({max_vol_ml:.2f} mL), leaving little room for "
                        f"threads, O-ring glands, mouthpiece, and baffle."
                    ),
                    "suggestion": "Allow at least 20–30% axial length for cap, seals, and nozzle/mouthpiece.",
                })
            else:
                checks.append({
                    "id": "geo_volume_ok",
                    "category": "Geometry & Physics",
                    "severity": "pass",
                    "title": f"Internal volume feasible ({claimed:g} mL fits in {max_vol_ml:.2f} mL bore)",
                    "detail": f"{L:g} × {OD:g} mm (ID {ID:.2f} mm, wall {wall:g} mm) provides {max_vol_ml:.2f} mL max volume.",
                    "suggestion": "",
                })
    elif geo["width_mm"] and geo["depth_mm"] and geo["height_mm"] and geo["claimed_ml"]:
        iw = max(0.0, geo["width_mm"] - 2 * wall)
        id_ = max(0.0, geo["depth_mm"] - 2 * wall)
        ih = max(0.0, geo["height_mm"] - 2 * wall)
        max_vol_ml = (iw * id_ * ih) / 1000.0
        computed["max_internal_volume_ml"] = round(max_vol_ml, 2)
        if geo["claimed_ml"] > max_vol_ml:
            checks.append({
                "id": "geo_impossible_box_volume",
                "category": "Geometry & Physics",
                "severity": "fail",
                "title": f"Impossible container volume ({geo['claimed_ml']:g} mL vs {max_vol_ml:.2f} mL max)",
                "detail": f"Internal box cavity ({iw:.1f}×{id_:.1f}×{ih:.1f} mm) holds at most {max_vol_ml:.2f} mL.",
                "suggestion": "Increase outer dimensions or reduce claimed capacity.",
            })
        else:
            checks.append({
                "id": "geo_box_volume_ok",
                "category": "Geometry & Physics",
                "severity": "pass",
                "title": f"Internal box volume feasible ({geo['claimed_ml']:g} mL <= {max_vol_ml:.2f} mL)",
                "detail": f"Cavity {iw:.1f}×{id_:.1f}×{ih:.1f} mm holds {max_vol_ml:.2f} mL.",
                "suggestion": "",
            })

    return checks, computed


# ---------------------------------------------------------------------------
# 3. Internal Consistency & Mechanical Physics Check
# ---------------------------------------------------------------------------
def _check_consistency(spec: Specification) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    sections = {s.key: (s.body or "") for s in spec.sections.all()}
    full_text = "\n".join([spec.product.idea or ""] + list(sections.values()))
    low = full_text.lower()

    is_blow = any(k in low for k in ("blow-through", "blow through", "exhale", "blowing into", "user blows"))
    mentions_inhale = bool(re.search(r"\binhal(?:e|ation)\s+(?:end|port|mouthpiece|tip)", low))
    if is_blow and mentions_inhale:
        checks.append({
            "id": "consistency_blow_vs_inhale",
            "category": "Internal Consistency",
            "severity": "fail",
            "title": "Contradictory airflow direction (blow-through vs. inhalation end)",
            "detail": "The spec describes a blow-through / exhale device, yet labels the mouthpiece an 'inhalation end'.",
            "suggestion": "Standardize terminology to 'blow-in mouthpiece' and include an anti-backflow / anti-ingestion baffle.",
        })

    has_base_mouthpiece = bool(re.search(r"mouthpiece[^.\n]{0,60}\b(?:base|bottom)\s+end", low))
    has_base_fillcap = bool(re.search(r"(?:fill\s+cap|screw[- ]off\s+cap|refill\s+cap)[^.\n]{0,60}\b(?:base|bottom)\s+end", low))
    if has_base_mouthpiece and has_base_fillcap:
        checks.append({
            "id": "consistency_end_collision",
            "category": "Internal Consistency",
            "severity": "fail",
            "title": "Conflicting end placement (mouthpiece and fill cap both on base end)",
            "detail": "Both the mouthpiece and the screw-off fill cap are assigned to the base end.",
            "suggestion": "Place the mouthpiece on the proximal (mouth) end and the nozzle/mesh or threaded fill cap on the distal end, or define a coaxial threaded collar.",
        })

    has_wick = any(k in low for k in ("wick", "capillary"))
    m_flow = re.search(
        r"(\d+(?:\.\d+)?)\s*m[lL][^.\n]{0,50}?(?:last(?:s|ing)?|for|over|in)\s*(\d+(?:\.\d+)?)\s*(?:min|minute)",
        low,
    )
    if has_wick and m_flow:
        vol_ml = float(m_flow.group(1))
        mins = float(m_flow.group(2))
        if mins > 0:
            rate = vol_ml / mins
            if rate > 0.5:
                checks.append({
                    "id": "physics_wick_flow_rate",
                    "category": "Geometry & Physics",
                    "severity": "warning",
                    "title": f"Unrealistic passive capillary wick flow ({rate:.2f} mL/min)",
                    "detail": (
                        f"Spec implies {vol_ml:g} mL consumed in {mins:g} min ({rate:.2f} mL/min), "
                        f"which exceeds typical passive PP wick capillary delivery (~0.05–0.30 mL/min)."
                    ),
                    "suggestion": "Use a gravity/venturi film-feed channel, metered squeeze bulb, or revise session duration/consumption.",
                })

    return checks


# ---------------------------------------------------------------------------
# 4. Mechanical Factory-Readiness Completeness Check
# ---------------------------------------------------------------------------
def _check_mechanical_completeness(spec: Specification, product_type: str) -> list[dict[str, Any]]:
    if product_type == Product.ProductType.ELECTRONIC:
        return []

    checks: list[dict[str, Any]] = []
    sections = {s.key: (s.body or "") for s in spec.sections.all()}
    mech_text = (
        sections.get("hardware_requirements", "")
        + "\n"
        + sections.get("manufacturing_requirements", "")
        + "\n"
        + sections.get("prototype_requirements", "")
    ).lower()

    required_specs = [
        ("mech_threads", "Thread callouts (e.g. M12×1.0, 20-410)", r"\b(?:m\d+\s*[×x]\s*\d|thread\s+(?:pitch|spec|callout|size)|\d{2}-\d{3}\s*thread|buttress|acme)"),
        ("mech_oring", "O-ring / seal sizing (AS568 dash size & gland)", r"\b(?:as568|o-ring\s+(?:dash|size|gland|groove|id|cs)|gland\s+(?:depth|width)|squeeze\s*%|shore\s+\d+a)"),
        ("mech_tolerances", "Dimensional tolerances (± mm or ISO 2768)", r"(?:±\s*\d|iso\s*2768|\+/-\s*\d)"),
        ("mech_draft", "Injection-mold draft angles (e.g. 1°–2°)", r"\bdraft\s+angle|\d+(?:\.\d+)?\s*°\s*draft"),
        ("mech_wall", "Wall-thickness specification", r"wall\s*(?:thickness)?\s*[:≈~]?\s*\d|\d+(?:\.\d+)?\s*mm\s*wall"),
    ]

    missing = []
    for cid, label, pattern in required_specs:
        if not re.search(pattern, mech_text, re.IGNORECASE):
            missing.append(label)

    if missing:
        checks.append({
            "id": "mech_factory_specs_missing",
            "category": "Factory Readiness",
            "severity": "warning",
            "title": f"Missing {len(missing)} factory-ready mechanical spec detail(s)",
            "detail": "Not explicitly specified: " + "; ".join(missing) + ".",
            "suggestion": "Use 'Fix issues with AI' to add concrete thread specs, O-ring dash/gland sizes, tolerances, and mold draft angles.",
        })
    else:
        checks.append({
            "id": "mech_factory_specs_ok",
            "category": "Factory Readiness",
            "severity": "pass",
            "title": "Factory-ready mechanical callouts present",
            "detail": "Spec includes threads, O-ring/seal sizing, dimensional tolerances, draft angles, and wall thickness.",
            "suggestion": "",
        })
    return checks


# ---------------------------------------------------------------------------
# 5. Programmatic Per-Unit BOM Math Check
# ---------------------------------------------------------------------------
_PACK_PATTERNS = (
    re.compile(r"\b(\d{1,4})\s*[- ]?(?:unit|pc|pcs|piece|count|ct|pack)\s*(?:tray|box|carton|case|display|inner|master|shipper|pack)", re.IGNORECASE),
    re.compile(r"(?:tray|box|carton|case|display|shipper|pack)\s*(?:of|for|\(|@)?\s*(\d{1,4})\s*(?:unit|pc|pcs|piece)?", re.IGNORECASE),
    re.compile(r"\b1\s*/\s*(\d{1,4})\b", re.IGNORECASE),
    re.compile(r"\bper\s+(\d{1,4})\s*(?:unit|pc|pcs)", re.IGNORECASE),
)

_PACKAGING_WORDS = ("tray", "carton", "master", "case", "display box", "inner box", "shipper", "pallet")


def _extract_pack_divisor(text: str) -> int | None:
    for pat in _PACK_PATTERNS:
        m = pat.search(text)
        if m:
            n = int(m.group(1))
            if 2 <= n <= 1000:
                return n
    return None


def _check_bom_math(spec: Specification) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    items = list(spec.bom_items.all())
    reported_total = Decimal("0.00")
    corrected_total = Decimal("0.00")
    flagged_lines: list[dict[str, Any]] = []

    for item in items:
        line_total = (item.unit_cost * item.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        reported_total += line_total
        combined = f"{item.component} {item.description} {item.category}"
        low = combined.lower()
        divisor = _extract_pack_divisor(combined)
        is_pack_item = any(w in low for w in _PACKAGING_WORDS)

        if divisor and is_pack_item and divisor >= 4 and item.unit_cost >= Decimal("0.35") and "amortized" not in low and "allocated" not in low:
            amortized_unit = (item.unit_cost / Decimal(divisor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            corrected_line = (amortized_unit * item.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            corrected_total += corrected_line
            flagged_lines.append({
                "component": item.component,
                "divisor": divisor,
                "reported_cost": float(line_total),
                "corrected_cost": float(corrected_line),
                "overstatement": float(line_total - corrected_line),
            })
        else:
            corrected_total += line_total

    overstatement = (reported_total - corrected_total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    bom_summary = {
        "reported_bom_total": float(reported_total),
        "corrected_bom_total": float(corrected_total),
        "overstatement": float(overstatement),
        "flagged_lines": flagged_lines,
    }

    if flagged_lines and overstatement > Decimal("0.05"):
        parts = [
            f"{fl['component']} (${fl['reported_cost']:.2f} full {fl['divisor']}-unit pack → ${fl['corrected_cost']:.2f}/unit)"
            for fl in flagged_lines
        ]
        checks.append({
            "id": "bom_pack_overcount",
            "category": "BOM Math",
            "severity": "fail",
            "title": f"BOM overstates per-unit cost by ${overstatement:.2f} (pack/carton not divided)",
            "detail": (
                f"Reported BOM is ${reported_total:.2f}/unit, but true per-unit BOM is "
                f"~${corrected_total:.2f}/unit. Un-divided packaging lines: " + "; ".join(parts) + "."
            ),
            "suggestion": "Divide tray/carton costs by their pack count (e.g. 1/12 tray, 1/48 master carton) so BOM reflects true per-unit cost.",
        })
    elif items:
        checks.append({
            "id": "bom_math_ok",
            "category": "BOM Math",
            "severity": "pass",
            "title": f"BOM per-unit math verified (${reported_total:.2f}/unit across {len(items)} items)",
            "detail": "No un-divided multi-unit tray or master carton costs detected.",
            "suggestion": "",
        })

    return checks, bom_summary


# ---------------------------------------------------------------------------
# 6. Universal Safety & Misuse-Prevention Gate Check
# ---------------------------------------------------------------------------
def _check_safety_and_misuse(spec: Specification) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    sections = [s.body or "" for s in spec.sections.all()]
    features = [f"{f.name} {f.description}" for f in spec.features.all()]
    bom = [f"{b.component} {b.category} {b.description}" for b in spec.bom_items.all()]
    full_text = "\n".join([spec.product.idea or ""] + sections + features + bom)

    safety = evaluate_spec_safety(spec.product, full_text)
    checks: list[dict[str, Any]] = []

    if not safety["hazards"]:
        checks.append({
            "id": "safety_gate_none",
            "category": "Safety & Misuse-Prevention",
            "severity": "pass",
            "title": "No high-risk physical misuse hazard classes triggered",
            "detail": "Baseline non-toxic materials and rounded-edge guidance applies.",
            "suggestion": "",
        })
        return checks, safety

    for haz in safety["hazards"]:
        total = len(haz["safeguards"])
        missing_titles = [s["title"] for s in haz["safeguards"] if not s["passed"]]

        if haz["status"] == "pass":
            checks.append({
                "id": f"safety_{haz['key']}_ok",
                "category": "Safety & Misuse-Prevention",
                "severity": "pass",
                "title": f"{haz['name']}: all {total} mandatory safeguards present",
                "detail": f"Foreseeable misuse mitigated: {haz['misuse']}",
                "suggestion": "",
            })
        else:
            severity = "fail" if haz["status"] == "fail" else "warning"
            bullet_fixes = "; ".join(haz["missing_items"])
            checks.append({
                "id": f"safety_{haz['key']}_missing",
                "category": "Safety & Misuse-Prevention",
                "severity": severity,
                "title": f"{haz['name']}: missing {len(missing_titles)}/{total} safeguard(s) ({', '.join(missing_titles)})",
                "detail": f"Foreseeable misuse: {haz['misuse']}",
                "suggestion": f"Add mandatory physical safeguards to the spec & BOM: {bullet_fixes}",
            })

    return checks, safety


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def validate_specification(spec: Specification, save: bool = True) -> dict[str, Any]:
    """Run all deterministic engineering checks and persist to spec.validation_report."""
    product_type = spec.product.product_type or detect_product_type(spec)
    checks: list[dict[str, Any]] = []

    geo_checks, geometry = _check_geometry(spec)
    checks.extend(geo_checks)
    checks.extend(_check_consistency(spec))
    checks.extend(_check_mechanical_completeness(spec, product_type))
    bom_checks, bom_math = _check_bom_math(spec)
    checks.extend(bom_checks)
    safety_checks, safety_report = _check_safety_and_misuse(spec)
    checks.extend(safety_checks)

    fails = sum(1 for c in checks if c["severity"] == "fail")
    warnings = sum(1 for c in checks if c["severity"] == "warning")
    passes = sum(1 for c in checks if c["severity"] == "pass")

    if fails > 0:
        overall = "fail"
    elif warnings > 0:
        overall = "warning"
    else:
        overall = "pass"

    report = {
        "status": overall,
        "product_type": product_type,
        "counts": {"fail": fails, "warning": warnings, "pass": passes},
        "geometry": geometry,
        "bom_math": bom_math,
        "safety": safety_report,
        "checks": checks,
    }

    if save:
        spec.validation_report = report
        spec.save(update_fields=["validation_report"])
    return report
