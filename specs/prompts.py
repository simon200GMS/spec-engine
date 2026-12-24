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


def intake_user_prompt(idea: str, safety_block: str = "") -> str:
    parts = [f"The business owner's product idea:\n\n\"\"\"\n{idea}\n\"\"\"\n"]
    if safety_block:
        parts.append(safety_block + "\n")
    parts.append("Return the clarifying questions as JSON.")
    return "\n".join(parts)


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
  ],
  "sections": {
    "overview": "markdown — product overview / executive summary",
    "target_customer": "markdown — primary & secondary customers, personas, market",
    "user_flow": "markdown — step-by-step end-to-end user journey, numbered",
    "hardware_requirements": "markdown — MCU, display, sensors, power, enclosure, I/O",
    "software_requirements": "markdown — firmware, app/cloud (if any), OTA, data, languages",
    "compliance": "markdown — applicable certifications & safety standards with why",
    "prototype_requirements": "markdown — prototyping stages (PoC, EVT, DVT, PVT), tooling, test plan",
    "manufacturing_requirements": "markdown — assembly process, QA, packaging, MOQ, lead times, suppliers"
  }
}

Rules:
- REQUIRED, NEVER EMPTY: "features", "bom", and "cost_lines" MUST be present and NON-EMPTY for EVERY product — including purely mechanical, passive, or non-electronic products (list the molded/printed parts, seals, valves, wicks, caps, fasteners, liquids/refills, labels, and packaging as BOM lines with realistic per-unit costs). Use exactly these key names.
- OUTPUT ORDER & LENGTH: emit "features", "bom", and "cost_lines" BEFORE the long narrative "sections". Keep each narrative section concise (roughly 150-350 words, bullets preferred) so the complete JSON — every field through the final section — always finishes well within the output limit. Never stop before closing the JSON object.
- Provide 8-16 features, 8-20 BOM line items, and a cost breakdown that includes \
assembly, testing, packaging, logistics, tooling (one_time), certification \
(one_time), overhead, and margin.
- Do NOT add a "components" cost line for the BOM total — the system computes the \
BOM subtotal from the bom array automatically.
- unit_cost and amount must be plain numbers (no currency symbols).
- STRICT PER-UNIT BOM MATH: Every BOM item's unit_cost MUST be the cost for ONE \
finished product unit. For multi-unit packaging (e.g., 12-unit display tray, \
48-unit master carton), divide the pack cost by the pack count (e.g. $0.72 / 12 \
= 0.06, $1.85 / 48 = 0.04) and note "(allocated 1/12)" or "(allocated 1/48)" in \
the description. Never put the full tray or master carton price as unit_cost.
- PHYSICS & GEOMETRY VERIFICATION: Before stating outer dimensions, wall \
thickness, and internal/reservoir volume, verify the math! For a cylinder: \
ID = OD - 2*wall, Max Volume (mL) = pi * (ID/2)^2 * L / 1000. Leave at least \
25% axial length for caps, threads, seals, and nozzles. Never claim a volume \
larger than the inner bore can physically hold.
- FACTORY-READY MECHANICAL DETAILS (mandatory for mechanical, passive, or hybrid \
products): In hardware_requirements and manufacturing_requirements, explicitly \
include:
  1. Concrete thread callouts (e.g. M12x1.0 metric fine or 20-410 neck finish, \
pitch, thread engagement length).
  2. O-ring / seal callouts (AS568 dash size, Shore A durometer, gland groove \
width/depth, target 15-25% squeeze).
  3. Dimensional tolerances (e.g. +/-0.05 mm sealing/mating surfaces, +/-0.15 mm \
general per ISO 2768-m).
  4. Snap-fit undercut & clearance specs (0.15-0.25 mm injection molded, \
0.25-0.35 mm FDM 3D print).
  5. Injection-mold draft angles (1.0-2.0 deg exterior, 1.5-3.0 deg textured) \
and uniform wall-thickness rules.
  6. Clear, non-contradictory airflow/fluid direction and end-to-end part \
