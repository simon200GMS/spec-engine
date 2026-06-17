"""Internal Component Layout Plan generation (Design V2 — Step 1).

Analyses component dimensions and generates a structured internal layout:
component positions, mounting requirements, clearances, and the minimum
enclosure envelope. This layout feeds Step 2 (concept generation) and
Step 5 (enclosure CAD generation).
"""

from __future__ import annotations

from specs.llm import get_provider

from .models import InternalLayoutPlan


def _component_hash(project) -> str:
    from .design import _component_hash as ch
    return ch(project)


def get_current(project) -> InternalLayoutPlan | None:
    return getattr(project, "internal_layout", None)


def is_stale(project) -> bool:
    plan = get_current(project)
    if not plan:
        return True
    return plan.component_hash != _component_hash(project)


def generate(project, user) -> InternalLayoutPlan:
    """Call LLM to generate an internal component layout plan and persist it."""
    from . import architecture as arch_service
    from .design import _build_components_context

    components_data = _build_components_context(project)
    architecture_summary = arch_service.get_architecture_summary(project)
    provider = get_provider()

    layout_data = provider.generate_internal_layout(
        product_idea=str(project.idea or ""),
        components_data=components_data,
        architecture_summary=architecture_summary,
    )

    comp_hash = _component_hash(project)

    # When a template is applied, use its derived dimensions as the floor
    template_dims = {}
    arch = arch_service.get_current(project)
    if arch and arch.has_template:
        template_dims = (arch.fit_analysis or {}).get("dimensions", {})

    plan, _ = InternalLayoutPlan.objects.update_or_create(
        project=project,
        defaults={
            "component_positions": layout_data.get("component_positions", {}),
            "mounting_requirements": layout_data.get("mounting_requirements", []),
            "internal_clearances": layout_data.get("internal_clearances", {}),
            "estimated_width_mm": max(
                float(layout_data.get("estimated_width_mm", 80)),
                float(template_dims.get("width_mm", 0)),
            ),
            "estimated_depth_mm": max(
                float(layout_data.get("estimated_depth_mm", 30)),
                float(template_dims.get("depth_mm", 0)),
            ),
            "estimated_height_mm": max(
                float(layout_data.get("estimated_height_mm", 140)),
                float(template_dims.get("height_mm", 0)),
            ),
            "space_utilization_pct": float(layout_data.get("space_utilization_pct", 0)),
            "layout_notes": layout_data.get("layout_notes", ""),
            "component_hash": comp_hash,
            "generated_by": user,
        },
    )

    # Flag all existing design concepts as stale — layout changed
    project.design_concepts.filter(is_selected=True).update(
        is_stale=True,
        stale_reason="Internal layout was regenerated — component positions may have changed.",
    )

    return plan
