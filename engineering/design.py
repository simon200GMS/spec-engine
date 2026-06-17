"""Product Design Concept generation service.

Reads all selected hardware components with their physical dimensions from the
project, calls the LLM to generate 2–3 physically realistic product design
concepts, and saves each as a ProductDesignConcept.

The selected concept is the source of truth for enclosure generation: when a
concept is selected, enclosure.py builds its specs from the concept's placement
data rather than calling the LLM again.

When a hardware component changes, flag_stale_concepts() marks any selected
concepts as stale so engineers know to regenerate.
"""

from __future__ import annotations

import hashlib

from specs.llm import get_provider

from .models import ProductDesignConcept


# ---------------------------------------------------------------------------
# Context builders
# ---------------------------------------------------------------------------

def _spec_section(project, key: str) -> str:
    spec = getattr(project, "specification", None)
    if not spec:
        return ""
    section = spec.sections.filter(key=key).first()
    return section.body if section else ""


def _build_components_context(project) -> str:
    """Build a detailed, dimension-rich component list for the LLM prompt."""
    lines = []
    for pc in project.components.select_related("component").order_by("category"):
        comp = pc.component
        name = pc.display_name
        cat = pc.get_category_display()
        attrs = (comp.attributes or {}) if comp else {}

        # Physical dimension keys to surface prominently
        dim_keys = [
            "width_mm", "height_mm", "depth_mm", "diameter_mm", "length_mm",
            "thickness_mm", "size_mm", "dimensions", "pcb_width_mm", "pcb_height_mm",
        ]
        dims = [f"{k}={attrs[k]}" for k in dim_keys if k in attrs]

        extras = []
        if comp:
            if comp.capacity_mah:
                extras.append(f"capacity={comp.capacity_mah} mAh")
            if comp.power_draw_ma:
                extras.append(f"draw={comp.power_draw_ma} mA")
            if comp.voltage:
                extras.append(f"voltage={comp.voltage}")
        for k, v in attrs.items():
            if k not in dim_keys:
                extras.append(f"{k}={v}")

        dim_str = ", ".join(dims) if dims else "dimensions not specified in catalog"
        extra_str = f" | {', '.join(extras)}" if extras else ""
        qty_str = f" ×{pc.quantity}" if pc.quantity > 1 else ""

        lines.append(f"  [{cat}] {name}{qty_str}: {dim_str}{extra_str}")

    return "\n".join(lines) if lines else "  No components selected yet."


def _cost_summary(project) -> str:
    spec = getattr(project, "specification", None)
    if not spec:
        return "Not specified."
    lines = list(spec.cost_lines.values_list("label", "amount", "basis")[:8])
    if not lines:
        return "Not specified."
    return "; ".join(f"{l}: ${a} ({b})" for l, a, b in lines)