placement plus step-by-step assembly sequence.
"""


def spec_user_prompt(
    idea: str,
    qa_pairs: list[tuple[str, str]],
    volume: int,
    safety_block: str = "",
) -> str:
    lines = [f'The business owner\'s product idea:\n\n"""\n{idea}\n"""\n']
    if qa_pairs:
        lines.append("Clarifying answers provided by the owner:")
        for q, a in qa_pairs:
            lines.append(f"- Q: {q}\n  A: {a or '(no answer given — use a sensible default)'}")
        lines.append("")
    if safety_block:
        lines.append(safety_block)
        lines.append("")
    lines.append(
        f"Base the cost estimate on an annual production volume of {volume:,} units. "
        "Return the full specification as JSON."
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Firmware generation prompts
# ---------------------------------------------------------------------------
FIRMWARE_SYSTEM = """\
You are a senior embedded firmware engineer. Given a product specification and \
selected MCU, generate production-quality firmware source code.

Rules:
- Write real, compilable C (or C++ where appropriate) for the exact MCU and SDK specified.
- Use the correct SDK/HAL for the MCU family:
    STM32 → STM32CubeHAL (stm32XXxx_hal.h headers)
    ESP32 / ESP32-S3 → ESP-IDF (esp_log.h, driver/gpio.h, freertos/, etc.)
    nRF52840 / nRF52832 → Zephyr RTOS (zephyr/kernel.h, zephyr/device.h, etc.)
    RP2040 → Pico SDK (pico/stdlib.h, hardware/gpio.h, etc.)
    Generic / other → bare-metal CMSIS-style C with a main loop.
- Implement the must-have features from the software requirements.
- Initialize every peripheral that appears in the hardware requirements or BOM.
- Include FreeRTOS tasks (or Zephyr threads) where the SW spec calls for it.
- Add low-power sleep between activity cycles when battery is present.
- Structure the output as multiple files delimited by:
    // === FILE: <relative/path/to/file.c> ===
  Each file starts immediately after its header line.
- Typical file set: main.c, drivers/<peripheral>.c/h for each major peripheral,
  app/<feature>.c/h for each must-have feature, CMakeLists.txt or Makefile.
- Write real code, not pseudocode. Include #include statements, struct definitions,
  function implementations, and a working main() / app_main() / main_thread().
- Add brief inline comments only where the intent is non-obvious.
- Do not add placeholder TODO stubs — implement what you can and omit what cannot
  be implemented without hardware-specific register maps.
"""


# ---------------------------------------------------------------------------
# PCB schematic generation prompts
# ---------------------------------------------------------------------------
PCB_SYSTEM = """\
You are a senior electronics engineer specialising in PCB schematic design. \
Given a product's MCU, selected components, and firmware pin assignments, \
generate a concise PCB design package.

Return ONLY a valid JSON object — no prose, no markdown fences. Use this exact shape:
{
  "pin_assignments": [
    {
      "gpio": <integer>,
      "net_name": "<e.g. LCD_MOSI>",
      "component": "<component name>",
      "component_pin": "<pin name>",
      "direction": "output|input|bidirectional|power",
      "notes": "<one-line note>"
    }
  ],
  "power_nets": [
    {
      "net": "<e.g. VCC_3V3>",
      "voltage": "<e.g. 3.3 V>",
      "source": "<component>",
      "consumers": ["<comp1>", "<comp2>"]
    }
  ],
  "checklist": [
    {
      "category": "Power|Signal|RF|Thermal|Safety",
      "item": "<specific requirement>",
      "critical": true,
      "reference": "<standard or guideline>"
    }
  ],
  "passive_components": [
    {
      "ref": "<e.g. C1>",
      "value": "<e.g. 100nF>",
      "type": "capacitor|resistor|inductor|ferrite",
      "net_a": "<net>",
      "net_b": "<net>",
      "purpose": "<one-line purpose>"
    }
  ],
  "schematic_notes": "<two or three sentences of key design guidance>"
}

