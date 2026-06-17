"""Concept confidence scoring and packaging volume analysis (Design V2)."""

from __future__ import annotations


def compute_confidence_score(concept, layout=None) -> dict:
    """Score a design concept 0-100 across 4 dimensions."""
    breakdown = {}

    # 1. Component fit — concept envelope vs layout envelope
    if layout:
        lv = layout.estimated_width_mm * layout.estimated_depth_mm * layout.estimated_height_mm
        cv = concept.outer_width_mm * concept.outer_depth_mm * concept.outer_height_mm
        ratio = cv / lv if lv > 0 else 1.3
        if 1.1 <= ratio <= 1.5:
            fit = 95
        elif 0.9 <= ratio < 1.1:
            fit = 65   # too tight — assembly will be hard
        elif 1.5 < ratio <= 2.0:
            fit = 80   # a bit of wasted space
        elif ratio > 2.0:
            fit = 45   # much too large for components
        else:
            fit = 30   # concept is smaller than components!
    else:
        fit = 70
    breakdown["Component Fit"] = fit

    # 2. Space utilization — 60-80% is ideal for consumer electronics
    util = layout.space_utilization_pct if layout else 65
    if 60 <= util <= 80:
        util_s = 95
    elif 50 <= util < 60:
        util_s = 80
    elif 80 < util <= 88:
        util_s = 72   # getting tight
    elif util > 88:
        util_s = 45   # no room for assembly / tolerances
    else:
        util_s = 65   # too much dead space
    breakdown["Space Utilization"] = util_s

    # 3. Manufacturing complexity — fewer unique features = simpler tooling
    n_btn = len(concept.button_placement or [])
    n_port = len(concept.port_placement or [])
    has_door = bool(concept.battery_door)
    penalty = n_btn * 3 + n_port * 5 + (15 if has_door else 0)
    mfg = max(30, 100 - penalty)
    breakdown["Manufacturing"] = mfg

    # 4. Ergonomics — depth, aspect ratio, grip width
    w = concept.outer_width_mm
    d = concept.outer_depth_mm
    h = concept.outer_height_mm
    # Depth: 15-35mm ideal for one-handed grip
    depth_s = 100 if 15 <= d <= 35 else max(30, 100 - abs(d - 25) * 3)
    # Aspect ratio: longest/shortest ≈ 1.5-3.0
    longest, shortest = sorted([w, h], reverse=True)[:2]
    ar = longest / max(shortest, 1)
    ar_s = 100 if 1.5 <= ar <= 3.0 else max(40, 100 - abs(ar - 2.2) * 22)
    # Grip width: 40-80mm feels natural
    grip_s = 100 if 40 <= min(w, h) <= 80 else max(50, 100 - abs(min(w, h) - 60) * 2)
    ergo = round((depth_s + ar_s + grip_s) / 3)
    breakdown["Ergonomics"] = ergo

    weights = {"Component Fit": 0.30, "Space Utilization": 0.25, "Manufacturing": 0.20, "Ergonomics": 0.25}
    total = round(sum(breakdown[k] * weights[k] for k in weights))
    grade = "A" if total >= 85 else "B" if total >= 70 else "C" if total >= 55 else "D"
    color = {"A": "#22c55e", "B": "#3b82f6", "C": "#f59e0b", "D": "#ef4444"}[grade]

    return {"total": total, "grade": grade, "color": color, "breakdown": breakdown}


def _component_vol_mm3(pc) -> float:
    """Compute volume in mm³ for a ProjectComponent from its attributes."""
    comp = pc.component
    attrs = (comp.attributes or {}) if comp else {}

    def _f(*keys):
        for k in keys:
            v = attrs.get(k)
            if v:
                try:
                    return float(v)
                except (TypeError, ValueError):
                    pass
        return 0.0

    w = _f("width_mm", "pcb_width_mm", "size_mm")
    h = _f("height_mm", "pcb_height_mm", "size_mm")
    d = _f("depth_mm", "thickness_mm", "height_mm")

    if not w or not h:
        dia = _f("diameter_mm")
        if dia:
            w = w or dia
            h = h or dia

    if comp and not d:
        if "speaker" in pc.get_category_display().lower():
            d = w * 0.25
        elif "battery" in pc.get_category_display().lower():
            d = _f("depth_mm", "thickness_mm") or 5.0
        else:
            d = min(w, h) * 0.3 if w and h else 0

    if not (w and h and d):
        return 0.0

    qty = pc.quantity or 1
    return w * h * d * qty


def compute_packaging_analysis(project, layout) -> dict | None:
    """Compute actual volume utilization from real component dimensions.

    Returns breakdown by component category, plus Used / Unused / Total.
    """
    if not layout:
        return None

    wall = float((layout.internal_clearances or {}).get("min_wall_mm", 2.5))
    iw = max(1.0, layout.estimated_width_mm - wall * 2)
    id_ = max(1.0, layout.estimated_depth_mm - wall * 2)
    ih = max(1.0, layout.estimated_height_mm - wall * 2)
    cavity_vol = iw * id_ * ih
    if cavity_vol <= 0:
        return None

    colors = [
        "#3b82f6", "#22c55e", "#f59e0b", "#a855f7",
        "#06b6d4", "#ec4899", "#84cc16",
    ]

    cat_vols: dict[str, float] = {}
    for pc in project.components.select_related("component").all():
        vol = _component_vol_mm3(pc)
        if vol > 0:
            cat = pc.get_category_display()
            cat_vols[cat] = cat_vols.get(cat, 0) + vol

    total_comp = sum(cat_vols.values())
    free_vol = max(0.0, cavity_vol - total_comp)

    items = []
    for i, (cat, vol) in enumerate(cat_vols.items()):
        items.append({
            "cat": cat,
            "vol_mm3": round(vol),
            "vol_cm3": round(vol / 1000, 1),
            "pct": round(vol / cavity_vol * 100, 1),
            "color": colors[i % len(colors)],
        })

    items.append({
        "cat": "Free space",
        "vol_mm3": round(free_vol),
        "vol_cm3": round(free_vol / 1000, 1),
        "pct": round(free_vol / cavity_vol * 100, 1),
        "color": "#374151",
    })

    utilized_pct = round(total_comp / cavity_vol * 100, 1) if cavity_vol else 0

    return {
        "items": items,
        "cavity_vol_cm3": round(cavity_vol / 1000, 1),
        "used_vol_cm3": round(total_comp / 1000, 1),
        "free_vol_cm3": round(free_vol / 1000, 1),
        "utilized_pct": utilized_pct,
        "has_real_data": total_comp > 0,
    }