def _component_hash(project) -> str:
    """Short hash of selected components — used to detect staleness after swaps."""
    parts = []
    for pc in project.components.order_by("category"):
        parts.append(f"{pc.category}:{pc.display_name}:{pc.quantity}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate(project, user) -> list[ProductDesignConcept]:
    """Call the LLM and save 3–5 design concepts to the database.

    Automatically generates or reuses an InternalLayoutPlan first, then
    passes layout data to the concept generator for physically grounded output.
    Returns the list of saved ProductDesignConcept instances.
    """
    from . import layout as layout_service

    provider = get_provider()

    # Step 1: ensure we have a current internal layout plan
    layout = None
    try:
        layout = layout_service.generate(project, user)
    except Exception:
        layout = layout_service.get_current(project)

    # Build layout summary for the concept prompt
    layout_summary = ""
    if layout:
        layout_summary = (
            f"Estimated envelope: {layout.dimensions_str}. "
            f"Space utilization: {layout.space_utilization_pct:.0f}%. "
            f"{layout.layout_notes}"
        )

    components_data = _build_components_context(project)
    spec_summary = _spec_section(project, "overview")[:800] or "No specification yet."
    cost_target = _cost_summary(project)
    manufacturing_method = _spec_section(project, "manufacturing_requirements")[:500] or "Not specified."
    safety_requirements = _spec_section(project, "compliance")[:500] or "Not specified."
    comp_hash = _component_hash(project)

    from . import architecture as arch_service
    architecture_summary = arch_service.get_architecture_summary(project)

    concepts_data = provider.generate_design_concepts(
        product_idea=project.idea,
        spec_summary=spec_summary,
        components_data=components_data,
        cost_target=cost_target,
        manufacturing_method=manufacturing_method,
        safety_requirements=safety_requirements,
        layout_summary=layout_summary,
        architecture_summary=architecture_summary,
    )

    saved = []
    for item in concepts_data:
        c = ProductDesignConcept(
            project=project,
            layout_plan=layout,
            name=item.get("name", "Concept"),
            style=item.get("style", ""),
            rationale=item.get("rationale", ""),
            front_layout=item.get("front_layout", ""),
            back_layout=item.get("back_layout", ""),
            side_layout=item.get("side_layout", ""),
            component_placement=item.get("component_placement", {}),
            button_placement=item.get("button_placement", []),
            speaker_placement=item.get("speaker_placement", {}),
            screen_placement=item.get("screen_placement", {}),
            port_placement=item.get("port_placement", []),
            battery_door=item.get("battery_door", {}),
            pcb_mounting=item.get("pcb_mounting", []),
            screw_bosses=item.get("screw_bosses", []),
            outer_width_mm=float(item.get("outer_width_mm", 110)),
            outer_depth_mm=float(item.get("outer_depth_mm", 65)),
            outer_height_mm=float(item.get("outer_height_mm", 38)),
            wall_mm=float(item.get("wall_mm", 2.5)),
            material_suggestion=item.get("material_suggestion", ""),
            manufacturing_notes=item.get("manufacturing_notes", ""),
            component_hash=comp_hash,
            generated_by=user,
        )
        c.save()
        saved.append(c)

    return saved


def get_selected_concept(project) -> ProductDesignConcept | None:
    return project.design_concepts.filter(is_selected=True).first()


def select_concept(project, concept_id: int) -> ProductDesignConcept:
    """Mark one concept as selected; deselect all others for this project."""
    project.design_concepts.all().update(is_selected=False, is_stale=False)
    c = project.design_concepts.get(pk=concept_id)
    c.is_selected = True
    c.is_stale = False
    c.save()
    return c


def flag_stale_concepts(project, reason: str) -> int:
    """Mark all selected concepts stale after a component change.

    Returns the number of concepts flagged. Call this from services.change_component().
    """
    updated = project.design_concepts.filter(is_selected=True).update(
        is_stale=True,
        stale_reason=reason,
    )
    return updated


def concept_to_enclosure_specs(concept: ProductDesignConcept) -> dict:
    """Convert a selected ProductDesignConcept into enclosure.py's specs dict format.

    This is the bridge between industrial design and mechanical engineering:
    the concept's placement data drives the OpenSCAD/STL generator instead of
    an independent LLM call.
    """
    cutouts = []

    for btn in (concept.button_placement or []):
        r = btn.get("diameter_mm", 10)
        cutouts.append({
            "name": btn.get("name", "Button"),
            "face": btn.get("face", "front"),
            "type": "circle" if btn.get("shape", "circle") == "circle" else "rect",
            "x_pct": btn.get("x_pct", 0.5),
            "y_pct": btn.get("y_pct", 0.5),
            "width_mm": r,
            "height_mm": r,
            "notes": "",
        })

    spk = concept.speaker_placement or {}
    if spk:
        cutouts.append({
            "name": "Speaker grille",
            "face": spk.get("face", "front"),
            "type": "grille",
            "x_pct": spk.get("x_pct", 0.5),
            "y_pct": spk.get("y_pct", 0.6),
            "width_mm": spk.get("width_mm", 36),
            "height_mm": spk.get("height_mm", 14),
            "notes": spk.get("type", "grille"),
        })

    scr = concept.screen_placement or {}
    if scr:
        cutouts.append({
            "name": "Display",
            "face": scr.get("face", "front"),
            "type": "rect",
            "x_pct": scr.get("x_pct", 0.5),
            "y_pct": scr.get("y_pct", 0.3),
            "width_mm": scr.get("width_mm", 25),
            "height_mm": scr.get("height_mm", 15),
            "notes": scr.get("type", "display"),
        })

    for port in (concept.port_placement or []):
        cutouts.append({
            "name": port.get("name", "Port"),
            "face": port.get("face", "bottom"),
            "type": "circle" if port.get("width_mm", 9) == port.get("height_mm", 3.5) else "rect",
            "x_pct": port.get("x_pct", 0.5),
            "y_pct": port.get("y_pct", 0.5),
            "width_mm": port.get("width_mm", 9),
            "height_mm": port.get("height_mm", 3.5),
            "notes": "",
        })

    return {
        "shape": "handheld",
        "width_mm": concept.outer_width_mm,
        "depth_mm": concept.outer_depth_mm,
        "height_mm": concept.outer_height_mm,
        "wall_mm": concept.wall_mm,
        "description": f"{concept.name} — {concept.style}",
        "cutouts": cutouts,
        "print_notes": concept.manufacturing_notes or concept.material_suggestion or "",
        "_concept_id": concept.pk,
        "_concept_name": concept.name,
    }
