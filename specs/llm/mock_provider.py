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

    def complete(self, *, system: str, user: str, max_tokens: int = 4096) -> str:
        """Return a minimal valid voice-prompt JSON array for offline testing."""
        import json as _json
        games = [
            ("Phonics Alphabet", "Letters"),
            ("Word Association", "Words"),
            ("Number Recognition", "Numbers"),
        ]
        prompts = []
        order = 1
        for game, category in games:
            for letter in "ABCDE":
                prompts.append({
                    "game": game,
                    "category": category,
                    "prompt_key": f"{game.lower().replace(' ', '_')}_{letter.lower()}",
                    "prompt_text": f"The letter {letter}. {letter} says its sound.",
                    "order": order,
                })
                order += 1
        return _json.dumps(prompts)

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

    def generate_questions(self, idea: str, safety_block: str = "") -> list[dict]:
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

    def generate_pcb_schematic(
        self,
        mcu_name: str,
        mcu_family: str,
        components_list: str,
        bom_summary: str,
        hw_spec: str,
        firmware_pins: str,
    ) -> dict:
        """Return a realistic mock PCB design package for an ESP32-S3 product."""
        return _mock_esp32s3_pcb(mcu_name)

    def generate_product_architectures(self, product_idea: str, components_data: str) -> dict:
        """Return mock architecture options for a voice-changer style product."""
        idea = product_idea.lower()
        if any(w in idea for w in ["walkie", "radio", "two-way"]):
            return _mock_walkie_talkie_architectures()
        if any(w in idea for w in ["math", "calculator", "learning"]):
            return _mock_math_game_architectures()
        return _mock_voice_changer_architectures()

    def generate_internal_layout(self, product_idea: str, components_data: str, architecture_summary: str = "") -> dict:
        """Return a realistic mock internal layout plan."""
        return {
            "component_positions": {
                "battery": {"x_mm": 4.0, "y_mm": 4.0, "z_mm": 4.0, "orientation": "vertical", "notes": "Li-Po centred at base for low CG"},
                "mcu": {"x_mm": 4.0, "y_mm": 4.0, "z_mm": 55.0, "orientation": "face-up", "notes": "PCB above battery, USB-C aligns to bottom edge"},
                "speaker": {"x_mm": 14.0, "y_mm": 4.0, "z_mm": 95.0, "orientation": "face-up", "notes": "Speaker faces front grille; 3mm acoustic chamber"},
                "wireless": {"x_mm": 4.0, "y_mm": 4.0, "z_mm": 75.0, "orientation": "vertical", "notes": "BT module piggybacks on MCU PCB"},
                "charging": {"x_mm": 28.0, "y_mm": 4.0, "z_mm": 5.0, "orientation": "face-down", "notes": "USB-C port flush with bottom edge"},
            },
            "mounting_requirements": [
                {"component": "MCU PCB", "type": "screw", "notes": "4× M2 boss, 3mm from corners"},
                {"component": "Battery", "type": "adhesive", "notes": "3M VHB foam pad + retention rib"},
                {"component": "Speaker", "type": "snap", "notes": "Speaker basket snaps into circular recess"},
            ],
            "internal_clearances": {
                "min_wall_mm": 2.5,
                "pcb_clearance_mm": 1.0,
                "battery_clearance_mm": 0.8,
                "thermal_notes": "ESP32-S3 peak 500mW — add 2mm vent slot on rear face near MCU",
            },
            "estimated_width_mm": 68.0,
            "estimated_depth_mm": 22.0,
            "estimated_height_mm": 118.0,
            "space_utilization_pct": 71.0,
            "layout_notes": (
                "Battery at base for grip balance. MCU PCB stacks above battery. "
                "Speaker at top to maximise acoustic path length. "
                "USB-C centred on bottom edge. Total internal volume 118cm³, components occupy 71%."
            ),
        }

    def generate_design_concepts(
        self,
        product_idea: str,
        spec_summary: str,
        components_data: str,
        cost_target: str,
        manufacturing_method: str,
        safety_requirements: str,
    ) -> list[dict]:
        return [
            {
                "name": "Compact Handheld — Portrait Grip",
                "style": "Portrait grip, 68×22×118 mm, bright orange ABS, rounded corners ≥3 mm",
                "rationale": "The 36 mm speaker sets the minimum width at 42 mm (speaker + 3 mm wall each side). The 1500 mAh Li-Po (50×35×6 mm) stacks behind the PCB (60×40 mm) in the handle. Portrait orientation puts the speaker at top and 4 effect buttons in the thumb zone. All edges ≥3 mm radius per CPSIA. Total height 118 mm = speaker (36) + wall (5) + buttons zone (40) + battery (35) + walls + clearances.",
                "front_layout": "Top 30%: 36×14 mm speaker grille. Middle 40%: 4×14 mm circular effect buttons in a 2×2 grid (28 mm and 52 mm from left; 70 mm and 86 mm from top). Lower 20%: 3-LED status row centred at 95 mm. Bottom: USB-C port cut-out at 115 mm.",
                "back_layout": "Smooth moulded ABS shell. Grip texture ribs in handle zone (60–105 mm from top). Four M2 Phillips screws at corners (8 mm from each edge). No components visible.",
                "side_layout": "Top edge: 8 mm electret mic hole centred. Bottom edge: USB-C port (9×3.5 mm) centred. Left side: blank. Right side: blank.",
                "component_placement": {
                    "ESP32-S3": {"face": "internal", "x_mm": 10, "y_mm": 55, "orientation": "portrait", "notes": "USB-C pads face bottom edge; antenna toward right side away from battery"},
                    "TP4056 charger": {"face": "internal", "x_mm": 10, "y_mm": 90, "orientation": "any", "notes": "Soldered on main PCB near USB-C port"},
                    "Li-Po 1500mAh": {"face": "internal", "x_mm": 9, "y_mm": 52, "orientation": "portrait", "notes": "Behind PCB; 50×35×6 mm footprint; foam pad on back shell"},
                    "Speaker 36mm": {"face": "internal-top", "x_mm": 16, "y_mm": 6, "orientation": "face-forward", "notes": "Flush against front shell; silicone gasket seals grille edge"},
                    "Electret mic": {"face": "top", "x_mm": 34, "y_mm": 0, "orientation": "face-up", "notes": "Soldered on PCB; hole in top edge aligns to mic opening"},
                },
                "button_placement": [
                    {"name": "Effect 1 — Pitch Down", "face": "front", "x_pct": 0.28, "y_pct": 0.55, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 2 — Robot Voice", "face": "front", "x_pct": 0.72, "y_pct": 0.55, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 3 — Echo", "face": "front", "x_pct": 0.28, "y_pct": 0.70, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 4 — Pitch Up", "face": "front", "x_pct": 0.72, "y_pct": 0.70, "diameter_mm": 14, "shape": "circle"},
                ],
                "speaker_placement": {"face": "front", "x_pct": 0.5, "y_pct": 0.17, "width_mm": 36, "height_mm": 14, "type": "grille"},
                "screen_placement": {},
                "port_placement": [
                    {"name": "USB-C Charging", "face": "bottom", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 9, "height_mm": 3.5},
                    {"name": "Microphone", "face": "top", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 8, "height_mm": 8},
                ],
                "battery_door": {},
                "pcb_mounting": [
                    {"x_mm": 5, "y_mm": 52, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 55, "y_mm": 52, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 5, "y_mm": 88, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 55, "y_mm": 88, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                ],
                "screw_bosses": [
                    {"face": "back", "x_pct": 0.12, "y_pct": 0.07},
                    {"face": "back", "x_pct": 0.88, "y_pct": 0.07},
                    {"face": "back", "x_pct": 0.12, "y_pct": 0.93},
                    {"face": "back", "x_pct": 0.88, "y_pct": 0.93},
                ],
                "outer_width_mm": 68,
                "outer_depth_mm": 22,
                "outer_height_mm": 118,
                "wall_mm": 2.5,
                "material_suggestion": "ABS — bright orange body, black button caps, white LED lens strip",
                "manufacturing_notes": "FDM prototype: front/back vertical split, PETG 0.2 mm layers, 3 perimeters. Injection mould: 2-part tool, 1.5° draft on all vertical walls, gate at bottom parting line. All corners ≥3 mm radius. No exposed metal edges (CPSIA/EN 71).",
            },
            {
                "name": "Wide Landscape — Remote Style",
                "style": "Landscape grip, 128×22×72 mm, yellow ABS, two-tone blue accent panel",
                "rationale": "Landscape orientation spreads 4 buttons across the width — intuitive for small hands like a game controller. Speaker occupies the left zone (42 mm min width). Battery (50 mm long) lies flat across the full width under PCB. Shorter overall height (72 mm) suits younger children who struggle with tall devices.",
                "front_layout": "Left 30% (0–38 mm): 36×14 mm speaker grille centred vertically. Centre-right 60% (44–122 mm): 4 circular 14 mm buttons evenly spaced in one row. Top-right corner: 3-LED status row. Bottom edge: USB-C centred.",
                "back_layout": "Smooth yellow ABS. Anti-slip grip pad in centre. Four M2 screws at corners (8 mm from edges).",
                "side_layout": "Top edge: 8 mm mic hole at 64 mm from left. Bottom edge: USB-C port at 64 mm from left. Left and right sides blank.",
                "component_placement": {
                    "ESP32-S3": {"face": "internal", "x_mm": 40, "y_mm": 10, "orientation": "landscape", "notes": "Centre of PCB; antenna toward right edge away from speaker"},
                    "TP4056 charger": {"face": "internal", "x_mm": 55, "y_mm": 44, "orientation": "any", "notes": "PCB-mounted, bottom edge near USB-C"},
                    "Li-Po 1500mAh": {"face": "internal", "x_mm": 5, "y_mm": 5, "orientation": "landscape", "notes": "50×35 mm flat below PCB; 6 mm thick; clearance 1 mm to walls"},
                    "Speaker 36mm": {"face": "internal-left", "x_mm": 5, "y_mm": 18, "orientation": "face-forward", "notes": "Flush to front shell; gasket seal around grille opening"},
                    "Electret mic": {"face": "top", "x_mm": 64, "y_mm": 0, "orientation": "face-up", "notes": "Top edge hole at horizontal centre"},
                },
                "button_placement": [
                    {"name": "Effect 1 — Pitch Down", "face": "front", "x_pct": 0.42, "y_pct": 0.45, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 2 — Robot Voice", "face": "front", "x_pct": 0.58, "y_pct": 0.45, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 3 — Echo", "face": "front", "x_pct": 0.74, "y_pct": 0.45, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 4 — Pitch Up", "face": "front", "x_pct": 0.90, "y_pct": 0.45, "diameter_mm": 14, "shape": "circle"},
                ],
                "speaker_placement": {"face": "front", "x_pct": 0.16, "y_pct": 0.45, "width_mm": 36, "height_mm": 14, "type": "grille"},
                "screen_placement": {},
                "port_placement": [
                    {"name": "USB-C Charging", "face": "bottom", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 9, "height_mm": 3.5},
                    {"name": "Microphone", "face": "top", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 8, "height_mm": 8},
                ],
                "battery_door": {},
                "pcb_mounting": [
                    {"x_mm": 6, "y_mm": 6, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 110, "y_mm": 6, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 6, "y_mm": 50, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 110, "y_mm": 50, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                ],
                "screw_bosses": [
                    {"face": "back", "x_pct": 0.06, "y_pct": 0.10},
                    {"face": "back", "x_pct": 0.94, "y_pct": 0.10},
                    {"face": "back", "x_pct": 0.06, "y_pct": 0.90},
                    {"face": "back", "x_pct": 0.94, "y_pct": 0.90},
                ],
                "outer_width_mm": 128,
                "outer_depth_mm": 22,
                "outer_height_mm": 72,
                "wall_mm": 2.5,
                "material_suggestion": "ABS — bright yellow body, blue accent stripe around speaker zone",
                "manufacturing_notes": "FDM prototype: horizontal split (front/back shell). Injection mould: gate at left side, 1.5° draft. Speaker zone can be two-shot or insert-moulded blue panel. ≥3 mm radius all edges.",
            },
            {
                "name": "Microphone Wedge — Handheld Mic Style",
                "style": "Tapered mic body, 48×32×145 mm, silver-grey ABS with colour grip ring",
                "rationale": "Styling the product as a real microphone makes it immediately recognisable as a voice-changer toy. The 36 mm speaker sits in a round dome head (top face grille). The 60×40 mm PCB and 50×35 mm battery stack vertically in the handle. Height 145 mm = dome (48) + PCB/battery stack (82) + USB-C pocket (10) + wall clearances.",
                "front_layout": "Top dome face: 36 mm round speaker grille. Upper body (48–70 mm): mic hole 8 mm circle. Middle body (72–100 mm): 2×2 grid of 14 mm buttons. Body (105–112 mm): 3-LED status strip. Bottom pocket: USB-C.",
                "back_layout": "Smooth tapered shell. Grip ribs (silicone over-mould or texture) from 80–130 mm. Two M2 screws mid-body (50 mm and 110 mm from top), two at lower body.",
                "side_layout": "Taper from 48 mm wide at dome to 38 mm at handle base. Left/right sides blank. Bottom edge: USB-C centred. Top (dome): round grille, mic hole on face.",
                "component_placement": {
                    "ESP32-S3": {"face": "internal-handle", "x_mm": 4, "y_mm": 55, "orientation": "portrait", "notes": "Vertical in handle; antenna toward top away from USB-C"},
                    "TP4056 charger": {"face": "internal-handle", "x_mm": 4, "y_mm": 102, "orientation": "any", "notes": "Near USB-C at bottom; on main PCB"},
                    "Li-Po 1500mAh": {"face": "internal-handle", "x_mm": 4, "y_mm": 58, "orientation": "portrait", "notes": "Behind PCB; 50 mm length fits in handle zone"},
                    "Speaker 36mm": {"face": "internal-top", "x_mm": 6, "y_mm": 6, "orientation": "face-up", "notes": "Dome cap; round grille cut into top face"},
                    "Electret mic": {"face": "front", "x_mm": 24, "y_mm": 60, "orientation": "face-forward", "notes": "PCB-mounted; 8 mm hole in front body face at 58 mm from top"},
                },
                "button_placement": [
                    {"name": "Effect 1 — Pitch Down", "face": "front", "x_pct": 0.28, "y_pct": 0.55, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 2 — Robot Voice", "face": "front", "x_pct": 0.72, "y_pct": 0.55, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 3 — Echo", "face": "front", "x_pct": 0.28, "y_pct": 0.67, "diameter_mm": 14, "shape": "circle"},
                    {"name": "Effect 4 — Pitch Up", "face": "front", "x_pct": 0.72, "y_pct": 0.67, "diameter_mm": 14, "shape": "circle"},
                ],
                "speaker_placement": {"face": "top", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 36, "height_mm": 36, "type": "round_grille"},
                "screen_placement": {},
                "port_placement": [
                    {"name": "USB-C Charging", "face": "bottom", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 9, "height_mm": 3.5},
                    {"name": "Microphone", "face": "front", "x_pct": 0.5, "y_pct": 0.38, "width_mm": 8, "height_mm": 8},
                ],
                "battery_door": {},
                "pcb_mounting": [
                    {"x_mm": 4, "y_mm": 53, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 34, "y_mm": 53, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 4, "y_mm": 90, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                    {"x_mm": 34, "y_mm": 90, "boss_diameter_mm": 3.2, "screw_size": "M2"},
                ],
                "screw_bosses": [
                    {"face": "back", "x_pct": 0.15, "y_pct": 0.38},
                    {"face": "back", "x_pct": 0.85, "y_pct": 0.38},
                    {"face": "back", "x_pct": 0.15, "y_pct": 0.78},
                    {"face": "back", "x_pct": 0.85, "y_pct": 0.78},
                ],
                "outer_width_mm": 48,
                "outer_depth_mm": 32,
                "outer_height_mm": 145,
                "wall_mm": 2.8,
                "material_suggestion": "ABS — metallic silver body, coloured grip ring (red/blue/green option), chrome-look dome trim ring",
                "manufacturing_notes": "FDM prototype: vertical split (left/right half-shells) + separate dome cap. Injection mould: 3-part tool (body 2-part + dome cap). Silicone over-mould grip optional. ≥3 mm radius everywhere. Dome to body joint uses snap ring. All buttons captive from inside.",
            },
        ]

    def generate_enclosure(self, product_idea: str, product_spec: str, components_list: str) -> dict:
        return {
            "shape": "handheld",
            "width_mm": 110,
            "depth_mm": 65,
            "height_mm": 38,
            "wall_mm": 2.5,
            "description": "Handheld elongated enclosure with mic at top and speaker grille on front face.",
            "cutouts": [
                {"name": "Microphone hole", "face": "top", "type": "circle", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 8, "height_mm": 8, "notes": "Electret mic opening"},
                {"name": "Speaker grille", "face": "front", "type": "grille", "x_pct": 0.5, "y_pct": 0.6, "width_mm": 50, "height_mm": 20, "notes": "4x8 array of 2mm holes"},
                {"name": "Effect button 1", "face": "front", "type": "circle", "x_pct": 0.2, "y_pct": 0.2, "width_mm": 10, "height_mm": 10, "notes": "Pitch down"},
                {"name": "Effect button 2", "face": "front", "type": "circle", "x_pct": 0.4, "y_pct": 0.2, "width_mm": 10, "height_mm": 10, "notes": "Robot voice"},
                {"name": "Effect button 3", "face": "front", "type": "circle", "x_pct": 0.6, "y_pct": 0.2, "width_mm": 10, "height_mm": 10, "notes": "Echo"},
                {"name": "Effect button 4", "face": "front", "type": "circle", "x_pct": 0.8, "y_pct": 0.2, "width_mm": 10, "height_mm": 10, "notes": "Pitch up"},
                {"name": "LED row", "face": "front", "type": "rect", "x_pct": 0.5, "y_pct": 0.85, "width_mm": 40, "height_mm": 5, "notes": "4x LED indicators"},
                {"name": "USB-C charging", "face": "bottom", "type": "rect", "x_pct": 0.5, "y_pct": 0.5, "width_mm": 12, "height_mm": 4, "notes": "Charging port"}
            ],
            "print_notes": "Print in bright ABS or PETG; apply smooth finish to grip area."
        }

    def generate_firmware(
        self,
        mcu_name: str,
        mcu_family: str,
        hw_spec: str,
        sw_spec: str,
        features: str,
        bom_summary: str,
    ) -> str:
        """Return realistic mock firmware for the detected MCU family."""
        family = mcu_family.lower()
        name = mcu_name or "Unknown MCU"

        if "esp32" in family or "esp-idf" in family:
            return _mock_esp32_firmware(name)
        elif "stm32" in family or "hal" in family:
            return _mock_stm32_firmware(name)
        elif "zephyr" in family or "nrf" in family:
            return _mock_nrf52_firmware(name)
        elif "pico" in family or "rp2040" in family:
            return _mock_rp2040_firmware(name)
        else:
            return _mock_generic_firmware(name)

    def generate_specification(
        self,
        idea: str,
        qa_pairs: list[tuple[str, str]],
        volume: int,
        safety_block: str = "",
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


# ---------------------------------------------------------------------------
# Mock firmware templates — realistic structure for each SDK family
# ---------------------------------------------------------------------------
# Mock product architecture data
# ---------------------------------------------------------------------------

def _mock_voice_changer_architectures() -> dict:
    return {
        "category": "voice_changer",
        "category_display": "Voice Changer",
        "architectures": [
            {
                "name": "Megaphone",
                "tagline": "User holds handle and speaks into tip; voice blasts out the front cone",
                "description": (
                    "Classic megaphone form: a flared cone at the front and a pistol-grip handle at the back. "
                    "The speaker fires forward through the cone for maximum projection. "
                    "The user grips the handle and aims the cone away from their face."
                ),
                "form_factor": "cone_with_pistol_handle",
                "grip_type": "pistol",
                "grip_location": "Rear handle, below the cone junction",
                "operating_posture": "Held up at mouth level, cone pointing forward or up",
                "interaction_zones": {
                    "primary": "Trigger button on underside of handle — activate voice effect",
                    "secondary": "Thumb dial on handle side — volume / pitch",
                    "visual_feedback": "LED row on cone body — effect level indicator"
                },
                "component_placement_strategy": {
                    "speaker": "Front face of cone — fires through cone opening, 60-80mm diameter",
                    "microphone": "Handle tip — user speaks directly into the end of the handle",
                    "display": "None — LED indicators only for child-friendly simplicity",
                    "battery": "Handle base — adds counterbalance weight below cone",
                    "pcb": "Cone-handle junction — central mounting, shortest wire runs",
                    "buttons": "Underside of handle grip — accessible by trigger finger"
                },
                "ergonomics": {
                    "target_height_mm": 220,
                    "target_width_mm": 90,
                    "target_depth_mm": 90,
                    "target_weight_g": 190,
                    "grip_diameter_mm": 38,
                    "notes": "Cone angle 40-50 degrees, handle length 120mm fits ages 5+"
                },
                "visual_identity": "Iconic megaphone cone silhouette — universally recognised",
                "category_cues": ["cone shape", "trigger button", "forward-facing grille"]
            },
            {
                "name": "Toy Microphone",
                "tagline": "User holds the stick and sings into the ball top; voice comes out transformed",
                "description": (
                    "Classic pop-star microphone form: round ball head on a cylindrical stick. "
                    "The mic is at the top of the ball, speaker grille wraps the ball body. "
                    "The user holds the stick and speaks or sings into the top."
                ),
                "form_factor": "cylindrical_stick_with_ball_head",
                "grip_type": "finger_curl",
                "grip_location": "Lower two-thirds of cylindrical body",
                "operating_posture": "Held vertically, ball-head up near mouth",
                "interaction_zones": {
                    "primary": "Side button on stick body — activate / cycle effects",
                    "secondary": "Volume ring below ball — twist to adjust",
                    "visual_feedback": "Ring LED around ball neck — pulsing with voice"
                },
                "component_placement_strategy": {
                    "speaker": "Ball head — 360 degree grille around equator",
                    "microphone": "Top of ball head — faces user's mouth",
                    "display": "None — LED ring effect only",
                    "battery": "Bottom of stick — weighted base prevents tipping",
                    "pcb": "Middle of stick — connects mic above to battery below",
                    "buttons": "Upper stick body — reachable by thumb when gripping"
                },
                "ergonomics": {
                    "target_height_mm": 260,
                    "target_width_mm": 55,
                    "target_depth_mm": 55,
                    "target_weight_g": 160,
                    "grip_diameter_mm": 32,
                    "notes": "Stick diameter 32mm — comfortable for children, ball diameter 55mm"
                },
                "visual_identity": "Pop-star microphone shape — instantly recognisable to children",
                "category_cues": ["ball head", "stick grip", "grille around head"]
            },
            {
                "name": "Handheld Communicator",
                "tagline": "User holds a compact rectangular device and speaks into the front grille",
                "description": (
                    "Compact brick-style handheld: microphone and speaker share the front face, "
                    "buttons arrayed below. Optimised for holding flat in the hand or propped on a desk. "
                    "Closest to a walkie-talkie but with effect controls on the front face."
                ),
                "form_factor": "portrait_slab",
                "grip_type": "palm_wrap",
                "grip_location": "Full device — palm wraps around the slab",
                "operating_posture": "Held flat in palm or gripped in one hand, face towards user",
                "interaction_zones": {
                    "primary": "Large effect button on front face — centre",
                    "secondary": "Side volume rocker — accessible by thumb",
                    "visual_feedback": "Small OLED or LCD display on front face"
                },
                "component_placement_strategy": {
                    "speaker": "Upper front face — 40x15mm rectangular grille",
                    "microphone": "Lower front face or bottom edge — picks up speech",
                    "display": "Middle front face — effect name and level",
                    "battery": "Full-width behind PCB — fills depth",
                    "pcb": "Front layer behind display — compact double-side population",
                    "buttons": "Front face below display — effect selection grid"
                },
                "ergonomics": {
                    "target_height_mm": 130,
                    "target_width_mm": 65,
                    "target_depth_mm": 25,
                    "target_weight_g": 145,
                    "grip_diameter_mm": None,
                    "notes": "Slab proportions, rounded corners, 65mm width fits adult and child hand"
                },
                "visual_identity": "Compact communicator with visible grille and display",
                "category_cues": ["front-facing speaker grille", "display", "button grid"]
            },
        ]
    }


def _mock_walkie_talkie_architectures() -> dict:
    return {
        "category": "walkie_talkie",
        "category_display": "Walkie Talkie",
        "architectures": [
            {
                "name": "Classic Radio",
                "tagline": "User holds the radio body, presses PTT button, speaks into the top",
                "description": "Traditional walkie-talkie proportions with antenna, PTT on the side, and speaker on the front face.",
                "form_factor": "portrait_slab_with_antenna",
                "grip_type": "palm_wrap",
                "grip_location": "Lower body, thumb on PTT button",
                "operating_posture": "Held vertically, top near mouth, antenna pointing up",
                "interaction_zones": {
                    "primary": "PTT (push-to-talk) button on left side — large, thumb-accessible",
                    "secondary": "Channel selector on top",
                    "visual_feedback": "Small LED status + optional LCD display"
                },
                "component_placement_strategy": {
                    "speaker": "Upper front face — projects sound toward user's ear",
                    "microphone": "Top edge or upper front — near mouth when held at ear",
                    "display": "Middle front face — channel and battery status",
                    "battery": "Removable pack at rear — slides in from bottom",
                    "pcb": "Internal mid-section",
                    "buttons": "Side-mounted PTT, top rotary for channel/volume"
                },
                "ergonomics": {
                    "target_height_mm": 165,
                    "target_width_mm": 55,
                    "target_depth_mm": 30,
                    "target_weight_g": 210,
                    "grip_diameter_mm": None,
                    "notes": "Rubber grip texture, robust corners for drops"
                },
                "visual_identity": "Antenna stub, PTT button, rugged proportions",
                "category_cues": ["stubby antenna", "PTT button", "speaker grille top front"]
            },
            {
                "name": "Rugged Communicator",
                "tagline": "Armoured body, clip mount, designed for outdoor activity",
                "description": "Military/outdoor inspired form with rubberised side rails, belt clip, and oversized controls for gloved use.",
                "form_factor": "armoured_slab_with_clip",
                "grip_type": "palm_wrap",
                "grip_location": "Side rails with rubber grip",
                "operating_posture": "Clipped to belt or held in hand",
                "interaction_zones": {
                    "primary": "Oversized PTT button — operable with gloves",
                    "secondary": "Top rotary knob — volume and on/off",
                    "visual_feedback": "LED status light, no display for ruggedness"
                },
                "component_placement_strategy": {
                    "speaker": "Front face with protective mesh",
                    "microphone": "Top edge",
                    "display": "None",
                    "battery": "Rear removable pack",
                    "pcb": "Internal",
                    "buttons": "Side PTT, top rotary"
                },
                "ergonomics": {
                    "target_height_mm": 170,
                    "target_width_mm": 60,
                    "target_depth_mm": 35,
                    "target_weight_g": 280,
                    "grip_diameter_mm": None,
                    "notes": "Drop-rated corners, IP54 weather sealing concept"
                },
                "visual_identity": "Rugged rubberised rails, oversized controls, belt clip",
                "category_cues": ["rubber rails", "oversized PTT", "belt clip"]
            }
        ]
    }


def _mock_math_game_architectures() -> dict:
    return {
        "category": "math_game",
        "category_display": "Educational Math Game",
        "architectures": [
            {
                "name": "Handheld Learning Device",
                "tagline": "User holds the device in both hands and presses number buttons to answer questions",
                "description": "Calculator-style landscape slab with number pad, display at top. Both thumbs operate the keypad.",
                "form_factor": "landscape_slab_with_keypad",
                "grip_type": "two_handed",
                "grip_location": "Side edges, thumbs on keypad",
                "operating_posture": "Held horizontally, both thumbs on buttons",
                "interaction_zones": {
                    "primary": "Number keypad — 12 coloured keys",
                    "secondary": "Answer/confirm button — large centre button",
                    "visual_feedback": "Display shows question and score"
                },
                "component_placement_strategy": {
                    "speaker": "Back face — answers read aloud",
                    "microphone": "None",
                    "display": "Upper front face — landscape orientation",
                    "battery": "Back — full width cell",
                    "pcb": "Behind display",
                    "buttons": "Lower front face — 12-key grid"
                },
                "ergonomics": {
                    "target_height_mm": 80,
                    "target_width_mm": 155,
                    "target_depth_mm": 18,
                    "target_weight_g": 130,
                    "grip_diameter_mm": None,
                    "notes": "Wide landscape for two-thumb use, thin for backpack portability"
                },
                "visual_identity": "Bright coloured keypad, landscape screen",
                "category_cues": ["number keypad", "landscape display", "bright button colours"]
            }
        ]
    }


# ---------------------------------------------------------------------------

def _mock_esp32s3_pcb(mcu_name: str) -> dict:
    return {
        "pin_assignments": [
            {"gpio": 11, "net_name": "LCD_MOSI",  "component": "Display (ST7789/SSD1306)", "component_pin": "SDA/MOSI", "direction": "output",        "notes": "SPI2 MOSI — 80 MHz max"},
            {"gpio": 12, "net_name": "LCD_SCLK",  "component": "Display (ST7789/SSD1306)", "component_pin": "SCL/CLK",  "direction": "output",        "notes": "SPI2 clock"},
            {"gpio": 10, "net_name": "LCD_CS",    "component": "Display (ST7789/SSD1306)", "component_pin": "CS",       "direction": "output",        "notes": "SPI2 chip select — pull high at boot"},
            {"gpio": 13, "net_name": "LCD_DC",    "component": "Display (ST7789/SSD1306)", "component_pin": "DC/RS",    "direction": "output",        "notes": "Data/command select"},
            {"gpio": 14, "net_name": "LCD_RST",   "component": "Display (ST7789/SSD1306)", "component_pin": "RST",      "direction": "output",        "notes": "Active-low reset — 10 kΩ pull-up to 3.3 V"},
            {"gpio":  9, "net_name": "LCD_BL",    "component": "Display backlight LED",    "component_pin": "Anode",    "direction": "output",        "notes": "PWM backlight via LEDC ch0 — series 10 Ω"},
            {"gpio":  4, "net_name": "I2S_BCLK",  "component": "MAX98357A / Class-D Amp", "component_pin": "BCLK",     "direction": "output",        "notes": "I2S bit clock"},
            {"gpio":  5, "net_name": "I2S_LRCLK", "component": "MAX98357A / Class-D Amp", "component_pin": "LRC",      "direction": "output",        "notes": "I2S word select (left/right clock)"},
            {"gpio":  6, "net_name": "I2S_DOUT",  "component": "MAX98357A / Class-D Amp", "component_pin": "DIN",      "direction": "output",        "notes": "I2S serial data"},
            {"gpio":  7, "net_name": "AMP_SD",    "component": "MAX98357A / Class-D Amp", "component_pin": "SD",       "direction": "output",        "notes": "Amp shutdown — high=enabled; sequence AFTER I2S clock"},
            {"gpio": 36, "net_name": "BTN_A",     "component": "Tactile button A",         "component_pin": "1",        "direction": "input",         "notes": "Active-low; 10 kΩ pull-up; 100 nF debounce cap to GND"},
            {"gpio": 35, "net_name": "BTN_B",     "component": "Tactile button B",         "component_pin": "1",        "direction": "input",         "notes": "Active-low; 10 kΩ pull-up; 100 nF debounce cap to GND"},
            {"gpio": 37, "net_name": "BTN_UP",    "component": "Tactile button UP",        "component_pin": "1",        "direction": "input",         "notes": "Active-low; 10 kΩ pull-up; 100 nF debounce cap to GND"},
            {"gpio": 38, "net_name": "BTN_DN",    "component": "Tactile button DOWN",      "component_pin": "1",        "direction": "input",         "notes": "Active-low; 10 kΩ pull-up; 100 nF debounce cap to GND"},
            {"gpio":  1, "net_name": "BATT_ADC",  "component": "Battery voltage divider",  "component_pin": "MID",      "direction": "input",         "notes": "ADC1 CH0 — 100 kΩ / 100 kΩ divider; 100 nF filter cap"},
            {"gpio": 19, "net_name": "USB_D_N",   "component": "USB-C connector",          "component_pin": "D−",       "direction": "bidirectional", "notes": "USB 2.0 D− — 22 Ω series resistor"},
            {"gpio": 20, "net_name": "USB_D_P",   "component": "USB-C connector",          "component_pin": "D+",       "direction": "bidirectional", "notes": "USB 2.0 D+ — 22 Ω series resistor"},
            {"gpio": 18, "net_name": "CHG_STAT",  "component": "TP4056 charger",           "component_pin": "CHRG",     "direction": "input",         "notes": "Charge status LED / GPIO input — active low"},
        ],
        "power_nets": [
            {"net": "VBAT",    "voltage": "3.0–4.2 V", "source": "Li-Po battery",       "consumers": ["TP4056 charger", "Protection MOSFET"]},
            {"net": "VCC_3V3", "voltage": "3.3 V",     "source": "AMS1117-3.3 LDO",     "consumers": ["ESP32-S3", "Display", "Flash memory", "Buttons pull-ups"]},
            {"net": "VCC_5V",  "voltage": "5 V",       "source": "USB-C VBUS",          "consumers": ["TP4056 charger input", "MAX98357A (if 5 V variant)"]},
            {"net": "GND",     "voltage": "0 V",       "source": "Common ground plane", "consumers": ["All components"]},
        ],
        "checklist": [
            {"category": "Power",   "item": "100 nF + 10 µF decoupling caps on ESP32-S3 VCC and 3V3 pins (place within 1 mm of pins)", "critical": True,  "reference": "ESP32-S3 Hardware Design Guidelines §4.1"},
            {"category": "Power",   "item": "AMS1117-3.3 LDO: 10 µF input cap + 10 µF output cap; check 1 A current rating vs. peak load", "critical": True,  "reference": "AMS1117 datasheet §7"},
            {"category": "Power",   "item": "TP4056 charge current resistor RPROG = 1.2 kΩ → 1000 mA; confirm battery supports 1C charge", "critical": True,  "reference": "TP4056 datasheet Table 1"},
            {"category": "Power",   "item": "Battery protection IC (DW01A + FS8205) between battery and load — over-voltage, under-voltage, over-current", "critical": True,  "reference": "IEC 62133"},
            {"category": "RF",      "item": "ESP32-S3 antenna keepout: no copper (GND or signal) within 3 mm of chip antenna on all layers", "critical": True,  "reference": "ESP32-S3 Hardware Design Guidelines §2.3"},
            {"category": "RF",      "item": "Place ESP32-S3 module at board edge so antenna extends beyond PCB outline", "critical": True,  "reference": "ESP32-S3 Hardware Design Guidelines §2.2"},
            {"category": "Signal",  "item": "SPI traces (LCD_MOSI, LCD_SCLK) max 5 cm, matched length ±0.5 mm, 50 Ω controlled impedance", "critical": False, "reference": "IPC-2141A"},
            {"category": "Signal",  "item": "10 kΩ pull-up resistors on LCD_CS and LCD_RST to prevent floating during boot", "critical": True,  "reference": "ST7789 datasheet §8.1"},
            {"category": "Signal",  "item": "Series 22 Ω resistors on USB D+ and D− for EMI suppression", "critical": True,  "reference": "USB 2.0 spec §7.1.4"},
            {"category": "Signal",  "item": "100 nF filter cap on BATT_ADC node before voltage divider — remove AC noise from ADC reading", "critical": False, "reference": "ESP32-S3 ADC Guidelines"},
            {"category": "Signal",  "item": "I2S traces (BCLK, LRCLK, DOUT) routed away from SPI bus — minimum 3 mm separation", "critical": False, "reference": "Layout best practice"},
            {"category": "Safety",  "item": "Volume-limit resistor on speaker output OR firmware AUDIO_MAX_VOLUME ≤ 70% — EN 50332-1 children's audio", "critical": True,  "reference": "EN 50332-1 / IEC 60065"},
            {"category": "Safety",  "item": "All exposed metal (USB shell, mounting holes) connected to GND with TVS diode for ESD protection", "critical": True,  "reference": "IEC 61000-4-2"},
            {"category": "Thermal", "item": "MAX98357A thermal pad must connect to GND copper pour — minimum 4 vias to inner/bottom ground plane", "critical": False, "reference": "MAX98357A datasheet §Layout"},
            {"category": "Safety",  "item": "Place polyfuse (500 mA) on VBUS between USB-C connector and TP4056 input", "critical": True,  "reference": "UL 60950-1"},
        ],
        "passive_components": [
            {"ref": "C1",  "value": "100 nF", "type": "capacitor", "net_a": "VCC_3V3", "net_b": "GND", "purpose": "decoupling — ESP32-S3 VCC"},
            {"ref": "C2",  "value": "10 µF",  "type": "capacitor", "net_a": "VCC_3V3", "net_b": "GND", "purpose": "bulk decoupling — LDO output"},
            {"ref": "C3",  "value": "100 nF", "type": "capacitor", "net_a": "VCC_3V3", "net_b": "GND", "purpose": "decoupling — display VCC"},
            {"ref": "C4",  "value": "100 nF", "type": "capacitor", "net_a": "BATT_ADC","net_b": "GND", "purpose": "ADC filter"},
            {"ref": "C5",  "value": "10 µF",  "type": "capacitor", "net_a": "VCC_5V",  "net_b": "GND", "purpose": "bulk — LDO input / USB VBUS"},
            {"ref": "C6",  "value": "100 nF", "type": "capacitor", "net_a": "BTN_A",   "net_b": "GND", "purpose": "button debounce"},
            {"ref": "C7",  "value": "100 nF", "type": "capacitor", "net_a": "BTN_B",   "net_b": "GND", "purpose": "button debounce"},
            {"ref": "C8",  "value": "100 nF", "type": "capacitor", "net_a": "BTN_UP",  "net_b": "GND", "purpose": "button debounce"},
            {"ref": "C9",  "value": "100 nF", "type": "capacitor", "net_a": "BTN_DN",  "net_b": "GND", "purpose": "button debounce"},
            {"ref": "R1",  "value": "10 kΩ",  "type": "resistor",  "net_a": "VCC_3V3", "net_b": "LCD_CS",  "purpose": "pull-up — prevent float at boot"},
            {"ref": "R2",  "value": "10 kΩ",  "type": "resistor",  "net_a": "VCC_3V3", "net_b": "LCD_RST", "purpose": "pull-up — display reset line"},
            {"ref": "R3",  "value": "10 kΩ",  "type": "resistor",  "net_a": "VCC_3V3", "net_b": "BTN_A",   "purpose": "pull-up — button A"},
            {"ref": "R4",  "value": "10 kΩ",  "type": "resistor",  "net_a": "VCC_3V3", "net_b": "BTN_B",   "purpose": "pull-up — button B"},
            {"ref": "R5",  "value": "10 kΩ",  "type": "resistor",  "net_a": "VCC_3V3", "net_b": "BTN_UP",  "purpose": "pull-up — button UP"},
            {"ref": "R6",  "value": "10 kΩ",  "type": "resistor",  "net_a": "VCC_3V3", "net_b": "BTN_DN",  "purpose": "pull-up — button DOWN"},
            {"ref": "R7",  "value": "100 kΩ", "type": "resistor",  "net_a": "VBAT",    "net_b": "BATT_ADC","purpose": "battery voltage divider top"},
            {"ref": "R8",  "value": "100 kΩ", "type": "resistor",  "net_a": "BATT_ADC","net_b": "GND",     "purpose": "battery voltage divider bottom"},
            {"ref": "R9",  "value": "22 Ω",   "type": "resistor",  "net_a": "USB_D_N", "net_b": "ESP_DM",  "purpose": "USB D− series termination"},
            {"ref": "R10", "value": "22 Ω",   "type": "resistor",  "net_a": "USB_D_P", "net_b": "ESP_DP",  "purpose": "USB D+ series termination"},
            {"ref": "R11", "value": "1.2 kΩ", "type": "resistor",  "net_a": "VCC_3V3", "net_b": "TP4056_PROG", "purpose": "TP4056 charge current → 1000 mA"},
            {"ref": "R12", "value": "10 Ω",   "type": "resistor",  "net_a": "LCD_BL",  "net_b": "LCD_BL_LED",  "purpose": "backlight current limit"},
            {"ref": "F1",  "value": "500 mA", "type": "ferrite",   "net_a": "USB_VBUS","net_b": "VCC_5V",  "purpose": "polyfuse — overcurrent protection on VBUS"},
        ],
        "kicad_netlist": """\
(export (version "E")
  (design
    (source "specforge_ai_generated.kicad_sch")
    (date "2026-06-15")
    (tool "SpecForge AI PCB Agent v1.0")
    (sheet (number "1") (name "/") (tstamps "/"))
  )
  (components
    (comp (ref "U1")
      (value "ESP32-S3-WROOM-1")
      (footprint "RF_Module:ESP32-S3-WROOM-1U")
      (description "ESP32-S3 WiFi+BT module, 16MB flash, PCB antenna")
      (fields (field (name "Datasheet") "https://www.espressif.com/sites/default/files/documentation/esp32-s3-wroom-1_wroom-1u_datasheet_en.pdf"))
    )
    (comp (ref "U2")
      (value "AMS1117-3.3")
      (footprint "Package_TO_SOT_SMD:SOT-223-3_TabPin2")
      (description "1A LDO 3.3V regulator")
    )
    (comp (ref "U3")
      (value "TP4056")
      (footprint "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
      (description "1A Li-Po battery charger with protection")
    )
    (comp (ref "U4")
      (value "MAX98357AETE+T")
      (footprint "Package_DFN_QFN:QFN-16-1EP_3x3mm_P0.5mm_EP1.65x1.65mm")
      (description "3W Class-D mono audio amplifier, I2S input")
    )
    (comp (ref "J1")
      (value "USB_C_Receptacle")
      (footprint "Connector_USB:USB_C_Receptacle_GCT_USB4105")
      (description "USB-C receptacle for charging and firmware flashing")
    )
    (comp (ref "J2")
      (value "Display_FFC_Connector")
      (footprint "Connector_FFC-FPC:Hirose_FH12-10S-0.5SH_1x10-1MP_P0.5mm_Horizontal")
      (description "10-pin FFC connector to OLED/LCD display module")
    )
    (comp (ref "J3")
      (value "Speaker_2P")
      (footprint "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical")
      (description "2-pin speaker connector")
    )
    (comp (ref "J4")
      (value "Battery_2P")
      (footprint "Connector_JST:JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal")
      (description "JST PH 2-pin Li-Po battery connector")
    )
    (comp (ref "SW1") (value "BTN_A")  (footprint "Button_Switch_SMD:SW_SPST_PTS645") (description "Tactile switch — Button A"))
    (comp (ref "SW2") (value "BTN_B")  (footprint "Button_Switch_SMD:SW_SPST_PTS645") (description "Tactile switch — Button B"))
    (comp (ref "SW3") (value "BTN_UP") (footprint "Button_Switch_SMD:SW_SPST_PTS645") (description "Tactile switch — Up"))
    (comp (ref "SW4") (value "BTN_DN") (footprint "Button_Switch_SMD:SW_SPST_PTS645") (description "Tactile switch — Down"))
    (comp (ref "C1")  (value "100nF/50V X7R 0402") (footprint "Capacitor_SMD:C_0402_1005Metric") (description "Decoupling — ESP32 VCC"))
    (comp (ref "C2")  (value "10uF/10V X5R 0805")  (footprint "Capacitor_SMD:C_0805_2012Metric") (description "Bulk — LDO output"))
    (comp (ref "C3")  (value "100nF/50V X7R 0402") (footprint "Capacitor_SMD:C_0402_1005Metric") (description "Decoupling — display"))
    (comp (ref "C4")  (value "100nF/50V X7R 0402") (footprint "Capacitor_SMD:C_0402_1005Metric") (description "ADC filter"))
    (comp (ref "C5")  (value "10uF/16V X5R 0805")  (footprint "Capacitor_SMD:C_0805_2012Metric") (description "Bulk — LDO input"))
    (comp (ref "C6")  (value "100nF/50V X7R 0402") (footprint "Capacitor_SMD:C_0402_1005Metric") (description "Button debounce A"))
    (comp (ref "C7")  (value "100nF/50V X7R 0402") (footprint "Capacitor_SMD:C_0402_1005Metric") (description "Button debounce B"))
    (comp (ref "C8")  (value "100nF/50V X7R 0402") (footprint "Capacitor_SMD:C_0402_1005Metric") (description "Button debounce UP"))
    (comp (ref "C9")  (value "100nF/50V X7R 0402") (footprint "Capacitor_SMD:C_0402_1005Metric") (description "Button debounce DN"))
    (comp (ref "R1")  (value "10k 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "Pull-up LCD_CS"))
    (comp (ref "R2")  (value "10k 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "Pull-up LCD_RST"))
    (comp (ref "R3")  (value "10k 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "Pull-up BTN_A"))
    (comp (ref "R4")  (value "10k 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "Pull-up BTN_B"))
    (comp (ref "R5")  (value "10k 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "Pull-up BTN_UP"))
    (comp (ref "R6")  (value "10k 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "Pull-up BTN_DN"))
    (comp (ref "R7")  (value "100k 0402")  (footprint "Resistor_SMD:R_0402_1005Metric") (description "Batt divider top"))
    (comp (ref "R8")  (value "100k 0402")  (footprint "Resistor_SMD:R_0402_1005Metric") (description "Batt divider bot"))
    (comp (ref "R9")  (value "22R 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "USB D− termination"))
    (comp (ref "R10") (value "22R 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "USB D+ termination"))
    (comp (ref "R11") (value "1.2k 0402")  (footprint "Resistor_SMD:R_0402_1005Metric") (description "TP4056 charge current 1A"))
    (comp (ref "R12") (value "10R 0402")   (footprint "Resistor_SMD:R_0402_1005Metric") (description "Backlight current limit"))
    (comp (ref "F1")  (value "MF-MSMF050-2 500mA") (footprint "Fuse:Fuse_0805_2012Metric") (description "Polyfuse VBUS"))
  )
  (nets
    (net (code "1") (name "GND")
      (node (ref "U1") (pin "GND")) (node (ref "U2") (pin "GND"))
      (node (ref "U3") (pin "GND")) (node (ref "U4") (pin "GND"))
      (node (ref "J1") (pin "GND")) (node (ref "C1") (pin "2"))
      (node (ref "C2") (pin "2"))   (node (ref "C3") (pin "2"))
      (node (ref "C4") (pin "2"))   (node (ref "C5") (pin "2"))
      (node (ref "C6") (pin "2"))   (node (ref "C7") (pin "2"))
      (node (ref "C8") (pin "2"))   (node (ref "C9") (pin "2"))
      (node (ref "R8") (pin "2"))
    )
    (net (code "2") (name "VCC_3V3")
      (node (ref "U1") (pin "3V3")) (node (ref "U2") (pin "OUT"))
      (node (ref "C1") (pin "1"))   (node (ref "C2") (pin "1"))
      (node (ref "C3") (pin "1"))   (node (ref "R1") (pin "1"))
      (node (ref "R2") (pin "1"))   (node (ref "R3") (pin "1"))
      (node (ref "R4") (pin "1"))   (node (ref "R5") (pin "1"))
      (node (ref "R6") (pin "1"))   (node (ref "R11") (pin "1"))
    )
    (net (code "3") (name "VCC_5V")
      (node (ref "U2") (pin "IN"))  (node (ref "U3") (pin "IN"))
      (node (ref "C5") (pin "1"))   (node (ref "F1") (pin "2"))
    )
    (net (code "4") (name "USB_VBUS")
      (node (ref "J1") (pin "VBUS")) (node (ref "F1") (pin "1"))
    )
    (net (code "5") (name "VBAT")
      (node (ref "J4") (pin "1"))   (node (ref "U3") (pin "BAT"))
      (node (ref "R7") (pin "1"))
    )
    (net (code "6") (name "LCD_MOSI")
      (node (ref "U1") (pin "IO11")) (node (ref "J2") (pin "3"))
    )
    (net (code "7") (name "LCD_SCLK")
      (node (ref "U1") (pin "IO12")) (node (ref "J2") (pin "4"))
    )
    (net (code "8") (name "LCD_CS")
      (node (ref "U1") (pin "IO10")) (node (ref "J2") (pin "5"))
      (node (ref "R1") (pin "2"))
    )
    (net (code "9") (name "LCD_DC")
      (node (ref "U1") (pin "IO13")) (node (ref "J2") (pin "6"))
    )
    (net (code "10") (name "LCD_RST")
      (node (ref "U1") (pin "IO14")) (node (ref "J2") (pin "7"))
      (node (ref "R2") (pin "2"))
    )
    (net (code "11") (name "LCD_BL")
      (node (ref "U1") (pin "IO9"))  (node (ref "R12") (pin "1"))
    )
    (net (code "12") (name "I2S_BCLK")
      (node (ref "U1") (pin "IO4"))  (node (ref "U4") (pin "BCLK"))
    )
    (net (code "13") (name "I2S_LRCLK")
      (node (ref "U1") (pin "IO5"))  (node (ref "U4") (pin "LRC"))
    )
    (net (code "14") (name "I2S_DOUT")
      (node (ref "U1") (pin "IO6"))  (node (ref "U4") (pin "DIN"))
    )
    (net (code "15") (name "AMP_SD")
      (node (ref "U1") (pin "IO7"))  (node (ref "U4") (pin "SD"))
    )
    (net (code "16") (name "BTN_A")
      (node (ref "U1") (pin "IO36")) (node (ref "SW1") (pin "1"))
      (node (ref "R3") (pin "2"))    (node (ref "C6") (pin "1"))
    )
    (net (code "17") (name "BTN_B")
      (node (ref "U1") (pin "IO35")) (node (ref "SW2") (pin "1"))
      (node (ref "R4") (pin "2"))    (node (ref "C7") (pin "1"))
    )
    (net (code "18") (name "BTN_UP")
      (node (ref "U1") (pin "IO37")) (node (ref "SW3") (pin "1"))
      (node (ref "R5") (pin "2"))    (node (ref "C8") (pin "1"))
    )
    (net (code "19") (name "BTN_DN")
      (node (ref "U1") (pin "IO38")) (node (ref "SW4") (pin "1"))
      (node (ref "R6") (pin "2"))    (node (ref "C9") (pin "1"))
    )
    (net (code "20") (name "BATT_ADC")
      (node (ref "U1") (pin "IO1"))  (node (ref "R7") (pin "2"))
      (node (ref "R8") (pin "1"))    (node (ref "C4") (pin "1"))
    )
    (net (code "21") (name "USB_D_N")
      (node (ref "J1") (pin "D-"))   (node (ref "R9") (pin "1"))
    )
    (net (code "22") (name "ESP_DM")
      (node (ref "U1") (pin "GPIO19")) (node (ref "R9") (pin "2"))
    )
    (net (code "23") (name "USB_D_P")
      (node (ref "J1") (pin "D+"))   (node (ref "R10") (pin "1"))
    )
    (net (code "24") (name "ESP_DP")
      (node (ref "U1") (pin "GPIO20")) (node (ref "R10") (pin "2"))
    )
    (net (code "25") (name "CHG_STAT")
      (node (ref "U3") (pin "CHRG")) (node (ref "U1") (pin "IO18"))
    )
    (net (code "26") (name "SPEAKER_OUT_P")
      (node (ref "U4") (pin "OUT+")) (node (ref "J3") (pin "1"))
    )
    (net (code "27") (name "SPEAKER_OUT_N")
      (node (ref "U4") (pin "OUT-")) (node (ref "J3") (pin "2"))
    )
  )
)""",
        "schematic_notes": (
            "Power architecture: USB-C VBUS (5V) → polyfuse F1 → TP4056 charger (charges Li-Po via J4) "
            "and AMS1117-3.3 LDO (powers ESP32-S3 and peripherals). "
            "Display connects via FFC J2 on SPI2 host (IO10-IO14). "
            "Audio path: ESP32-S3 I2S (IO4/IO5/IO6) → MAX98357A → 8Ω speaker on J3. "
            "Amp enable (IO7 AMP_SD) must go high AFTER I2S clock is stable to prevent pop. "
            "All four buttons are active-low with hardware debounce (100nF + 10kΩ pull-up). "
            "Battery voltage is monitored via a 1:2 resistor divider on ADC1 CH0 (IO1). "
            "Antenna keepout: keep all copper 3mm away from the ESP32-S3 module's chip antenna end. "
            "_(Mock PCB — set LLM_PROVIDER=anthropic for schematic generated from your exact spec and BOM.)_"
        ),
    }


def _mock_esp32_firmware(mcu_name: str) -> str:
    return f"""\
// === FILE: CMakeLists.txt ===
cmake_minimum_required(VERSION 3.16)
include($ENV{{IDF_PATH}}/tools/cmake/project.cmake)
project(product_firmware)

// === FILE: main/main.c ===
/*
 * Product Firmware — {mcu_name} (ESP-IDF)
 * Generated by SpecForge AI Firmware Agent
 * SDK: ESP-IDF v5.x  Chip: {mcu_name}
 */

#include <stdio.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_sleep.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "driver/i2s.h"
#include "nvs_flash.h"

#include "display.h"
#include "audio.h"
#include "ble.h"
#include "power.h"
#include "app/activity.h"

static const char *TAG = "main";

#define INACTIVITY_TIMEOUT_MS  (60 * 1000)

static EventGroupHandle_t s_app_events;
#define EVENT_USER_INPUT  BIT0
#define EVENT_SLEEP_REQ   BIT1

static void input_task(void *arg) {{
    gpio_config_t io_conf = {{
        .pin_bit_mask = (1ULL << CONFIG_BTN_A_PIN) | (1ULL << CONFIG_BTN_B_PIN)
                      | (1ULL << CONFIG_BTN_UP_PIN) | (1ULL << CONFIG_BTN_DOWN_PIN),
        .mode         = GPIO_MODE_INPUT,
        .pull_up_en   = GPIO_PULLUP_ENABLE,
        .intr_type    = GPIO_INTR_NEGEDGE,
    }};
    gpio_config(&io_conf);

    for (;;) {{
        /* Debounce: wait 20 ms, then signal the app task */
        vTaskDelay(pdMS_TO_TICKS(20));
        xEventGroupSetBits(s_app_events, EVENT_USER_INPUT);
        vTaskDelay(pdMS_TO_TICKS(200));  /* key repeat guard */
    }}
}}

static void sleep_watchdog_task(void *arg) {{
    for (;;) {{
        EventBits_t bits = xEventGroupWaitBits(
            s_app_events, EVENT_USER_INPUT, pdTRUE, pdFALSE,
            pdMS_TO_TICKS(INACTIVITY_TIMEOUT_MS));

        if (!(bits & EVENT_USER_INPUT)) {{
            ESP_LOGI(TAG, "Inactivity timeout — entering light sleep");
            display_backlight_off();
            esp_sleep_enable_gpio_wakeup();
            esp_light_sleep_start();
            display_backlight_on();
        }}
    }}
}}

void app_main(void) {{
    ESP_LOGI(TAG, "Booting product firmware ({mcu_name})");

    /* NVS — needed by BLE stack */
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {{
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }}
    ESP_ERROR_CHECK(ret);

    s_app_events = xEventGroupCreate();

    /* Peripheral init */
    display_init();
    audio_init();
    ble_init();
    power_monitor_init();

    /* Splash screen */
    display_show_splash();
    vTaskDelay(pdMS_TO_TICKS(1500));

    /* Launch tasks */
    xTaskCreate(input_task,         "input",   2048, NULL, 5, NULL);
    xTaskCreate(sleep_watchdog_task,"sleep_wd",2048, NULL, 3, NULL);
    xTaskCreate(activity_task,      "activity",4096, NULL, 4, NULL);

    ESP_LOGI(TAG, "All tasks launched");
}}

// === FILE: main/display.h ===
#pragma once
void display_init(void);
void display_show_splash(void);
void display_backlight_on(void);
void display_backlight_off(void);
void display_draw_text(int x, int y, const char *text);
void display_clear(uint16_t colour);

// === FILE: main/display.c ===
#include "display.h"
#include "driver/spi_master.h"
#include "driver/gpio.h"
#include "esp_log.h"

#define TAG "display"

/* SPI bus pins — adjust to your schematic */
#define PIN_MOSI  23
#define PIN_CLK   18
#define PIN_CS    5
#define PIN_DC    2
#define PIN_RST   4
#define PIN_BL    15

static spi_device_handle_t s_spi;

void display_init(void) {{
    spi_bus_config_t buscfg = {{
        .mosi_io_num   = PIN_MOSI,
        .miso_io_num   = -1,
        .sclk_io_num   = PIN_CLK,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = 320 * 240 * 2,
    }};
    spi_bus_initialize(SPI2_HOST, &buscfg, SPI_DMA_CH_AUTO);

    spi_device_interface_config_t devcfg = {{
        .clock_speed_hz = 40 * 1000 * 1000,
        .mode           = 0,
        .spics_io_num   = PIN_CS,
        .queue_size     = 7,
    }};
    spi_bus_add_device(SPI2_HOST, &devcfg, &s_spi);

    gpio_set_direction(PIN_DC,  GPIO_MODE_OUTPUT);
    gpio_set_direction(PIN_RST, GPIO_MODE_OUTPUT);
    gpio_set_direction(PIN_BL,  GPIO_MODE_OUTPUT);

    /* Hardware reset */
    gpio_set_level(PIN_RST, 0); vTaskDelay(pdMS_TO_TICKS(10));
    gpio_set_level(PIN_RST, 1); vTaskDelay(pdMS_TO_TICKS(120));

    display_backlight_on();
    ESP_LOGI(TAG, "Display initialised (320x240 IPS)");
}}

void display_backlight_on(void)  {{ gpio_set_level(PIN_BL, 1); }}
void display_backlight_off(void) {{ gpio_set_level(PIN_BL, 0); }}
void display_show_splash(void)   {{ display_clear(0x001F); /* blue */ }}
void display_clear(uint16_t c)   {{ /* fill framebuffer — DMA transfer */ }}
void display_draw_text(int x, int y, const char *text) {{ /* render with bitmap font */ }}

// === FILE: main/audio.h ===
#pragma once
void audio_init(void);
void audio_play_tone(uint32_t freq_hz, uint32_t duration_ms);
void audio_play_clip(const uint8_t *pcm, size_t len);

// === FILE: main/audio.c ===
#include "audio.h"
#include "driver/i2s.h"
#include "esp_log.h"
#define TAG "audio"
#define I2S_PORT I2S_NUM_0
#define SAMPLE_RATE 22050

void audio_init(void) {{
    i2s_config_t cfg = {{
        .mode                 = I2S_MODE_MASTER | I2S_MODE_TX,
        .sample_rate          = SAMPLE_RATE,
        .bits_per_sample      = I2S_BITS_PER_SAMPLE_16BIT,
        .channel_format       = I2S_CHANNEL_FMT_ONLY_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .dma_buf_count        = 8,
        .dma_buf_len          = 64,
        .use_apll             = false,
    }};
    i2s_driver_install(I2S_PORT, &cfg, 0, NULL);
    ESP_LOGI(TAG, "Audio I2S ready @ %d Hz", SAMPLE_RATE);
}}

void audio_play_tone(uint32_t freq_hz, uint32_t duration_ms) {{
    /* Generate simple square wave into I2S DMA buffer */
    static int16_t buf[512];
    uint32_t samples = SAMPLE_RATE * duration_ms / 1000;
    uint32_t period  = SAMPLE_RATE / freq_hz;
    for (uint32_t i = 0; i < samples; i++)
        buf[i % 512] = (i % period < period / 2) ? 8000 : -8000;
    size_t written;
    i2s_write(I2S_PORT, buf, sizeof(buf), &written, portMAX_DELAY);
}}

void audio_play_clip(const uint8_t *pcm, size_t len) {{
    size_t written;
    i2s_write(I2S_PORT, pcm, len, &written, portMAX_DELAY);
}}

// === FILE: main/ble.h ===
#pragma once
void ble_init(void);

// === FILE: main/ble.c ===
#include "ble.h"
#include "esp_bt.h"
#include "esp_gap_ble_api.h"
#include "esp_gatts_api.h"
#include "esp_log.h"
#define TAG "ble"

void ble_init(void) {{
    ESP_ERROR_CHECK(esp_bt_controller_mem_release(ESP_BT_MODE_CLASSIC_BT));
    esp_bt_controller_config_t bt_cfg = BT_CONTROLLER_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_bt_controller_init(&bt_cfg));
    ESP_ERROR_CHECK(esp_bt_controller_enable(ESP_BT_MODE_BLE));
    ESP_ERROR_CHECK(esp_bluedroid_init());
    ESP_ERROR_CHECK(esp_bluedroid_enable());
    ESP_LOGI(TAG, "BLE stack ready");
}}

// === FILE: main/power.h ===
#pragma once
void power_monitor_init(void);
float power_get_battery_pct(void);

// === FILE: main/power.c ===
#include "power.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_log.h"
#define TAG "power"
#define BATT_ADC_CHANNEL ADC_CHANNEL_6   /* GPIO34 */

static adc_oneshot_unit_handle_t s_adc;

void power_monitor_init(void) {{
    adc_oneshot_unit_init_cfg_t cfg = {{ .unit_id = ADC_UNIT_1 }};
    adc_oneshot_new_unit(&cfg, &s_adc);
    adc_oneshot_chan_cfg_t ch = {{
        .bitwidth = ADC_BITWIDTH_12,
        .atten    = ADC_ATTEN_DB_11,
    }};
    adc_oneshot_config_channel(s_adc, BATT_ADC_CHANNEL, &ch);
    ESP_LOGI(TAG, "Battery ADC ready");
}}

float power_get_battery_pct(void) {{
    int raw;
    adc_oneshot_read(s_adc, BATT_ADC_CHANNEL, &raw);
    /* 4096 → 4.2 V (full), 2730 → 3.0 V (empty) */
    float v = raw * 3.3f / 4096.0f * 2.0f;   /* voltage divider ÷2 */
    float pct = (v - 3.0f) / (4.2f - 3.0f) * 100.0f;
    return (pct < 0) ? 0 : (pct > 100) ? 100 : pct;
}}

// === FILE: main/app/activity.h ===
#pragma once
void activity_task(void *arg);

// === FILE: main/app/activity.c ===
#include "activity.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "../display.h"
#include "../audio.h"
#include "esp_log.h"
#define TAG "activity"

void activity_task(void *arg) {{
    ESP_LOGI(TAG, "Activity task started");
    display_draw_text(10, 20, "Welcome!");
    audio_play_tone(880, 200);
    for (;;) {{
        /* Main application loop — handle menu navigation, run selected activity */
        vTaskDelay(pdMS_TO_TICKS(50));
    }}
}}

// === FILE: sdkconfig.defaults ===
CONFIG_BT_ENABLED=y
CONFIG_BT_BLE_ENABLED=y
CONFIG_BT_CONTROLLER_MODE_BLE_ONLY=y
CONFIG_ESP_MAIN_TASK_STACK_SIZE=8192
CONFIG_FREERTOS_HZ=1000

// _(Mock firmware — set LLM_PROVIDER=anthropic for firmware generated from your exact BOM and spec.)_
"""


def _mock_stm32_firmware(mcu_name: str) -> str:
    return f"""\
// === FILE: CMakeLists.txt ===
cmake_minimum_required(VERSION 3.22)
project(product_firmware C ASM)
set(CMAKE_C_STANDARD 11)
add_executable(firmware
    Core/Src/main.c
    Core/Src/display.c
    Core/Src/audio.c
    Core/Src/power.c
    Core/Src/app/activity.c
)
target_include_directories(firmware PRIVATE Core/Inc Drivers/STM32_HAL/Inc)
target_link_libraries(firmware stm32hal freertos)

// === FILE: Core/Inc/main.h ===
#pragma once
#include "stm32g4xx_hal.h"
#include "FreeRTOS.h"
#include "task.h"
#include "timers.h"

/* Board pin definitions */
#define BTN_A_PIN        GPIO_PIN_0
#define BTN_A_PORT       GPIOA
#define DISPLAY_CS_PIN   GPIO_PIN_4
#define DISPLAY_CS_PORT  GPIOA
#define DISPLAY_DC_PIN   GPIO_PIN_5
#define DISPLAY_DC_PORT  GPIOA
#define DISPLAY_RST_PIN  GPIO_PIN_6
#define DISPLAY_RST_PORT GPIOA
#define BACKLIGHT_PIN    GPIO_PIN_7
#define BACKLIGHT_PORT   GPIOA
#define AUDIO_ENABLE_PIN GPIO_PIN_0
#define AUDIO_ENABLE_PORT GPIOB

// === FILE: Core/Src/main.c ===
/*
 * Product Firmware — {mcu_name} (STM32CubeHAL + FreeRTOS)
 * Generated by SpecForge AI Firmware Agent
 */

#include "main.h"
#include "display.h"
#include "audio.h"
#include "power.h"
#include "app/activity.h"

SPI_HandleTypeDef  hspi1;
I2S_HandleTypeDef  hi2s2;
ADC_HandleTypeDef  hadc1;
TIM_HandleTypeDef  htim1;

static void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_SPI1_Init(void);
static void MX_I2S2_Init(void);
static void MX_ADC1_Init(void);

static void vHeartbeatTask(void *pvParameters);
static void vSleepWatchdog(void *pvParameters);

int main(void) {{
    HAL_Init();
    SystemClock_Config();

    MX_GPIO_Init();
    MX_SPI1_Init();
    MX_I2S2_Init();
    MX_ADC1_Init();

    Display_Init(&hspi1);
    Audio_Init(&hi2s2);
    Power_Init(&hadc1);

    Display_ShowSplash();
    HAL_Delay(1500);

    xTaskCreate(vHeartbeatTask,   "HB",       256, NULL, 1, NULL);
    xTaskCreate(vSleepWatchdog,   "SleepWD",  256, NULL, 2, NULL);
    xTaskCreate(vActivityTask,    "Activity", 512, NULL, 3, NULL);

    vTaskStartScheduler();
    /* Should never reach here */
    for (;;);
}}

static void vHeartbeatTask(void *pvParameters) {{
    for (;;) {{
        HAL_GPIO_TogglePin(GPIOC, GPIO_PIN_13);
        vTaskDelay(pdMS_TO_TICKS(500));
    }}
}}

static void vSleepWatchdog(void *pvParameters) {{
    TickType_t last_input = xTaskGetTickCount();
    for (;;) {{
        if ((xTaskGetTickCount() - last_input) > pdMS_TO_TICKS(60000)) {{
            Display_SetBacklight(0);
            HAL_SuspendTick();
            HAL_PWR_EnterSLEEPMode(PWR_MAINREGULATOR_ON, PWR_SLEEPENTRY_WFI);
            HAL_ResumeTick();
            Display_SetBacklight(1);
            last_input = xTaskGetTickCount();
        }}
        vTaskDelay(pdMS_TO_TICKS(1000));
    }}
}}

static void SystemClock_Config(void) {{
    RCC_OscInitTypeDef RCC_OscInitStruct = {{0}};
    RCC_ClkInitTypeDef RCC_ClkInitStruct = {{0}};
    RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI;
    RCC_OscInitStruct.HSIState       = RCC_HSI_ON;
    RCC_OscInitStruct.PLL.PLLState   = RCC_PLL_ON;
    RCC_OscInitStruct.PLL.PLLSource  = RCC_PLLSOURCE_HSI;
    RCC_OscInitStruct.PLL.PLLM       = RCC_PLLM_DIV1;
    RCC_OscInitStruct.PLL.PLLN       = 18;
    RCC_OscInitStruct.PLL.PLLR       = RCC_PLLR_DIV2;
    HAL_RCC_OscConfig(&RCC_OscInitStruct);
    RCC_ClkInitStruct.ClockType      = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK;
    RCC_ClkInitStruct.SYSCLKSource   = RCC_SYSCLKSOURCE_PLLCLK;
    RCC_ClkInitStruct.AHBCLKDivider  = RCC_SYSCLK_DIV1;
    RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV1;
    HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_4);
}}

static void MX_GPIO_Init(void) {{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    GPIO_InitTypeDef GPIO_InitStruct = {{0}};
    GPIO_InitStruct.Pin  = BTN_A_PIN;
    GPIO_InitStruct.Mode = GPIO_MODE_INPUT;
    GPIO_InitStruct.Pull = GPIO_PULLUP;
    HAL_GPIO_Init(BTN_A_PORT, &GPIO_InitStruct);
    GPIO_InitStruct.Pin  = BACKLIGHT_PIN;
    GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
    GPIO_InitStruct.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(BACKLIGHT_PORT, &GPIO_InitStruct);
    HAL_GPIO_WritePin(BACKLIGHT_PORT, BACKLIGHT_PIN, GPIO_PIN_SET);
}}

static void MX_SPI1_Init(void) {{
    hspi1.Instance               = SPI1;
    hspi1.Init.Mode              = SPI_MODE_MASTER;
    hspi1.Init.Direction         = SPI_DIRECTION_2LINES;
    hspi1.Init.DataSize          = SPI_DATASIZE_8BIT;
    hspi1.Init.CLKPolarity       = SPI_POLARITY_LOW;
    hspi1.Init.CLKPhase          = SPI_PHASE_1EDGE;
    hspi1.Init.NSS               = SPI_NSS_SOFT;
    hspi1.Init.BaudRatePrescaler = SPI_BAUDRATEPRESCALER_4;
    hspi1.Init.FirstBit          = SPI_FIRSTBIT_MSB;
    HAL_SPI_Init(&hspi1);
}}

static void MX_I2S2_Init(void) {{
    hi2s2.Instance         = SPI2;
    hi2s2.Init.Mode        = I2S_MODE_MASTER_TX;
    hi2s2.Init.Standard    = I2S_STANDARD_PHILIPS;
    hi2s2.Init.DataFormat  = I2S_DATAFORMAT_16B;
    hi2s2.Init.MCLKOutput  = I2S_MCLKOUTPUT_DISABLE;
    hi2s2.Init.AudioFreq   = I2S_AUDIOFREQ_22K;
    hi2s2.Init.CPOL        = I2S_CPOL_LOW;
    HAL_I2S_Init(&hi2s2);
}}

static void MX_ADC1_Init(void) {{
    hadc1.Instance                   = ADC1;
    hadc1.Init.ClockPrescaler        = ADC_CLOCK_SYNC_PCLK_DIV2;
    hadc1.Init.Resolution            = ADC_RESOLUTION_12B;
    hadc1.Init.DataAlign             = ADC_DATAALIGN_RIGHT;
    hadc1.Init.ScanConvMode          = ADC_SCAN_DISABLE;
    hadc1.Init.ContinuousConvMode    = DISABLE;
    hadc1.Init.NbrOfConversion       = 1;
    HAL_ADC_Init(&hadc1);
}}

// === FILE: Core/Inc/display.h ===
#pragma once
#include "stm32g4xx_hal.h"
void Display_Init(SPI_HandleTypeDef *hspi);
void Display_ShowSplash(void);
void Display_SetBacklight(uint8_t on);
void Display_Clear(uint16_t colour);
void Display_DrawText(uint16_t x, uint16_t y, const char *str, uint16_t colour);

// === FILE: Core/Src/display.c ===
#include "display.h"
#include "main.h"

static SPI_HandleTypeDef *_hspi;

static void _write_cmd(uint8_t cmd) {{
    HAL_GPIO_WritePin(DISPLAY_DC_PORT, DISPLAY_DC_PIN, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(DISPLAY_CS_PORT, DISPLAY_CS_PIN, GPIO_PIN_RESET);
    HAL_SPI_Transmit(_hspi, &cmd, 1, HAL_MAX_DELAY);
    HAL_GPIO_WritePin(DISPLAY_CS_PORT, DISPLAY_CS_PIN, GPIO_PIN_SET);
}}

static void _write_data(uint8_t data) {{
    HAL_GPIO_WritePin(DISPLAY_DC_PORT, DISPLAY_DC_PIN, GPIO_PIN_SET);
    HAL_GPIO_WritePin(DISPLAY_CS_PORT, DISPLAY_CS_PIN, GPIO_PIN_RESET);
    HAL_SPI_Transmit(_hspi, &data, 1, HAL_MAX_DELAY);
    HAL_GPIO_WritePin(DISPLAY_CS_PORT, DISPLAY_CS_PIN, GPIO_PIN_SET);
}}

void Display_Init(SPI_HandleTypeDef *hspi) {{
    _hspi = hspi;
    HAL_GPIO_WritePin(DISPLAY_RST_PORT, DISPLAY_RST_PIN, GPIO_PIN_RESET);
    HAL_Delay(10);
    HAL_GPIO_WritePin(DISPLAY_RST_PORT, DISPLAY_RST_PIN, GPIO_PIN_SET);
    HAL_Delay(120);
    _write_cmd(0x11);  /* Sleep out */
    HAL_Delay(120);
    _write_cmd(0x3A); _write_data(0x55);  /* Pixel format RGB565 */
    _write_cmd(0x29);  /* Display on */
    Display_SetBacklight(1);
}}

void Display_SetBacklight(uint8_t on) {{
    HAL_GPIO_WritePin(BACKLIGHT_PORT, BACKLIGHT_PIN, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}}

void Display_ShowSplash(void) {{ Display_Clear(0x001F); }}
void Display_Clear(uint16_t colour) {{ /* DMA fill — 320*240 pixels */ }}
void Display_DrawText(uint16_t x, uint16_t y, const char *str, uint16_t colour) {{ /* bitmap font blit */ }}

// === FILE: Core/Inc/audio.h ===
#pragma once
#include "stm32g4xx_hal.h"
void Audio_Init(I2S_HandleTypeDef *hi2s);
void Audio_PlayTone(uint32_t freq, uint32_t duration_ms);

// === FILE: Core/Src/audio.c ===
#include "audio.h"
static I2S_HandleTypeDef *_hi2s;
static int16_t _buf[512];

void Audio_Init(I2S_HandleTypeDef *hi2s) {{ _hi2s = hi2s; }}

void Audio_PlayTone(uint32_t freq, uint32_t duration_ms) {{
    uint32_t period = 22050 / freq;
    for (int i = 0; i < 512; i++)
        _buf[i] = (i % period < period / 2) ? 8000 : -8000;
    uint32_t samples = 22050 * duration_ms / 1000;
    for (uint32_t i = 0; i < samples; i += 512)
        HAL_I2S_Transmit(_hi2s, (uint16_t*)_buf, 512, HAL_MAX_DELAY);
}}

// === FILE: Core/Inc/power.h ===
#pragma once
#include "stm32g4xx_hal.h"
void Power_Init(ADC_HandleTypeDef *hadc);
uint8_t Power_GetBatteryPct(void);

// === FILE: Core/Src/power.c ===
#include "power.h"
static ADC_HandleTypeDef *_hadc;
void Power_Init(ADC_HandleTypeDef *hadc) {{ _hadc = hadc; }}
uint8_t Power_GetBatteryPct(void) {{
    HAL_ADC_Start(_hadc);
    HAL_ADC_PollForConversion(_hadc, 10);
    uint32_t raw = HAL_ADC_GetValue(_hadc);
    /* 12-bit ADC, 3.3 V ref, ÷2 divider: 4095→4.2 V, 2730→3.0 V */
    uint32_t mv = raw * 6600 / 4095;
    if (mv >= 4200) return 100;
    if (mv <= 3000) return 0;
    return (uint8_t)((mv - 3000) * 100 / 1200);
}}

// === FILE: Core/Inc/app/activity.h ===
#pragma once
void vActivityTask(void *pvParameters);

// === FILE: Core/Src/app/activity.c ===
#include "app/activity.h"
#include "FreeRTOS.h"
#include "task.h"
#include "display.h"
#include "audio.h"

void vActivityTask(void *pvParameters) {{
    Display_DrawText(10, 20, "Welcome!", 0xFFFF);
    Audio_PlayTone(880, 200);
    for (;;) {{
        /* Main application loop: handle menu, run selected activity */
        vTaskDelay(pdMS_TO_TICKS(50));
    }}
}}

// _(Mock firmware — set LLM_PROVIDER=anthropic for firmware generated from your exact BOM and spec.)_
"""


def _mock_nrf52_firmware(mcu_name: str) -> str:
    return f"""\
// === FILE: CMakeLists.txt ===
cmake_minimum_required(VERSION 3.20)
find_package(Zephyr REQUIRED HINTS $ENV{{ZEPHYR_BASE}})
project(product_firmware)
target_sources(app PRIVATE src/main.c src/display.c src/audio.c src/ble_svc.c)

// === FILE: prj.conf ===
CONFIG_BT=y
CONFIG_BT_PERIPHERAL=y
CONFIG_BT_DEVICE_NAME="ProductDevice"
CONFIG_SPI=y
CONFIG_I2S=y
CONFIG_ADC=y
CONFIG_PM=y
CONFIG_PM_DEVICE=y
CONFIG_DISPLAY=y
CONFIG_LVGL=y

// === FILE: src/main.c ===
/*
 * Product Firmware — {mcu_name} (Zephyr RTOS)
 * Generated by SpecForge AI Firmware Agent
 */

#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/spi.h>
#include <zephyr/drivers/adc.h>
#include <zephyr/pm/pm.h>
#include <zephyr/logging/log.h>

#include "display.h"
#include "audio.h"
#include "ble_svc.h"

LOG_MODULE_REGISTER(main, LOG_LEVEL_INF);

#define BTN_NODE DT_ALIAS(sw0)
static const struct gpio_dt_spec btn = GPIO_DT_SPEC_GET(BTN_NODE, gpios);
static struct gpio_callback btn_cb;

#define INACTIVITY_TIMEOUT_S 60
static int64_t last_input_ms;

static void btn_isr(const struct device *dev, struct gpio_callback *cb, uint32_t pins)
{{
    last_input_ms = k_uptime_get();
    LOG_DBG("Button pressed");
}}

static void sleep_watchdog_fn(struct k_work_delayable *work)
{{
    if ((k_uptime_get() - last_input_ms) > (INACTIVITY_TIMEOUT_S * 1000)) {{
        LOG_INF("Inactivity — requesting system off");
        display_backlight_set(false);
        pm_state_force(0u, &(struct pm_state_info){{PM_STATE_SUSPEND_TO_IDLE, 0, 0}});
    }}
    k_work_reschedule(work, K_SECONDS(5));
}}

K_WORK_DELAYABLE_DEFINE(sleep_wd, sleep_watchdog_fn);

int main(void)
{{
    LOG_INF("Product firmware booting ({mcu_name})");

    /* Button input */
    gpio_pin_configure_dt(&btn, GPIO_INPUT);
    gpio_pin_interrupt_configure_dt(&btn, GPIO_INT_EDGE_TO_ACTIVE);
    gpio_init_callback(&btn_cb, btn_isr, BIT(btn.pin));
    gpio_add_callback(btn.port, &btn_cb);

    display_init();
    audio_init();
    ble_svc_init();

    display_show_splash();
    k_sleep(K_MSEC(1500));

    last_input_ms = k_uptime_get();
    k_work_reschedule(&sleep_wd, K_SECONDS(5));

    /* Main application loop */
    while (1) {{
        k_sleep(K_MSEC(50));
        /* dispatch user input events, update UI */
    }}
    return 0;
}}

// === FILE: src/display.h ===
#pragma once
#include <stdbool.h>
void display_init(void);
void display_show_splash(void);
void display_backlight_set(bool on);
void display_draw_text(int x, int y, const char *text);
void display_clear(uint16_t colour);

// === FILE: src/display.c ===
#include "display.h"
#include <zephyr/drivers/spi.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/logging/log.h>
LOG_MODULE_REGISTER(display, LOG_LEVEL_INF);

#define DISPLAY_NODE DT_NODELABEL(ili9341)
static const struct device *spi_dev = DEVICE_DT_GET(DT_BUS(DISPLAY_NODE));

void display_init(void) {{
    if (!device_is_ready(spi_dev)) {{
        LOG_ERR("SPI device not ready"); return;
    }}
    /* Send init command sequence to ILI9341 */
    LOG_INF("Display initialised");
}}

void display_backlight_set(bool on) {{ /* PWM or GPIO backlight */ }}
void display_show_splash(void)       {{ display_clear(0x001F); }}
void display_clear(uint16_t colour)  {{ /* fill via SPI DMA */ }}
void display_draw_text(int x, int y, const char *text) {{ /* LVGL label */ }}

// === FILE: src/audio.h ===
#pragma once
void audio_init(void);
void audio_beep(uint32_t freq_hz, uint32_t ms);

// === FILE: src/audio.c ===
#include "audio.h"
#include <zephyr/drivers/i2s.h>
#include <zephyr/logging/log.h>
LOG_MODULE_REGISTER(audio, LOG_LEVEL_INF);
#define I2S_NODE DT_NODELABEL(i2s0)
static const struct device *i2s_dev = DEVICE_DT_GET(I2S_NODE);

void audio_init(void) {{
    struct i2s_config cfg = {{
        .word_size   = 16,
        .channels    = 1,
        .format      = I2S_FMT_DATA_FORMAT_I2S,
        .options     = I2S_OPT_BIT_CLK_MASTER | I2S_OPT_FRAME_CLK_MASTER,
        .frame_clk_freq = 22050,
        .mem_slab    = NULL,
        .block_size  = 512,
        .timeout     = K_MSEC(100),
    }};
    i2s_configure(i2s_dev, I2S_DIR_TX, &cfg);
    LOG_INF("Audio I2S ready");
}}

void audio_beep(uint32_t freq_hz, uint32_t ms) {{
    static int16_t buf[512];
    uint32_t period = 22050 / freq_hz;
    for (int i = 0; i < 512; i++)
        buf[i] = (i % period < period / 2) ? 8000 : -8000;
    i2s_write(i2s_dev, buf, sizeof(buf));
}}

// === FILE: src/ble_svc.h ===
#pragma once
void ble_svc_init(void);

// === FILE: src/ble_svc.c ===
#include "ble_svc.h"
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/gatt.h>
#include <zephyr/logging/log.h>
LOG_MODULE_REGISTER(ble_svc, LOG_LEVEL_INF);

static const struct bt_data ad[] = {{
    BT_DATA_BYTES(BT_DATA_FLAGS, (BT_LE_AD_GENERAL | BT_LE_AD_NO_BREDR)),
    BT_DATA(BT_DATA_NAME_COMPLETE, "ProductDevice", 13),
}};

void ble_svc_init(void) {{
    bt_enable(NULL);
    bt_le_adv_start(BT_LE_ADV_CONN, ad, ARRAY_SIZE(ad), NULL, 0);
    LOG_INF("BLE advertising started");
}}

// _(Mock firmware — set LLM_PROVIDER=anthropic for firmware generated from your exact BOM and spec.)_
"""


def _mock_rp2040_firmware(mcu_name: str) -> str:
    return f"""\
// === FILE: CMakeLists.txt ===
cmake_minimum_required(VERSION 3.13)
include($ENV{{PICO_SDK_PATH}}/external/pico_sdk_import.cmake)
project(product_firmware C CXX ASM)
pico_sdk_init()
add_executable(firmware src/main.c src/display.c src/audio.c)
target_link_libraries(firmware pico_stdlib hardware_spi hardware_pwm hardware_adc pico_multicore)
pico_add_extra_outputs(firmware)

// === FILE: src/main.c ===
/*
 * Product Firmware — {mcu_name} (Raspberry Pi Pico SDK)
 * Generated by SpecForge AI Firmware Agent
 */

#include "pico/stdlib.h"
#include "pico/multicore.h"
#include "hardware/gpio.h"
#include "hardware/adc.h"
#include "hardware/pwm.h"
#include <stdio.h>

#include "display.h"
#include "audio.h"

#define BTN_A_PIN   15
#define BTN_B_PIN   16
#define LED_PIN     25
#define BATT_ADC_PIN 26

static volatile uint64_t last_input_us;

void btn_isr(uint gpio, uint32_t events) {{
    last_input_us = time_us_64();
}}

void core1_entry(void) {{
    /* Core 1: audio processing */
    while (true) {{
        audio_process();
        sleep_ms(1);
    }}
}}

int main(void) {{
    stdio_init_all();
    printf("Product firmware booting ({mcu_name})\\n");

    gpio_init(BTN_A_PIN); gpio_set_dir(BTN_A_PIN, GPIO_IN); gpio_pull_up(BTN_A_PIN);
    gpio_init(BTN_B_PIN); gpio_set_dir(BTN_B_PIN, GPIO_IN); gpio_pull_up(BTN_B_PIN);
    gpio_set_irq_enabled_with_callback(BTN_A_PIN, GPIO_IRQ_EDGE_FALL, true, &btn_isr);
    gpio_set_irq_enabled_with_callback(BTN_B_PIN, GPIO_IRQ_EDGE_FALL, true, &btn_isr);

    adc_init();
    adc_gpio_init(BATT_ADC_PIN);

    display_init();
    audio_init();

    multicore_launch_core1(core1_entry);

    display_show_splash();
    sleep_ms(1500);

    last_input_us = time_us_64();
    while (true) {{
        if ((time_us_64() - last_input_us) > 60000000ULL) {{
            display_backlight(false);
            /* Enter dormant state — wake on button */
            gpio_set_dormant_irq_enabled(BTN_A_PIN, IO_IRQ_BANK0, true);
            pico_sleep();
            display_backlight(true);
            last_input_us = time_us_64();
        }}
        /* Main UI update */
        sleep_ms(50);
    }}
}}

// === FILE: src/display.h ===
#pragma once
#include <stdbool.h>
void display_init(void);
void display_show_splash(void);
void display_backlight(bool on);
void display_draw_text(int x, int y, const char *text);
void display_clear(uint16_t colour);

// === FILE: src/display.c ===
#include "display.h"
#include "hardware/spi.h"
#include "hardware/gpio.h"
#define PIN_MOSI 19
#define PIN_SCK  18
#define PIN_CS   17
#define PIN_DC   20
#define PIN_RST  21
#define PIN_BL   22

void display_init(void) {{
    spi_init(spi0, 40000000);
    gpio_set_function(PIN_MOSI, GPIO_FUNC_SPI);
    gpio_set_function(PIN_SCK,  GPIO_FUNC_SPI);
    gpio_init(PIN_CS);  gpio_set_dir(PIN_CS,  GPIO_OUT); gpio_put(PIN_CS,  1);
    gpio_init(PIN_DC);  gpio_set_dir(PIN_DC,  GPIO_OUT);
    gpio_init(PIN_RST); gpio_set_dir(PIN_RST, GPIO_OUT);
    gpio_init(PIN_BL);  gpio_set_dir(PIN_BL,  GPIO_OUT);
    gpio_put(PIN_RST, 0); sleep_ms(10);
    gpio_put(PIN_RST, 1); sleep_ms(120);
    display_backlight(true);
}}

void display_backlight(bool on) {{ gpio_put(PIN_BL, on); }}
void display_show_splash(void)   {{ display_clear(0x001F); }}
void display_clear(uint16_t c)   {{ /* SPI DMA fill */ }}
void display_draw_text(int x, int y, const char *text) {{ /* bitmap font */ }}

// === FILE: src/audio.h ===
#pragma once
void audio_init(void);
void audio_process(void);
void audio_play_tone(uint32_t freq_hz, uint32_t duration_ms);

// === FILE: src/audio.c ===
#include "audio.h"
#include "hardware/pwm.h"
#include "pico/stdlib.h"
#define AUDIO_PIN 28

void audio_init(void) {{
    gpio_set_function(AUDIO_PIN, GPIO_FUNC_PWM);
    uint slice = pwm_gpio_to_slice_num(AUDIO_PIN);
    pwm_set_enabled(slice, true);
}}
void audio_process(void) {{ /* dequeue pending audio and drive PWM */ }}
void audio_play_tone(uint32_t freq_hz, uint32_t duration_ms) {{
    uint slice = pwm_gpio_to_slice_num(AUDIO_PIN);
    uint32_t wrap = 125000000 / freq_hz;
    pwm_set_wrap(slice, wrap);
    pwm_set_gpio_level(AUDIO_PIN, wrap / 2);
    sleep_ms(duration_ms);
    pwm_set_gpio_level(AUDIO_PIN, 0);
}}

// _(Mock firmware — set LLM_PROVIDER=anthropic for firmware generated from your exact BOM and spec.)_
"""


def _mock_generic_firmware(mcu_name: str) -> str:
    return f"""\
// === FILE: Makefile ===
CC      = arm-none-eabi-gcc
CFLAGS  = -mcpu=cortex-m4 -mthumb -O2 -Wall -Iinc
LDFLAGS = -T linker.ld --specs=nosys.specs
SRCS    = src/main.c src/display.c src/audio.c src/power.c
TARGET  = firmware.elf
all: $(TARGET)
$(TARGET): $(SRCS)
\t$(CC) $(CFLAGS) $(LDFLAGS) -o $@ $^
clean:
\trm -f $(TARGET)

// === FILE: inc/board.h ===
#pragma once
/* {mcu_name} — update these to match your schematic */
#include <stdint.h>
#include <stdbool.h>

/* Peripheral register base addresses — replace with your MCU's CMSIS header */
#define SPI0_BASE    0x40003800UL
#define I2S0_BASE    0x40015800UL
#define ADC0_BASE    0x40012000UL
#define GPIOA_BASE   0x40010000UL

#define BTN_A_BIT   (1u << 0)
#define BACKLIGHT_BIT (1u << 7)

void delay_ms(uint32_t ms);

// === FILE: src/main.c ===
/*
 * Product Firmware — {mcu_name} (bare-metal CMSIS)
 * Generated by SpecForge AI Firmware Agent
 */

#include "board.h"
#include "display.h"
#include "audio.h"
#include "power.h"

static volatile uint32_t g_tick_ms = 0;
static volatile uint32_t g_last_input_ms = 0;

/* SysTick at 1 kHz */
void SysTick_Handler(void) {{ g_tick_ms++; }}

static void gpio_init_buttons(void) {{
    /* Configure BTN_A as input with pull-up — vendor-specific register writes */
    volatile uint32_t *moder = (volatile uint32_t *)(GPIOA_BASE + 0x00);
    *moder &= ~(0x3u << (0 * 2));  /* PA0 = input */
    volatile uint32_t *pupdr = (volatile uint32_t *)(GPIOA_BASE + 0x0C);
    *pupdr |=  (0x1u << (0 * 2));  /* pull-up */
}}

static bool button_a_pressed(void) {{
    volatile uint32_t *idr = (volatile uint32_t *)(GPIOA_BASE + 0x10);
    return !(*idr & BTN_A_BIT);
}}

int main(void) {{
    /* Enable SysTick at 1 ms (assumes 72 MHz HCLK) */
    *(volatile uint32_t *)0xE000E014 = 72000 - 1;
    *(volatile uint32_t *)0xE000E010 = 0x7;

    gpio_init_buttons();
    display_init();
    audio_init();
    power_init();

    display_show_splash();
    delay_ms(1500);

    g_last_input_ms = g_tick_ms;

    while (1) {{
        if (button_a_pressed()) {{
            g_last_input_ms = g_tick_ms;
            /* handle input */
        }}

        /* Auto-sleep after 60 s of inactivity */
        if ((g_tick_ms - g_last_input_ms) > 60000U) {{
            display_backlight_set(false);
            power_enter_sleep();
            display_backlight_set(true);
            g_last_input_ms = g_tick_ms;
        }}

        delay_ms(10);
    }}
}}

void delay_ms(uint32_t ms) {{
    uint32_t start = g_tick_ms;
    while ((g_tick_ms - start) < ms);
}}

// === FILE: inc/display.h ===
#pragma once
#include <stdint.h>
#include <stdbool.h>
void display_init(void);
void display_show_splash(void);
void display_backlight_set(bool on);
void display_clear(uint16_t colour);
void display_draw_text(uint16_t x, uint16_t y, const char *str);

// === FILE: src/display.c ===
#include "display.h"
#include "board.h"
/* ILI9341-compatible SPI display driver */
static void spi_write_byte(uint8_t b) {{ (void)b; /* write to SPI DR */ }}
static void cmd(uint8_t c)  {{ /* DC=0 */ spi_write_byte(c); }}
static void dat(uint8_t d)  {{ /* DC=1 */ spi_write_byte(d); }}

void display_init(void) {{
    /* Reset pulse */
    delay_ms(10); delay_ms(120);
    cmd(0x11); delay_ms(120);  /* sleep out */
    cmd(0x3A); dat(0x55);      /* RGB565 */
    cmd(0x29);                 /* display on */
    display_backlight_set(true);
}}
void display_backlight_set(bool on) {{
    volatile uint32_t *odr = (volatile uint32_t *)(GPIOA_BASE + 0x14);
    if (on) *odr |= BACKLIGHT_BIT; else *odr &= ~BACKLIGHT_BIT;
}}
void display_show_splash(void) {{ display_clear(0x001F); }}
void display_clear(uint16_t c) {{ (void)c; /* fill 320*240 via SPI */ }}
void display_draw_text(uint16_t x, uint16_t y, const char *str) {{ (void)x; (void)y; (void)str; }}

// === FILE: inc/audio.h ===
#pragma once
#include <stdint.h>
void audio_init(void);
void audio_play_tone(uint32_t freq_hz, uint32_t duration_ms);

// === FILE: src/audio.c ===
#include "audio.h"
#include "board.h"
void audio_init(void) {{ /* configure I2S peripheral registers */ }}
void audio_play_tone(uint32_t freq_hz, uint32_t duration_ms) {{
    /* Generate square wave via I2S DMA for duration_ms */
    (void)freq_hz; (void)duration_ms;
}}

// === FILE: inc/power.h ===
#pragma once
#include <stdint.h>
void power_init(void);
uint8_t power_battery_pct(void);
void power_enter_sleep(void);

// === FILE: src/power.c ===
#include "power.h"
#include "board.h"
void power_init(void) {{ /* configure ADC for battery sense */ }}
uint8_t power_battery_pct(void) {{
    volatile uint32_t *dr = (volatile uint32_t *)(ADC0_BASE + 0x4C);
    uint32_t raw = *dr & 0xFFF;
    uint32_t mv = raw * 6600 / 4095;
    if (mv >= 4200) return 100;
    if (mv <= 3000) return 0;
    return (uint8_t)((mv - 3000) * 100 / 1200);
}}
void power_enter_sleep(void) {{ /* set SLEEPDEEP + WFI */ __asm volatile("wfi"); }}

// _(Mock firmware — set LLM_PROVIDER=anthropic for firmware generated from your exact BOM and spec.)_
"""
