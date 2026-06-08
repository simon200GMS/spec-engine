"""AI Engineering Assistant.

Builds a context summary of the current project (spec + selected components +
BOM) and asks the configured LLM provider for recommendations. A few intents
(notably battery-life) are computed deterministically in Python so the answer is
grounded in real numbers regardless of which provider is active.
"""

from __future__ import annotations

from decimal import Decimal

from specs.llm import get_provider

from .models import AssistantMessage, AssistantThread, ComponentCategory

ASSISTANT_SYSTEM = """\
You are a senior hardware/firmware engineer acting as an assistant inside a
product development workspace. You are given a summary of the current project —
its specification, the components currently selected, and the bill of materials.

Answer the engineer's question with concrete, actionable recommendations grounded
in the project data provided. Prefer specific part classes, realistic costs, and
clear trade-offs. Be concise (a few short paragraphs or a tight bullet list). If
you suggest a component change, state the reason and the expected impact on cost,
power, or risk.
"""

SUGGESTED_PROMPTS = [
    "Find a lower-cost component",
    "Estimate battery life",
    "Suggest alternative microcontrollers",
    "How can I reduce manufacturing cost?",
    "Recommend display options",
    "Check component compatibility",
]


def build_project_context(project) -> str:
    """A compact text summary of the project for the model."""
    lines = [f"PROJECT: {project.title or project}", f"Idea: {project.idea}"]

    spec = getattr(project, "specification", None)
    if spec:
        lines.append(
            f"Target volume: {spec.target_unit_volume}/yr; "
            f"spec est. unit cost: {spec.amortized_unit_cost} {spec.currency}"
        )
        overview = spec.sections.filter(key="overview").first()
        if overview:
            lines.append(f"Overview: {overview.body[:400]}")

    components = list(project.components.all())
    if components:
        lines.append("\nSELECTED COMPONENTS:")
        for c in components:
            extra = []
            comp = c.component
            if comp and comp.power_draw_ma:
                extra.append(f"{comp.power_draw_ma} mA")
            if comp and comp.capacity_mah:
                extra.append(f"{comp.capacity_mah} mAh")
            suffix = f" ({', '.join(extra)})" if extra else ""
            lines.append(
                f"- {c.get_category_display()}: {c.display_name} "
                f"@ {c.unit_cost} x{c.quantity}{suffix}"
            )

    bom = list(project.bom_lines.all())
    if bom:
        total = sum((b.line_total for b in bom), Decimal("0"))
        lines.append(f"\nBOM: {len(bom)} lines, unit total ≈ {total}")
        for b in bom[:20]:
            lines.append(f"- {b.name} ({b.get_category_display()}) {b.quantity}x @ {b.unit_cost}")

    return "\n".join(lines)


def estimate_battery_life(project) -> dict | None:
    """Deterministic battery-life estimate from selected battery + draws.

    Returns None if we don't have enough data (no battery capacity).
    """
    battery = project.components.filter(category=ComponentCategory.BATTERY).first()
    capacity = None
    if battery and battery.component and battery.component.capacity_mah:
        capacity = battery.component.capacity_mah
    if not capacity:
        return None

    total_draw = Decimal("0")
    contributors = []
    for c in project.components.all():
        comp = c.component
        if comp and comp.power_draw_ma:
            draw = comp.power_draw_ma * c.quantity
            total_draw += draw
            contributors.append((c.get_category_display(), draw))
    if total_draw <= 0:
        return None

    hours = Decimal(capacity) / total_draw
    # Rough real-world derating (efficiency, aging).
    realistic = hours * Decimal("0.8")
    return {
        "capacity_mah": capacity,
        "total_draw_ma": total_draw.quantize(Decimal("0.1")),
        "ideal_hours": hours.quantize(Decimal("0.1")),
        "realistic_hours": realistic.quantize(Decimal("0.1")),
        "contributors": contributors,
    }


def _battery_preamble(project) -> str:
    est = estimate_battery_life(project)
    if not est:
        return (
            "I couldn't compute a numeric battery-life estimate because the project "
            "is missing a battery capacity (mAh) or component power-draw figures. "
            "Add a battery with a capacity and ensure components have a typical "
            "current draw set.\n\n"
        )
    contrib = ", ".join(f"{name} {draw} mA" for name, draw in est["contributors"])
    return (
        f"**Estimated battery life:** ~{est['realistic_hours']} h of active use "
        f"(ideal ~{est['ideal_hours']} h) from a {est['capacity_mah']} mAh cell at "
        f"~{est['total_draw_ma']} mA average draw ({contrib}).\n\n"
    )


def ask(project, question: str, user) -> AssistantMessage:
    """Run one assistant turn: persist the question, get an answer, persist it."""
    thread = project.assistant_threads.first()
    if thread is None:
        thread = AssistantThread.objects.create(project=project, started_by=user)

    AssistantMessage.objects.create(
        thread=thread, role=AssistantMessage.Role.USER, content=question
    )

    preamble = ""
    if any(k in question.lower() for k in ("battery life", "battery last", "run time", "runtime", "how long")):
        preamble = _battery_preamble(project)

    context = build_project_context(project)
    provider = get_provider()
    body = provider.answer(
        system=ASSISTANT_SYSTEM,
        user=f"{context}\n\nENGINEER'S QUESTION:\n{question}",
        max_tokens=1200,
    )

    answer_text = preamble + body
    return AssistantMessage.objects.create(
        thread=thread, role=AssistantMessage.Role.ASSISTANT, content=answer_text
    )
