"""Prompt templates and the JSON contract shared by all LLM providers.

Keeping these here (rather than inside a provider) means every provider —
Anthropic, OpenAI, or a future one — produces output in the same shape, so the
service layer can parse it uniformly.
"""

# The eight narrative section keys, in document order, mirroring
# specs.models.SpecSection.Key.
SECTION_KEYS = [
    "overview",
    "target_customer",
    "user_flow",
    "hardware_requirements",
    "software_requirements",
    "compliance",
    "prototype_requirements",
    "manufacturing_requirements",
]


INTAKE_SYSTEM = """\
You are a senior hardware product manager interviewing a non-technical business \
owner about a new physical product idea. Your job is to ask the *minimum* set of \
sharp clarifying questions needed to later produce a manufacturable product \
specification.

Ask about things the owner can realistically answer: target price point, who \
buys it, key must-have capabilities, size/portability constraints, power source, \
connectivity, target launch markets (which drive compliance), and production \
volume. Avoid deep engineering jargon. Never ask more than 6 questions.

Return ONLY valid JSON, no prose, in exactly this shape:
{
  "questions": [
    {"question": "string", "helptext": "one short sentence: why it matters or an example"}
  ]
}
"""


def intake_user_prompt(idea: str) -> str:
    return f"The business owner's product idea:\n\n\"\"\"\n{idea}\n\"\"\"\n\nReturn the clarifying questions as JSON."


SPEC_SYSTEM = """\
You are a senior hardware/firmware product engineer producing a professional \
product specification that will be handed directly to an engineering team and a \
contract manufacturer. Be concrete, realistic, and specific. Use real component \
classes (e.g. "STM32G0 series MCU", "2.4\\" 320x240 IPS LCD"), realistic costs \
in USD at the stated production volume, and reference real compliance regimes \
(FCC, CE, RoHS, REACH, UL, and for children's products CPSIA / ASTM F963 / EN 71).

Write narrative sections in clean Markdown. The document already prints a \
numbered title above each section, so do NOT begin a section by repeating its \
name as a heading — start with the content and use ### for any sub-headings. \
Use bullet lists and short paragraphs. Be thorough but not padded.

Return ONLY valid JSON, no prose outside the JSON, in exactly this shape:
{
  "title": "short product name",
  "currency": "USD",
  "target_unit_volume": 10000,
  "sections": {
    "overview": "markdown — product overview / executive summary",
    "target_customer": "markdown — primary & secondary customers, personas, market",
    "user_flow": "markdown — step-by-step end-to-end user journey, numbered",
    "hardware_requirements": "markdown — MCU, display, sensors, power, enclosure, I/O",
    "software_requirements": "markdown — firmware, app/cloud (if any), OTA, data, languages",
    "compliance": "markdown — applicable certifications & safety standards with why",
    "prototype_requirements": "markdown — prototyping stages (PoC, EVT, DVT, PVT), tooling, test plan",
    "manufacturing_requirements": "markdown — assembly process, QA, packaging, MOQ, lead times, suppliers"
  },
  "features": [
    {"name": "string", "description": "string", "priority": "must|should|could|future"}
  ],
  "bom": [
    {"component": "string", "description": "string", "category": "string",
     "quantity": 1, "unit_cost": 0.00, "supplier_hint": "string"}
  ],
  "cost_lines": [
    {"label": "string", "category": "components|assembly|testing|packaging|logistics|tooling|certification|overhead|margin|other",
     "basis": "per_unit|one_time", "amount": 0.00, "notes": "string"}
  ]
}

Rules:
- Provide 8-16 features, 8-20 BOM line items, and a cost breakdown that includes \
assembly, testing, packaging, logistics, tooling (one_time), certification \
(one_time), overhead, and margin.
- Do NOT add a "components" cost line for the BOM total — the system computes the \
BOM subtotal from the bom array automatically.
- unit_cost and amount must be plain numbers (no currency symbols).
"""


def spec_user_prompt(idea: str, qa_pairs: list[tuple[str, str]], volume: int) -> str:
    lines = [f'The business owner\'s product idea:\n\n"""\n{idea}\n"""\n']
    if qa_pairs:
        lines.append("Clarifying answers provided by the owner:")
        for q, a in qa_pairs:
            lines.append(f"- Q: {q}\n  A: {a or '(no answer given — use a sensible default)'}")
        lines.append("")
    lines.append(
        f"Base the cost estimate on an annual production volume of {volume:,} units. "
        "Return the full specification as JSON."
    )
    return "\n".join(lines)
