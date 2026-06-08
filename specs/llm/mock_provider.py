"""Offline, deterministic provider used for development and demos.

It produces a realistic, well-formed specification without any network call by
lightly adapting a high-quality template to keywords in the idea. This lets the
entire workflow and UI be exercised end-to-end before wiring real API keys.
"""

from __future__ import annotations

import re

from . import register
from .base import LLMProvider


def _titlecase_idea(idea: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", idea)
    if not words:
        return "New Product"
    return " ".join(w.capitalize() for w in words[:6])


class MockProvider(LLMProvider):
    name = "mock"

    @property
    def model_name(self) -> str:
        return "mock-template-v1"

    # complete() is unused by the mock, but the interface requires it.
    def complete(self, *, system: str, user: str, max_tokens: int = 4096) -> str:
        return "{}"

    def answer(self, *, system: str, user: str, max_tokens: int = 1500) -> str:
        """Offline, intent-aware engineering guidance for the assistant."""
        q = user.lower()

        def has(*words):
            return any(w in q for w in words)

        if has("battery life", "battery last", "run time", "runtime", "how long"):
            body = (
                "To extend battery life: (1) put the MCU into a low-power sleep state "
                "during idle and wake on input; (2) dim or gate the display backlight, "
                "which is usually the largest draw; (3) gate power to audio and LEDs "
                "when unused; (4) consider a larger-capacity Li-Po if the enclosure "
                "allows. Runtime ≈ battery capacity (mAh) ÷ average current draw (mA), "
                "so reducing average draw has a linear payoff."
            )
        elif has("lower-cost", "lower cost", "cheaper", "reduce manufacturing cost", "reduce cost", "cost down", "save money"):
            body = (
                "Cost-reduction levers, highest impact first: (1) consolidate the MCU + "
                "wireless into a single SoC; (2) drop the display a tier (size/resolution) "
                "if the UX allows; (3) renegotiate the highest line-items in the BOM at "
                "volume and qualify a second source; (4) simplify the enclosure (fewer "
                "parts, no secondary operations); (5) move from rechargeable to a coin "
                "cell if duty cycle permits. Re-quote the top 3 BOM lines first — they "
                "usually hold most of the savings."
            )
        elif has("microcontroller", "mcu", "processor", "soc"):
            body = (
                "For a low-power handheld UI device, common choices: STM32G0/G4 "
                "(cheap, low-power, good ecosystem), ESP32-S3 (built-in Wi-Fi/BLE if "
                "you need wireless, more RAM for graphics), or Nordic nRF52840 (BLE-"
                "first, excellent power profile). Pick based on whether you need "
                "wireless and how much RAM your UI/graphics library requires."
            )
        elif has("display", "screen", "lcd", "oled"):
            body = (
                "Display options by cost/quality: monochrome OLED (cheapest, crisp, "
                "low power, small); 1.8–2.4\" TFT/IPS LCD (color, mid-cost, needs "
                "backlight power); higher-res IPS (best looking, highest cost/power). "
                "Match resolution to your UI density and confirm the interface (SPI vs "
                "parallel) fits your MCU's bandwidth."
            )
        elif has("compatib", "work together", "fit together", "interface"):
            body = (
                "Compatibility checklist: (1) voltage rails — confirm every part runs "
                "from your regulated rails (e.g. 3.3 V); (2) logic levels match between "
                "MCU and peripherals; (3) the MCU has the required buses free (SPI/I²C/"
                "I²S/UART) and enough GPIO; (4) peak current (display backlight + audio "
                "+ radio) is within the regulator and battery discharge limits; (5) the "
                "RF module has antenna keep-out and isn't blocked by the enclosure."
            )
        elif has("alternative", "alternatives", "substitute", "replace", "swap", "second source"):
            body = (
                "When proposing alternatives, hold the interface and footprint constant "
                "where possible to avoid a board respin, qualify at least two sources, "
                "and compare on unit cost at volume, lead time, power, and lifecycle/"
                "availability. Log the swap as a design decision with the reason."
            )
        else:
            body = (
                "Here's a general engineering read on this project. Focus first on the "
                "highest-cost and highest-risk subsystems (display, battery, RF), confirm "
                "component compatibility on voltage and buses, and keep average power low "
                "to protect battery life. Ask me a specific question — cost, battery life, "
                "MCU/display options, or compatibility — for a targeted recommendation."
            )

        return (
            body
            + "\n\n_(Offline assistant — set LLM_PROVIDER=anthropic with an API key "
            "for project-specific analysis grounded in your live BOM and components.)_"
        )

    def generate_questions(self, idea: str) -> list[dict]:
        return [
            {
                "question": "What retail price are you targeting?",
                "helptext": "This anchors the bill of materials and margin. e.g. $39.99.",
            },
            {
                "question": "Who is the primary buyer, and who is the end user?",
                "helptext": "e.g. parents buy it, children aged 6–10 use it.",
            },
            {
                "question": "What are the 3–5 must-have capabilities at launch?",
                "helptext": "The features the product cannot ship without.",
            },
            {
                "question": "Does it need internet/Bluetooth, or is it fully standalone?",
                "helptext": "Connectivity drives cost, compliance, and software scope.",
            },
            {
                "question": "Which markets will you sell in first?",
                "helptext": "e.g. US + EU — this determines the certifications required.",
            },
            {
                "question": "What annual production volume are you planning for?",
                "helptext": "Unit cost depends heavily on volume. e.g. 10,000/year.",
            },
        ]

    def generate_specification(
        self, idea: str, qa_pairs: list[tuple[str, str]], volume: int
    ) -> dict:
        title = _titlecase_idea(idea)
        text = idea.lower() + " " + " ".join(a.lower() for _, a in qa_pairs)
        is_childrens = any(
            k in text for k in ("child", "children", "kid", "toddler", "age 6", "6-10")
        )
        has_display = any(k in text for k in ("game", "screen", "display", "educational", "video"))
        wireless = any(k in text for k in ("bluetooth", "wifi", "wi-fi", "internet", "app", "cloud"))

        sections = {
            "overview": (
                f"**{title}** is a {('handheld, battery-powered ' if has_display else 'connected ')}"
                f"consumer device. {idea.strip()}\n\n"
                "This document defines the product at a level sufficient to begin "
                "engineering design and obtain manufacturing quotes. It covers the "
                "intended market, functional requirements, hardware and software "
                "architecture, a costed bill of materials, applicable compliance "
                "regimes, and a prototyping and manufacturing plan.\n\n"
                "### Goals\n"
                "- Deliver a polished, safe, and reliable product for its target users.\n"
                "- Hit an aggressive but achievable unit cost at the planned volume.\n"
                "- Pass all certifications required for the launch markets on the first attempt."
            ),
            "target_customer": (
                (
                    "**Primary user:** children aged 6–10.\n\n"
                    "**Primary buyer:** parents and grandparents purchasing an "
                    "educational gift; secondary buyers include schools and "
                    "after-school programs.\n\n"
                    if is_childrens
                    else "**Primary user:** the everyday consumer described in the idea.\n\n"
                    "**Primary buyer:** the end user, plus gift purchasers.\n\n"
                )
                + "### Personas\n"
                "- **The gift-giver** — wants something educational, safe, and durable, "
                "at an impulse-friendly price.\n"
                "- **The end user** — wants something fun, intuitive, and rewarding to "
                "use without adult help.\n\n"
                "### Market\n"
                "Positioned in the mid-tier of its category: more capable than dollar-store "
                "alternatives, more affordable than premium branded competitors."
            ),
            "user_flow": (
                "1. **Unbox & power on** — user presses and holds the power button; "
                "a friendly splash animation plays.\n"
                "2. **First-run setup** — choose language and difficulty level via on-screen prompts.\n"
                "3. **Home menu** — user selects an activity from a simple icon grid.\n"
                "4. **Core activity loop** — the device presents a task, the user responds "
                "with the controls, and immediate audio/visual feedback is given.\n"
                "5. **Progress & rewards** — points, streaks, and unlockables encourage repeat use.\n"
                "6. **Session end / auto-sleep** — after a period of inactivity the device "
                "dims and sleeps to conserve battery.\n"
                "7. **Recharge** — user recharges via USB-C; an LED indicates charge state."
            ),
            "hardware_requirements": (
                "- **Processor:** low-power 32-bit MCU (e.g. STM32G0/G4 class, "
                "Cortex-M0+/M4) sufficient for UI and audio.\n"
                + ("- **Display:** 2.4\" 320×240 IPS LCD with backlight.\n" if has_display else "")
                + "- **Input:** silicone tactile buttons / D-pad; optional capacitive touch.\n"
                "- **Audio:** mono speaker via class-D amplifier; volume limited for safety.\n"
                "- **Power:** rechargeable Li-Po (≈1500 mAh) with USB-C charging and "
                "protection circuitry; target 6–8 hours active use.\n"
                + ("- **Connectivity:** BLE 5.x module for companion-app features.\n" if wireless else "- **Connectivity:** none (fully standalone) to minimize cost and compliance scope.\n")
                + "- **Storage:** onboard flash (≥16 MB) for assets; optional microSD.\n"
                "- **Enclosure:** impact-resistant ABS/PC, rounded edges, IP4x splash resistance."
            ),
            "software_requirements": (
                "- **Firmware:** bare-metal or lightweight RTOS (e.g. FreeRTOS); C/C++.\n"
                "- **UI engine:** lightweight graphics library (e.g. LVGL) for menus and animations.\n"
                "- **Content:** activity/lesson data stored as structured assets, updatable at build time.\n"
                + ("- **Companion app:** optional iOS/Android app over BLE for parental controls "
                   "and progress tracking.\n- **OTA updates:** firmware update over USB-C; optionally via app.\n" if wireless else "- **Updates:** firmware updatable via USB-C in service/manufacturing.\n")
                + "- **Data & privacy:** no PII stored on-device by default; if a companion app is "
                "added, comply with COPPA/GDPR-K for children's data.\n"
                "- **Localization:** UTF-8 strings externalized to support multiple languages."
            ),
            "compliance": (
                "The following apply for a US + EU launch and should be confirmed with a "
                "certification lab early:\n\n"
                + (
                    "- **CPSIA** (US) — children's product safety: lead & phthalate limits, "
                    "tracking labels, third-party testing.\n"
                    "- **ASTM F963** (US) — standard consumer safety specification for toys.\n"
                    "- **EN 71** (EU) — safety of toys (mechanical, flammability, chemical).\n"
                    if is_childrens
                    else "- **General product safety** per destination market.\n"
                )
                + "- **FCC Part 15** (US) — unintentional radiators"
                + (" and intentional radiators (BLE).\n" if wireless else ".\n")
                + "- **CE marking** (EU) — EMC Directive"
                + (", RED for radio.\n" if wireless else ".\n")
                + "- **RoHS** & **REACH** — restricted substances.\n"
                "- **UN 38.3 / IEC 62133** — lithium battery transport and safety.\n"
                "- **WEEE** — EU e-waste/recycling registration."
            ),
            "prototype_requirements": (
                "A staged prototyping plan de-risks the design before tooling:\n\n"
                "1. **Proof of Concept (PoC):** breadboard/dev-board build to validate core "
                "interaction and software feel.\n"
                "2. **Engineering Validation Test (EVT):** first custom PCB + 3D-printed "
                "enclosure; verify electrical design and fit.\n"
                "3. **Design Validation Test (DVT):** near-production units from soft tooling; "
                "run drop, button-life, and battery tests; begin pre-compliance testing.\n"
                "4. **Production Validation Test (PVT):** units from production tooling on the "
                "real line; confirm yield and assembly time.\n\n"
                "**Test plan:** functional test fixture, battery cycle test, drop test "
                "(1.0 m onto hard surface), button actuation life (≥100k cycles), thermal soak."
            ),
            "manufacturing_requirements": (
                "- **Process:** SMT PCBA, injection-molded enclosure, final assembly & test, "
                "retail packaging.\n"
                "- **Suggested region:** Shenzhen/Dongguan ecosystem (or near-shore alternative "
                "if tariffs/IP are a concern).\n"
                "- **MOQ:** typically 1,000–5,000 units for first production run; tooling amortized "
                f"over the {volume:,}/yr plan.\n"
                "- **Lead times:** ~10–12 weeks for tooling, ~4–6 weeks per production run after "
                "components are secured.\n"
                "- **Quality:** IPC-A-610 workmanship, AQL 1.0/2.5 sampling, 100% functional test, "
                "ISO 9001 supplier preferred.\n"
                "- **Packaging:** retail box, printed quick-start guide, USB-C cable, recyclable "
                "molded-pulp or PET tray."
            ),
        }

        features = [
            {"name": "Guided activity modes", "description": "Multiple difficulty levels that adapt to the user.", "priority": "must"},
            {"name": "Immediate feedback", "description": "Audio + visual response to every interaction.", "priority": "must"},
            {"name": "Progress & rewards", "description": "Points, streaks, and unlockable content to drive engagement.", "priority": "must"},
            {"name": "Rechargeable battery", "description": "USB-C charging with multi-hour active battery life.", "priority": "must"},
            {"name": "Volume-limited audio", "description": "Hearing-safe maximum volume.", "priority": "must"},
            {"name": "Auto-sleep", "description": "Powers down after inactivity to save battery.", "priority": "should"},
            {"name": "Multi-language UI", "description": "Selectable interface languages.", "priority": "should"},
            {"name": "Difficulty auto-adjust", "description": "Tunes challenge based on performance.", "priority": "should"},
            {"name": "Companion app", "description": "Parental controls and progress tracking over BLE.", "priority": "could" if not wireless else "should"},
            {"name": "Content updates", "description": "New activities added via firmware/app updates.", "priority": "could"},
            {"name": "Multiplayer / pairing", "description": "Two devices interact for collaborative play.", "priority": "future"},
            {"name": "Accessibility modes", "description": "High-contrast visuals and larger targets.", "priority": "should"},
        ]

        bom = [
            {"component": "MCU (Cortex-M class)", "description": "Main microcontroller", "category": "Electronics", "quantity": 1, "unit_cost": 1.80, "supplier_hint": "ST / GigaDevice"},
            {"component": "2.4\" IPS LCD module", "description": "320×240 color display w/ backlight", "category": "Display", "quantity": 1, "unit_cost": 3.50, "supplier_hint": "BOE / Tianma"},
            {"component": "Li-Po battery 1500mAh", "description": "Rechargeable cell w/ protection", "category": "Power", "quantity": 1, "unit_cost": 2.20, "supplier_hint": "Certified cell vendor (UN38.3)"},
            {"component": "USB-C charging IC + connector", "description": "Charge management & port", "category": "Power", "quantity": 1, "unit_cost": 0.65, "supplier_hint": "TI / Injoinic"},
            {"component": "Class-D audio amp + speaker", "description": "Mono audio output", "category": "Audio", "quantity": 1, "unit_cost": 0.70, "supplier_hint": "Generic"},
            {"component": "Tactile buttons / D-pad", "description": "Silicone keypad + dome switches", "category": "Input", "quantity": 1, "unit_cost": 0.55, "supplier_hint": "Custom tooling"},
            {"component": "Flash memory 16MB", "description": "Asset storage", "category": "Electronics", "quantity": 1, "unit_cost": 0.60, "supplier_hint": "Winbond"},
            {"component": "PCB (4-layer)", "description": "Main board, fabricated & finished", "category": "Electronics", "quantity": 1, "unit_cost": 1.10, "supplier_hint": "JLC / PCB house"},
            {"component": "Passives & connectors", "description": "Resistors, caps, FFC, etc.", "category": "Electronics", "quantity": 1, "unit_cost": 0.90, "supplier_hint": "Distributor"},
            {"component": "Enclosure set (ABS/PC)", "description": "Injection-molded front/back shells", "category": "Enclosure", "quantity": 1, "unit_cost": 1.40, "supplier_hint": "Molder (tooling required)"},
            {"component": "Lens / light guide", "description": "Display window & LED light pipe", "category": "Enclosure", "quantity": 1, "unit_cost": 0.30, "supplier_hint": "Molder"},
            {"component": "Retail packaging", "description": "Box, insert, quick-start guide", "category": "Packaging", "quantity": 1, "unit_cost": 0.85, "supplier_hint": "Print vendor"},
        ]
        if wireless:
            bom.insert(6, {"component": "BLE 5.x module", "description": "Bluetooth Low Energy radio", "category": "Electronics", "quantity": 1, "unit_cost": 1.20, "supplier_hint": "Nordic / pre-certified module"})

        cost_lines = [
            {"label": "PCBA assembly", "category": "assembly", "basis": "per_unit", "amount": 1.50, "notes": "SMT + final assembly labor"},
            {"label": "Functional test", "category": "testing", "basis": "per_unit", "amount": 0.40, "notes": "Fixture-based 100% test"},
            {"label": "Packaging & labor", "category": "packaging", "basis": "per_unit", "amount": 0.50, "notes": "Pack-out"},
            {"label": "Inbound/outbound logistics", "category": "logistics", "basis": "per_unit", "amount": 0.80, "notes": "Freight + duties (varies by market)"},
            {"label": "Factory overhead", "category": "overhead", "basis": "per_unit", "amount": 0.60, "notes": "Allocated"},
            {"label": "Margin (contract mfr)", "category": "margin", "basis": "per_unit", "amount": 1.20, "notes": "CM markup"},
            {"label": "Injection-mold tooling", "category": "tooling", "basis": "one_time", "amount": 18000.00, "notes": "Enclosure + keypad tooling"},
            {"label": "Certification (FCC/CE/safety)", "category": "certification", "basis": "one_time", "amount": 22000.00, "notes": "Lab fees for launch markets"},
            {"label": "NRE / firmware bring-up", "category": "other", "basis": "one_time", "amount": 15000.00, "notes": "Engineering setup"},
        ]

        return {
            "title": title,
            "currency": "USD",
            "target_unit_volume": volume,
            "sections": sections,
            "features": features,
            "bom": bom,
            "cost_lines": cost_lines,
        }


register("mock")(MockProvider)
