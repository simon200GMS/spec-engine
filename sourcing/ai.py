"""AI sourcing helper: narrate a quote comparison / award recommendation."""

from __future__ import annotations

from specs.llm import get_provider

from . import services

SOURCING_SYSTEM = """\
You are a sourcing/procurement analyst. Given an RFQ and the submitted vendor
quotes, recommend which to award and why, weighing unit cost, lead time, MOQ, and
single-source risk. Be concise and decisive: name a recommendation, give the
trade-off in 2-4 sentences, and flag any risk (long lead time, missing lines).
"""


def compare_quotes(rfq) -> str:
    ranked = services.rank_quotes(rfq)
    if not ranked:
        return "No submitted quotes yet to compare."

    lines = [f"RFQ: {rfq.title} ({rfq.line_count} lines, volume {rfq.target_volume})", "", "Quotes:"]
    for r in ranked:
        q = r["quote"]
        lines.append(
            f"- {q.supplier_org}: {r['total']}/unit total, {r['lead_time']}d lead, "
            f"{r['lines']} lines quoted"
        )
    provider = get_provider()
    return provider.answer(
        system=SOURCING_SYSTEM,
        user="\n".join(lines) + "\n\nWhich quote should we award, and why?",
        max_tokens=600,
    )
