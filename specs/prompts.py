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
generate a complete PCB design package.

Output a single JSON object with these exact keys:

{
  "pin_assignments": [
    {
      "gpio": <integer GPIO number>,
      "net_name": "<signal net name e.g. LCD_MOSI>",
      "component": "<component name>",
      "component_pin": "<pin name on that component e.g. SDA>",
      "direction": "output|input|bidirectional|power",
      "notes": "<one-line note>"
    }
  ],
  "power_nets": [
    {
      "net": "<net name e.g. VCC_3V3>",
      "voltage": "<e.g. 3.3V>",
      "source": "<component providing this rail>",
      "consumers": ["<component1>", "<component2>"]
    }
  ],
  "checklist": [
    {
      "category": "<Power|Signal|RF|Thermal|Safety>",
      "item": "<specific design requirement>",
      "critical": true|false,
      "reference": "<optional standard e.g. ESP32-S3 HW Design Guidelines §4.2>"
    }
  ],
  "passive_components": [
    {
      "ref": "<e.g. C1>",
      "value": "<e.g. 100nF>",
      "type": "<capacitor|resistor|inductor|ferrite>",
      "net_a": "<first net>",
      "net_b": "<second net>",
      "purpose": "<decoupling|pull-up|current-limit|filter>"
    }
  ],
  "kicad_netlist": "<complete KiCad .net S-expression string>",
  "schematic_notes": "<paragraph of design guidance>"
}

Rules:
- Use correct ESP32-S3 GPIO peripheral mapping (SPI2: IO11/IO12/IO10, I2S: IO4/IO5/IO6, ADC: IO1-IO10).
- Assign dedicated SPI2 host to the display; never share with flash.
- Include all required passives: 100nF decoupling on every VCC pin, 10µF bulk cap, pull-ups on I2C/reset lines.
- For battery-powered products: include TP4056 or similar charger IC, protection MOSFET, and fuel gauge if ADC-based.
- The kicad_netlist must be valid KiCad .net S-expression format parseable by KiCad 7/8.
- checklist must cover: power sequencing, decoupling, antenna keepout (>5mm from copper), ESD on USB/buttons, audio amp enable sequencing.
- Output ONLY the JSON object — no prose before or after.
"""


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