Rules:
- Use the correct GPIO peripheral mapping for the stated MCU.
- Dedicate one SPI host to the display; never share with flash.
- Include decoupling caps (100 nF per VCC pin, 10 µF bulk) and pull-ups in passive_components.
- For battery products include a charger IC and protection circuit.
- Keep pin_assignments to the most important GPIOs (max 20).
- Keep passive_components to the most critical parts (max 20).
- checklist: cover power sequencing, decoupling, antenna keepout, ESD, audio pop sequencing.
- Output ONLY the JSON object. No kicad_netlist field — that is generated separately.
"""

KICAD_SYSTEM = """\
You are a senior electronics engineer. Given a pin assignment table and component list, \
write a valid KiCad 7 .net S-expression netlist.

Output ONLY the raw S-expression — no prose, no markdown fences, starting with (export ...
Keep it concise: include components and nets only. Omit pin positions/coordinates.
"""


def kicad_user_prompt(mcu_name: str, pin_assignments: list, passive_components: list) -> str:
    pins = "\n".join(
        f"  GPIO{p['gpio']} = {p['net_name']} → {p['component']} {p['component_pin']}"
        for p in pin_assignments
    )
    passives = "\n".join(
        f"  {p['ref']} {p['value']} {p['net_a']}↔{p['net_b']} ({p['purpose']})"
        for p in passive_components
    )
    return f"MCU: {mcu_name}\n\nPIN ASSIGNMENTS:\n{pins}\n\nPASSIVES:\n{passives}\n\nGenerate the KiCad .net netlist."


def pcb_user_prompt(mcu_name, mcu_family, components_list, bom_summary, hw_spec, firmware_pins):
    return f"""\
MCU: {mcu_name}  ({mcu_family})

SELECTED COMPONENTS:
{components_list}

BILL OF MATERIALS:
{bom_summary}

HARDWARE REQUIREMENTS (from spec):
{hw_spec}

FIRMWARE PIN ASSIGNMENTS (already decided — keep these):
{firmware_pins}

Generate the complete PCB design package as JSON.
"""


ENCLOSURE_SYSTEM = """You are a mechanical design engineer. Return ONLY valid JSON — no markdown, no explanation.
Generate enclosure specifications for a physical product prototype.
The JSON must have these exact keys:
{
  "shape": "handheld" | "box" | "wearable" | "cylindrical",
  "width_mm": number,
  "depth_mm": number,
  "height_mm": number,
  "wall_mm": number,
  "description": "one sentence describing the enclosure",
  "cutouts": [
    {
      "name": "descriptive name",
      "face": "top" | "front" | "back" | "left" | "right" | "bottom",
      "type": "rect" | "circle" | "grille",
      "x_pct": 0.0-1.0,
      "y_pct": 0.0-1.0,
      "width_mm": number,
      "height_mm": number,
      "notes": "brief note"
    }
  ],
  "print_notes": "one sentence about printing/material recommendations"
}
Cutouts: x_pct and y_pct are centre position as fraction of that face's dimensions (0=left/bottom, 1=right/top).
Max 8 cutouts. All dimensions in mm. wall_mm between 1.5 and 3.5."""


def enclosure_user_prompt(product_idea: str, product_spec: str, components_list: str) -> str:
    return (
        f"Product idea: {product_idea}\n\n"
        f"Spec summary: {product_spec}\n\n"
        f"Selected components: {components_list}\n\n"
        "Generate a 3D printable two-part enclosure (top shell + bottom shell) sized for this product. "
        "The PCB is approximately 80x60mm and must fit inside. "
        "Design cutouts appropriate for this specific product's inputs and outputs."
    )


# ---------------------------------------------------------------------------
# Product Architecture prompts (Design V3 — Step 0)
# ---------------------------------------------------------------------------
PRODUCT_ARCHITECTURE_SYSTEM = """\
You are a senior industrial designer specialising in consumer electronics ergonomics \
and product architecture. Given a product idea and hardware components, you:

1. Detect the product category (voice_changer, walkie_talkie, math_game, wearable, \
handheld_game, handheld, or other).
2. Generate 3–5 distinct product architectures — each a fundamentally different \
USAGE PARADIGM, not just a style variation. An architecture defines how the user \
holds, operates, and interacts with the product, and how that usage drives where \
every component must live.

Architecture ≠ visual style. "Megaphone" and "Handheld Microphone" are different \
architectures because the grip location, speaker direction, mic position, and \
operating posture are all different.

Rules:
- Each architecture must make the product category IMMEDIATELY recognisable to the \
target user — without reading any text.
- Component placement strategy must be physically justified by usage ergonomics, \
not aesthetic preference.
- Dimensions come AFTER architecture selection — give ergonomic targets based on \
the usage paradigm, not arbitrary measurements.
- For children's products: prioritise chunky grip, bright visual identity cues, \
and robust form factors (no sharp protrusions).

Return ONLY a valid JSON object with exactly this structure:
{
  "category": "voice_changer|walkie_talkie|math_game|wearable|handheld_game|handheld|other",
  "category_display": "string — human-readable category name",
  "architectures": [
    {
      "name": "string — short architecture name (e.g. Megaphone, Toy Microphone)",
      "tagline": "string — one sentence: user action + product response",
      "description": "string — 2-3 sentences on why this architecture fits this product",
      "form_factor": "string — e.g. cone_with_handle, pistol_grip_slab, cylindrical_stick, wearable_strap",
      "grip_type": "string — pistol|palm_wrap|finger_curl|two_handed|clip|strap|none",
      "grip_location": "string — where hands contact the product",
      "operating_posture": "string — how product is held during use",
      "interaction_zones": {
        "primary": "string — main interaction (e.g. trigger button on handle)",
        "secondary": "string — secondary control (e.g. volume wheel on barrel)",
        "visual_feedback": "string — where user looks for status"
      },
      "component_placement_strategy": {
        "speaker": "string — where and why (e.g. front face — sound projects forward at user)",
        "microphone": "string — where and why",
        "display": "string — where and why, or 'none' if no display",
        "battery": "string — where and why",
        "pcb": "string — where and why",
        "buttons": "string — where and why"
      },
      "ergonomics": {
        "target_height_mm": <number>,
        "target_width_mm": <number>,
        "target_depth_mm": <number>,
        "target_weight_g": <number>,
        "grip_diameter_mm": <number or null>,
        "notes": "string — ergonomic rationale"
      },
      "visual_identity": "string — what makes this architecture instantly recognisable",
      "category_cues": ["string", "string", "string"]
    }
  ]
}
No prose outside the JSON object. Architectures must be meaningfully distinct.\
"""


def product_architecture_user_prompt(product_idea: str, components_data: str) -> str:
    return f"""\
Product idea: {product_idea}

Selected hardware components with physical dimensions:
{components_data}

Detect the product category and generate 3–5 distinct usage architectures. \
Each architecture must start from HOW THE PRODUCT IS USED, then derive where \
components must live. Return only the JSON object.\
"""


# ---------------------------------------------------------------------------
# Internal Layout Plan prompts (Design V2 — Step 1)
# ---------------------------------------------------------------------------
INTERNAL_LAYOUT_SYSTEM = """\
You are a senior mechanical engineer specialising in consumer electronics packaging \
and internal component layout.

Given a product description and a component list with real physical dimensions, \
generate a precise internal component layout plan.

Rules:
- Place every component based on its real physical size.
- Minimum 2.0 mm wall thickness between component and outer shell.
- Minimum 1.0 mm clearance between adjacent PCBs or large components.
- Battery must be near the centre of gravity; speaker must face toward exit holes.
- PCB mounting bosses: M2 screws, ≥4 boss positions for any PCB > 40mm on one axis.
- Calculate space_utilization_pct as (sum of component volumes) / (internal cavity volume) × 100.

Return ONLY a valid JSON object with exactly this structure:
{
  "component_positions": {
    "<component_category>": {
      "x_mm": <float — from left internal wall>,
      "y_mm": <float — from front internal wall>,
      "z_mm": <float — from bottom internal wall>,
      "orientation": "<horizontal|vertical|face-up|face-down>",
      "notes": "<one-line mechanical note>"
    }
  },
  "mounting_requirements": [
    {"component": "<name>", "type": "<screw|snap|adhesive|press-fit>", "notes": "<specifics>"}
  ],
  "internal_clearances": {
    "min_wall_mm": <float>,
    "pcb_clearance_mm": <float>,
    "battery_clearance_mm": <float>,
    "thermal_notes": "<any heat management needed>"
  },
  "estimated_width_mm": <float — minimum outer width>,
  "estimated_depth_mm": <float — minimum outer depth>,
  "estimated_height_mm": <float — minimum outer height>,
  "space_utilization_pct": <float 0-100>,
  "layout_notes": "<2-3 sentence summary of layout strategy>"
}
No prose outside the JSON object."""


def internal_layout_user_prompt(
    product_idea: str,
    components_data: str,
    architecture_summary: str = "",
) -> str:
    arch_block = (
        f"\nSelected product architecture — use this to drive component positions:\n{architecture_summary}\n"
        if architecture_summary else ""
    )
    return f"""\
Product: {product_idea}
{arch_block}
Selected hardware components with physical dimensions:
{components_data}

Generate an internal component layout plan. Place components according to the \
architecture's placement strategy. Derive ALL dimensions from the real component \
sizes above. Return only the JSON object."""


# ---------------------------------------------------------------------------
# Product Design Concept prompts
# ---------------------------------------------------------------------------
DESIGN_CONCEPT_SYSTEM = """\
You are a mechanical engineer and industrial designer specialising in consumer \
electronics enclosures. You generate physically realistic product design concepts \
from real component dimensions — not artistic mockups.

Rules:
- Start from the largest component (battery or speaker) and build outward.
- Add wall thickness (wall_mm), PCB mounting clearance (≥2 mm), and assembly tolerance (≥0.5 mm per side).
- Place every component on a specific face with millimetre-accurate reasoning.
- Button centres must be ≥8 mm from any edge and ≥6 mm apart centre-to-centre.
- Respect safety: children's products require ≥3 mm corner radii, no exposed metal, \
no protrusions that could cause injury (CPSIA / ASTM F963 / EN 71).
- FDM prototype tolerance: ±0.3 mm. Injection-mould production: ±0.1 mm.
- Do not invent dimensions smaller than the real components.

Return ONLY a valid JSON array of 2–3 concept objects. No prose outside the array.
Each object must contain exactly these keys:
{
  "name": "string — short concept title",
  "style": "string — form factor + material + colour summary",
  "rationale": "string — why this form factor fits these specific components",
  "front_layout": "string — detailed description of front face contents",
  "back_layout": "string — detailed description of back face contents",
  "side_layout": "string — left/right/top/bottom edge contents",
  "component_placement": {
    "<component name>": {
      "face": "internal|internal-top|internal-handle|...",
      "x_mm": number, "y_mm": number,
      "orientation": "landscape|portrait|face-up|any",
      "notes": "one-line mechanical note"
    }
  },
  "button_placement": [
    {"name": "string", "face": "front|back|left|right|top|bottom",
     "x_pct": 0.0-1.0, "y_pct": 0.0-1.0, "diameter_mm": number, "shape": "circle|rect"}
  ],
  "speaker_placement": {"face": "string", "x_pct": 0.0-1.0, "y_pct": 0.0-1.0,
                         "width_mm": number, "height_mm": number, "type": "grille|round_grille"},
  "screen_placement": {"face": "string", "x_pct": 0.0-1.0, "y_pct": 0.0-1.0,
                        "width_mm": number, "height_mm": number, "type": "oled|lcd|tft"} | {},
  "port_placement": [
    {"name": "string", "face": "string", "x_pct": 0.0-1.0, "y_pct": 0.0-1.0,
     "width_mm": number, "height_mm": number}
  ],
  "battery_door": {"face": "string", "x_pct": 0.0-1.0, "y_pct": 0.0-1.0,
                    "width_mm": number, "height_mm": number, "type": "snap|screw"} | {},
  "pcb_mounting": [{"x_mm": number, "y_mm": number, "boss_diameter_mm": number, "screw_size": "M2|M2.5|M3"}],
  "screw_bosses": [{"face": "string", "x_pct": 0.0-1.0, "y_pct": 0.0-1.0}],
  "outer_width_mm": number,
  "outer_depth_mm": number,
  "outer_height_mm": number,
  "wall_mm": number,
  "material_suggestion": "string",
  "manufacturing_notes": "string — FDM prototype and injection-mould notes"
}
battery_door: use {} if the product recharges via USB-C (no removable battery door needed).
screen_placement: use {} if there is no display component."""


def design_concept_user_prompt(
    product_idea: str,
    spec_summary: str,
    components_data: str,
    cost_target: str,
    manufacturing_method: str,
    safety_requirements: str,
    layout_summary: str = "",
    architecture_summary: str = "",
) -> str:
    arch_block = (
        f"\nSelected product architecture (start here — this drives form factor and placement):\n{architecture_summary}\n"
        if architecture_summary else ""
    )
    layout_block = (
        f"\nInternal layout plan (component positions derived from architecture):\n{layout_summary}\n"
        if layout_summary else ""
    )
    return f"""\
Product idea: {product_idea}
{arch_block}
Specification summary:
{spec_summary}

Selected hardware components with physical dimensions:
{components_data}
{layout_block}
Cost target / cost breakdown:
{cost_target}

Manufacturing method (from spec):
{manufacturing_method}

Safety and compliance requirements:
{safety_requirements}

Generate 3–5 distinct product design concepts that implement the selected architecture. \
Use the architecture's component placement strategy to decide which face each component \
lives on. Use the architecture name as the concept name (e.g. "Megaphone", "Toy Microphone"). \
Each concept must physically account for ALL listed components. \
Derive outer dimensions from component sizes — do not guess. \
Return only the JSON array."""


def firmware_user_prompt(
    mcu_name: str,
    mcu_family: str,
    hw_spec: str,
    sw_spec: str,
    features: str,
    bom_summary: str,
) -> str:
    return f"""\
MCU: {mcu_name}
SDK/HAL family: {mcu_family}

HARDWARE REQUIREMENTS (from product spec):
{hw_spec}

SOFTWARE REQUIREMENTS (from product spec):
{sw_spec}

MUST-HAVE FEATURES:
{features}

BILL OF MATERIALS (peripheral context):
{bom_summary}

Generate the complete firmware for this product. Output every file delimited by \
// === FILE: <path> === headers. Start with main.c.
"""


# ---------------------------------------------------------------------------
# Features / BOM completion (follow-up when a spec response omitted them)
# ---------------------------------------------------------------------------
FEATURES_BOM_SYSTEM = """\
You are a senior hardware product engineer and cost estimator. Given a product idea and its specification summary, produce ONLY the structured features list, bill of materials, and manufacturing cost breakdown.

Return ONLY valid JSON, no prose, in exactly this shape:
{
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
- "features", "bom", and "cost_lines" must all be present and NON-EMPTY, including for purely mechanical / passive / non-electronic products (molded or printed parts, seals, valves, wicks, caps, liquids/refills, labels, packaging).
- Provide 8-16 features and 8-20 BOM line items grounded in the specification.
- unit_cost and amount are plain numbers in USD. Every BOM unit_cost is the cost for ONE finished product unit (allocate multi-unit packaging per unit).
- Do NOT add a "components" cost line for the BOM total.
"""


def features_bom_user_prompt(
    idea: str,
    spec_summary: str,
    volume: int,
    need_features: bool = True,
    need_bom: bool = True,
) -> str:
    missing = []
    if need_features:
        missing.append("features")
    if need_bom:
        missing.append("bom and cost_lines")
    return (
        f'The business owner\'s product idea:\n\n"""\n{idea}\n"""\n\n'
        f'Specification summary:\n\n"""\n{spec_summary}\n"""\n\n'
        f"Base costs on an annual production volume of {volume:,} units. "
        f"The previous response was missing: {', '.join(missing) or 'none'}. "
        "Return the features, bom, and cost_lines as JSON."
    )
