"""Product Architecture Engine (Design V3 — Step 0).

Detects the product category from the idea + hardware components, then
generates a set of usage-first architecture options for the engineer to choose
from. The selected architecture drives:
  - Where every component must live (component_placement_strategy)
  - Ergonomic dimension targets (ergonomics block)
  - Form factor identity cues (visual_identity / category_cues)

The layout (Step 1) and design concepts (Step 2) are generated only after an
architecture is selected, so they are constrained by usage paradigm, not by an
arbitrary rectangular envelope.
"""

from __future__ import annotations

from specs.llm import get_provider

from .models import ProductArchitecture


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
