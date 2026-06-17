"""Product Architecture Engine (Design V3 — Step 0).

Two modes:
  1. Template-driven (preferred): user picks a hardcoded structural template
     from templates_library.py. Regions are defined BEFORE component placement;
     components are fitted INTO those regions.
  2. LLM-generated (fallback): call the LLM to produce architecture options
     when no template matches.

The selected architecture drives:
  - Structural regions (where components must live)
  - Ergonomic dimension targets
  - Form factor identity cues (visual language / category cues)
"""

from __future__ import annotations

from specs.llm import get_provider

from .models import ProductArchitecture
from . import templates_library as tlib


def _component_hash(project) -> str:
    from .design import _component_hash as ch
    return ch(project)


def get_current(project) -> ProductArchitecture | None:
    return getattr(project, "product_architecture", None)


def is_stale(project) -> bool:
    arch = get_current(project)
    if not arch:
        return True
    return arch.component_hash != _component_hash(project)


def generate(project, user) -> ProductArchitecture:
    """Call LLM to detect category and generate architecture options."""
    from .design import _build_components_context

    components_data = _build_components_context(project)
    provider = get_provider()

    data = provider.generate_product_architectures(
        product_idea=str(project.idea or ""),
        components_data=components_data,
    )

    comp_hash = _component_hash(project)

    arch, _ = ProductArchitecture.objects.update_or_create(
        project=project,
        defaults={
            "category": data.get("category", "handheld"),
            "category_display": data.get("category_display", "Handheld Device"),
            "architecture_options": data.get("architectures", []),
            "selected_option_index": None,
            "component_hash": comp_hash,
            "generated_by": user,
        },
    )
    return arch


def apply_template(project, template_key: str, user) -> ProductArchitecture:
    """Apply a hardcoded architecture template (no LLM required).

    Runs component fit analysis immediately so the UI can show warnings.
    Clears any previously LLM-generated selection so the template takes over.
    """
    template = tlib.get_template(template_key)
    if not template:
        raise ValueError(f"Unknown architecture template: {template_key!r}")

    fit = tlib.fit_components(template, project)
    summary = fit.pop("_summary", {})

    region_assignments = {
        rk: {
            "region_key": rk,
            "label": v["region"].label,
            "component": v["component"],
            "fits": v["fits"],
            "notes": v["notes"],
            "required": v["region"].required,
        }
        for rk, v in fit.items()
    }

    dims = tlib.compute_dimensions_from_template(template, project)
    comp_hash = _component_hash(project)

    arch, _ = ProductArchitecture.objects.update_or_create(
        project=project,
        defaults={
            "category": template.category,
            "category_display": template.category_display,
            "template_key": template_key,
            "region_assignments": region_assignments,
            "fit_analysis": {**summary, "dimensions": dims},
            "architecture_options": [],
            "selected_option_index": None,
            "component_hash": comp_hash,
            "generated_by": user,
        },
    )
    return arch


def select_option(project, option_index: int) -> ProductArchitecture:
    """Select one architecture option by index."""
    arch = get_current(project)
    if not arch:
        raise ValueError("No architecture generated for this project yet.")
    if option_index < 0 or option_index >= len(arch.architecture_options):
        raise ValueError(f"Architecture option {option_index} out of range.")
    arch.selected_option_index = option_index
    arch.save(update_fields=["selected_option_index", "updated_at"])
    return arch


def get_architecture_summary(project) -> str:
    """Return a concise text summary of the selected architecture for LLM prompts."""
    arch = get_current(project)
    if not arch or not arch.has_selection:
        return ""

    # Template-driven path
    if arch.has_template:
        template = tlib.get_template(arch.template_key)
        if not template:
            return ""
        lines = [
            f"Architecture Template: {template.name} ({template.category_display})",
            f"Description: {template.description}",
            f"Grip zone: {template.grip_zone}",
            f"Nominal dimensions: {template.nominal_w_mm}W × "
            f"{template.nominal_h_mm}H × {template.nominal_d_mm}D mm",
            "Structural regions (components must fit within these zones):",
        ]
        for region in template.regions:
            req = "required" if region.required else "optional"
            lines.append(f"  [{req}] {region.label}: {region.notes or 'no extra notes'}")
        dims = (arch.fit_analysis or {}).get("dimensions", {})
        if dims:
            lines.append(
                f"Adjusted dimensions from component fit: "
                f"{dims.get('width_mm')}W × {dims.get('height_mm')}H × {dims.get('depth_mm')}D mm"
            )
        lines.append(f"Visual identity cues: {', '.join(template.identity_cues)}")
        return "\n".join(lines)

    # LLM-generated path (legacy)
    opt = arch.selected_option
    if not opt:
        return ""

    lines = [
        f"Architecture: {opt.get('name', '')} ({arch.category_display})",
        f"Form factor: {opt.get('form_factor', '')}",
        f"Grip: {opt.get('grip_type', '')} at {opt.get('grip_location', '')}",
        f"Operating posture: {opt.get('operating_posture', '')}",
    ]

    placement = opt.get("component_placement_strategy") or {}
    if placement:
        lines.append("Component placement strategy:")
        for comp, where in placement.items():
            lines.append(f"  {comp}: {where}")

    ergo = opt.get("ergonomics") or {}
    if ergo:
        lines.append(
            f"Target dimensions: {ergo.get('target_width_mm')}W × "
            f"{ergo.get('target_depth_mm')}D × {ergo.get('target_height_mm')}H mm, "
            f"~{ergo.get('target_weight_g')} g"
        )
        if ergo.get("notes"):
            lines.append(f"Ergonomics: {ergo['notes']}")

    zones = opt.get("interaction_zones") or {}
    if zones:
        lines.append("Interaction zones:")
        for zone, desc in zones.items():
            lines.append(f"  {zone}: {desc}")

    return "\n".join(lines)
