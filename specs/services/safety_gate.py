"""Universal Safety & Misuse-Prevention Gate for SpecForge.

Analyzes any product idea, Q&A answers, and generated specification across five
universal physical hazard classes, injects mandatory misuse-prevention design
constraints into LLM prompts (intake questions, spec generation, AI fix, and
prototype kit enhancement), evaluates whether generated specs actually engineer
those physical safeguards, and supplies hazard-specific prototype hardware and
misuse-prevention bench tests.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any


# ---------------------------------------------------------------------------
# Universal Physical Hazard Classes & Mandatory Safeguards
# ---------------------------------------------------------------------------
HAZARD_DEFINITIONS: list[dict[str, Any]] = [
    {
        "key": "mouth_fluid_aspiration",
        "name": "Mouth-Contact & Liquid Aspiration / Backflow",
        "icon": "🫧",
        "misuse": (
            "User instinctively inhales/sucks on a mouth-contact device "
            "(especially cigarette- or straw-shaped) instead of blowing, "
            "risking liquid aspiration or ingestion."
        ),
        "safeguards": [
            {
                "id": "anti_inhale_valve",
                "title": "One-Way Anti-Inhale Check Valve",
                "requirement": (
                    "Include a physical one-way anti-inhale check valve "
                    "(food-grade silicone duckbill or umbrella valve) that blocks "
                    "reverse suction and prevents liquid from reaching the mouth."
                ),
                "critical": True,
                "patterns": [
                    r"check[-\s]?valve",
                    r"duckbill",
                    r"umbrella\s+valve",
                    r"one[-\s]?way\s+(?:silicone\s+)?valve",
                    r"anti[-\s]?inhale\s+(?:check\s+)?valve",
                    r"anti[-\s]?backflow\s+valve",
                    r"non[-\s]?return\s+valve",
                ],
            },
            {
                "id": "isolated_airway",
                "title": "Physically Isolated Airway",
                "requirement": (
                    "Physically isolate the blow-through airway from the liquid "
                    "reservoir chamber (coaxial tube, sealed air channel, or "
                    "anti-siphon baffle) so liquid cannot enter the mouth path."
                ),
                "critical": True,
                "patterns": [
                    r"isolated\s+(?:internal\s+)?(?:coaxial\s+)?airway",
                    r"separate(?:d)?\s+(?:internal\s+)?air(?:way|\s+channel|\s+tube|\s+path)",
                    r"coaxial\s+air(?:way|\s+tube|\s+channel)",
                    r"sealed\s+air(?:way|\s+channel|\s+path)",
                    r"anti[-\s]?(?:siphon|backflow|ingestion)\s+(?:baffle|barrier|channel|chamber)",
                    r"airway\s+(?:physically\s+)?separated\s+from\s+(?:the\s+)?(?:liquid|reservoir|fluid)",
                ],
            },
            {
                "id": "food_safe_mouth_materials",
                "title": "Food-Contact / Oral-Safe Materials",
                "requirement": (
                    "Specify food-contact / oral-safe materials on all mouth-contact "
                    "and fluid-wetted surfaces (FDA 21 CFR / LFGB food-grade silicone, "
                    "Tritan, or PP — no toxic resins or coatings)."
                ),
                "critical": True,
                "patterns": [
                    r"fda\s*(?:21\s*cfr|food[-\s]?grade|approved|compliant)",
                    r"lfgb",
                    r"food[-\s]?(?:grade|contact|safe)",
                    r"oral[-\s]?safe",
                    r"medical[-\s]?grade\s+silicone",
                    r"bpa[-\s]?free\s+(?:tritan|pp|polypropylene|silicone)",
                ],
            },
            {
                "id": "leak_tight_seal",
                "title": "Leak-Tight Elastomer Seal",
                "requirement": (
                    "Use a leak-tight elastomer seal (e.g., AS568 food-grade silicone "
                    "O-ring or compression gasket) preventing liquid seepage to mouth or hands."
                ),
                "critical": False,
                "patterns": [
                    r"o[-\s]?ring",
                    r"as568",
                    r"silicone\s+(?:gasket|seal)",
                    r"elastomer\s+seal",
                    r"compression\s+(?:seal|gasket)",
                    r"leak[-\s]?(?:tight|proof)\s+(?:seal|gasket|o[-\s]?ring)",
                ],
            },
            {
                "id": "blow_only_labeling",
                "title": "Blow-Only Ergonomics & Labeling",
                "requirement": (
                    "Design operating instructions and body markings for blow-only use "
                    "and explicitly forbid 'inhale' / suction in user instructions."
                ),
                "critical": False,
                "patterns": [
                    r"blow[-\s]?only",
                    r"do\s+not\s+inhale",
                    r"never\s+inhale",
                    r"anti[-\s]?inhale",
                    r"not\s+for\s+inhalation",
                    r"exhale\s+only",
                    r"forbid(?:s|ding)?\s+(?:inhaling|inhalation)",
                ],
            },
        ],
    },
    {
        "key": "child_choking_ingestion",
        "name": "Children's / Small Parts / Choking / Button Battery",
        "icon": "🧸",
        "misuse": (
            "Young children mouth, drop, or pry apart small components, "
            "magnets, or battery doors."
        ),
        "safeguards": [
            {
                "id": "choke_tube_retention",
                "title": "Small-Parts Choke-Tube Compliance & Retention",
                "requirement": (
                    "Ensure all accessible/detachable parts pass the small-parts "
                    "choke-tube cylinder (>31.7 mm per ASTM F963 / 16 CFR 1501) or "
                    "are permanently retained (ultrasonic weld / captive fasteners)."
                ),
                "critical": True,
                "patterns": [
                    r"choke[-\s]?tube",
                    r"31\.7\s*mm",
                    r"16\s*cfr\s*1501",
                    r"small[-\s]?parts?\s+(?:test|cylinder|compliance|standard|hazard|retention)",
                    r"astm\s*f963",
                    r"ultrasonic\s+weld",
                    r"captive\s+(?:fastener|screw|part)",
                ],
            },
            {
                "id": "screw_battery_door",
                "title": "Screw-Secured Battery Compartment",
                "requirement": (
                    "Secure any battery compartment with a captive screw / tool-required "
                    "cover compliant with Reese's Law / UL 4200A / ASTM F963."
                ),
                "critical": True,
                "applies_if_battery": True,
                "patterns": [
                    r"reese'?s\s+law",
                    r"ul\s*4200a",
                    r"screw[-\s]?(?:secured|locked|fastened)\s+battery",
                    r"captive\s+screw[^.\n]{0,40}battery",
                    r"tool[-\s]?required\s+battery",
                    r"battery\s+(?:door|compartment|cover)[^.\n]{0,50}(?:screw|captive|sealed|non[-\s]?removable)",
                    r"sealed\s+(?:rechargeable|internal)\s+battery",
                ],
            },
            {
                "id": "cpsia_non_toxic_edges",
                "title": "CPSIA Non-Toxic Materials & Rounded Edges",
                "requirement": (
                    "Use non-toxic, lead- & phthalate-free materials (CPSIA / EN 71) "
                    "and rounded accessible edges (R >= 0.5 mm)."
                ),
                "critical": False,
                "patterns": [
                    r"cpsia",
                    r"en\s*71",
                    r"phthalate[-\s]?free",
                    r"lead[-\s]?free",
                    r"non[-\s]?toxic",
                    r"rounded\s+edge",
                    r"fillet(?:ed)?\s+edge",
                ],
            },
        ],
    },
    {
        "key": "battery_thermal_electrical",
        "name": "Battery / Electrical / Thermal / Charging",
        "icon": "🔋",
        "misuse": (
            "Overcharging, short-circuiting, overheating, or crushing a lithium "
            "cell or charging while unattended."
        ),
        "safeguards": [
            {
                "id": "bms_pcm_protection",
                "title": "BMS / PCM & Thermal Cutoff Protection",
                "requirement": (
                    "Include dedicated BMS / PCM protection covering overcharge, "
                    "over-discharge, overcurrent, short-circuit, and NTC thermal cutoff."
                ),
                "critical": True,
                "patterns": [
                    r"\bbms\b",
                    r"\bpcm\b",
                    r"protection\s+(?:circuit|ic|module|board)",
                    r"over[-\s]?charge",
                    r"over[-\s]?current",
                    r"short[-\s]?circuit\s+protection",
                    r"ntc\s+(?:thermistor|thermal|cutoff|sensor)",
                    r"thermal\s+(?:cutoff|cut[-\s]?off|protection|fuse|shutdown)",
                ],
            },
            {
                "id": "certified_cell_pocket",
                "title": "Certified Cell & Isolated Mechanical Pocket",
                "requirement": (
                    "Use a certified battery cell (UL 2054 / IEC 62133 / UN38.3) "
                    "housed in an isolated mechanical retention pocket with no sharp "
                    "edges or PCB pins against the cell."
                ),
                "critical": True,
                "patterns": [
                    r"ul\s*2054",
                    r"iec\s*62133",
                    r"un\s*38\.3",
                    r"ul\s*1642",
                    r"battery\s+(?:pocket|bay|cradle|compartment|retention)",
                    r"isolated\s+(?:battery|cell)\s+(?:pocket|compartment|bay)",
                ],
            },
            {
                "id": "insulation_flame_retardant",
                "title": "Electrical Insulation, Strain Relief & UL 94 V-0 Housing",
                "requirement": (
                    "Provide proper electrical insulation, cable/port strain relief, "
                    "and flame-retardant enclosure material (UL 94 V-0 where applicable)."
                ),
                "critical": False,
                "patterns": [
                    r"ul\s*94\s*v[-\s]?0",
                    r"flame[-\s]?retardant",
                    r"strain\s+relief",
                    r"electrical\s+insulation",
                    r"creepage|clearance",
                    r"esd\s+protection",
                ],
            },
        ],
    },
    {
        "key": "mechanical_pinch_pressure",
        "name": "Mechanical Pinch / Spring / Sharp Edge / Pressure",
        "icon": "⚙️",
        "misuse": (
            "Fingers pinched in moving linkages, sudden spring release, "
            "or pressure vessel rupture."
        ),
        "safeguards": [
            {
                "id": "pinch_guard_captive",
                "title": "Pinch-Point Guards & Captive Springs/Retainers",
                "requirement": (
                    "Design pinch-point guards (<5 mm or >12 mm safe finger clearance) "
                    "and captive springs/retainers so stored energy cannot eject parts."
                ),
                "critical": True,
                "patterns": [
                    r"pinch[-\s]?point",
                    r"finger\s+(?:clearance|guard|safe)",
                    r"captive\s+(?:spring|retainer|pin|linkage)",
                    r"spring\s+(?:guard|retainer|housing|shroud)",
                    r"safety\s+(?:latch|guard|lock|interlock)",
                ],
            },
            {
                "id": "rounded_edges_safety_factor",
                "title": "Filleted Edges (R >= 0.8 mm) & Burst Safety Factor (>=3x)",
                "requirement": (
                    "Specify chamfered/filleted accessible edges (R >= 0.8 mm) and "
                    "pressure-relief / burst safety factor (>=3x) for pressurized chambers."
                ),
                "critical": False,
                "patterns": [
                    r"chamfer|fillet",
                    r"rounded\s+edge",
                    r"deburr",
                    r"pressure[-\s]?relief",
                    r"burst\s+(?:safety\s+factor|pressure|rating)",
                    r"safety\s+factor",
                ],
            },
        ],
    },
    {
        "key": "chemical_skin_leak",
        "name": "Liquid / Soap / Chemical / Skin & Eye Contact",
        "icon": "💧",
        "misuse": (
            "Solution leaks in a pocket/bag or contacts eyes/skin during "
            "refill or breakage."
        ),
        "safeguards": [
            {
                "id": "non_toxic_sds",
                "title": "Non-Toxic Skin/Eye-Safe Formulation & SDS",
                "requirement": (
                    "Specify a non-toxic, skin- & eye-safe formulation backed by "
                    "Safety Data Sheet (SDS) documentation."
                ),
                "critical": True,
                "patterns": [
                    r"\bsds\b",
                    r"safety\s+data\s+sheet",
                    r"msds",
                    r"non[-\s]?toxic",
                    r"skin[-\s]?(?:and|&)?\s*eye[-\s]?safe",
                    r"hypoallergenic",
                    r"tear[-\s]?free",
                    r"cosmetic[-\s]?grade|usp\s+(?:food[-\s]?grade\s+)?glycerin",
                ],
            },
            {
                "id": "double_barrier_leak",
                "title": "Double-Barrier Leak Containment",
                "requirement": (
                    "Engineer double-barrier leak containment: elastomer O-ring/gasket "
                    "plus positive-stop threaded or snap closure."
                ),
                "critical": True,
                "patterns": [
                    r"double[-\s]?barrier",
                    r"o[-\s]?ring",
                    r"silicone\s+(?:gasket|seal)",
                    r"leak[-\s]?(?:proof|tight|resistant)",
                    r"positive[-\s]?stop\s+(?:thread|cap|closure)",
                    r"threaded\s+(?:cap|seal|closure)",
                ],
            },
            {
                "id": "spill_resistant_refill",
                "title": "Spill-Resistant Refill / Child-Resistant Cap",
                "requirement": (
                    "Provide a spill-resistant refill opening and child-resistant "
                    "closure if concentrated solution is supplied."
                ),
                "critical": False,
                "patterns": [
                    r"spill[-\s]?resistant",
                    r"anti[-\s]?spill",
                    r"child[-\s]?resistant\s+(?:cap|closure)",
                    r"tamper[-\s]?evident",
                    r"refill\s+(?:port|cap|opening|bottle|nozzle)",
                    r"drip[-\s]?free",
                ],
            },
        ],
    },
]

_HAZARD_BY_KEY = {h["key"]: h for h in HAZARD_DEFINITIONS}


# ---------------------------------------------------------------------------
# Trigger Cue Vocabularies
# ---------------------------------------------------------------------------
_MOUTH_CUES = (
    "mouth", "mouthpiece", "oral", "lip", "lips", "blow", "blowing", "puff",
    "cigarette", "cigar", "straw", "whistle", "drink", "sip", "inhaler",
    "vape", "mist", "vapor", "pacifier", "teether", "exhale",
)

_LIQUID_CUES = (
    "liquid", "solution", "fluid", "soap", "water", "glycerin", "surfactant",
    "bubble", "bubbles", "oil", "juice", "beverage", "mist", "vapor",
    "reservoir", "refill", "pod", "tank",
)

_CHILD_CUES = (
    "toy", "kid", "kids", "child", "children", "toddler", "baby", "infant",
    "educational", "preschool", "plush", "magnet", "magnetic",
    "button cell", "button-cell", "coin cell", "coin-cell", "cr2032",
    "choking", "rattle", "teether", "playset", "yesterplay", "game cube",
)

_BATTERY_ELEC_CUES = (
    "lithium", "li-po", "lipo", "li-ion", "battery", "rechargeable",
    "usb-c", "usb c", "charger", "charging", "heater", "heated", "heating",
    "motor", "pcb", "pcba", "microcontroller", "mcu", "esp32", "stm32",
    "nrf52", "rp2040", "bluetooth", "wi-fi", "wifi", "led ", "leds", "oled",
    "lcd", "speaker", "firmware", "circuit board", "electronic",
)

_PASSIVE_OVERRIDE_CUES = (
    "no electronics", "non-electronic", "passive mechanical", "purely mechanical",
    "mechanical only", "no battery", "no pcb", "zero electronics",
)

_PINCH_PRESSURE_CUES = (
    "spring", "spring-loaded", "hinge", "latch", "pressurized", "aerosol",
    "gear", "gears", "blade", "trigger", "clamp", "piston", "recoil",
    "catapult", "launcher", "scissor", "folding", "lever", "snap-action",
)

_CHEMICAL_LIQUID_CUES = (
    "bubble solution", "bubble", "soap", "glycerin", "surfactant", "lotion",
    "cleaner", "cleaning", "oil", "gel", "liquid", "refill", "serum",
    "spray", "detergent", "sanitizer", "ink", "solution", "fluid",
)


# Negated battery / electronics phrases must never count as a positive battery mention.
_NEGATED_POWER_RE = re.compile(
    r"\b(?:no|without|zero|not|non)[\s\-]+(?:batter(?:y|ies)|electronics?|electrical|power|pcb|pcba|cells?|firmware|software|microcontroller|mcu|charging)\b"
    r"|\bbatter(?:y|ies)[\s\-]?(?:free|less)\b"
    r"|\bno\s+(?:need\s+for\s+)?(?:lithium|li[\s\-]?po|lipo|li[\s\-]?ion|coin\s+cells?|button\s+cells?)\b"
    r"|\b(?:does\s+not|doesn't|do\s+not|don't)\s+(?:use|require|contain|include|have)\s+(?:any\s+)?(?:batter(?:y|ies)|electronics?)\b"
    r"|\bnon[\s\-]?electronic\b|\belectronics?[\s\-]?free\b|\bpassive(?:ly)?\s+(?:mechanical|design|device)\b"
    r"|\bwithout\s+(?:any\s+)?(?:batter(?:y|ies)|electronics?)\b"
    r"|\b(?:firmware|software)[\s\-]?free\b",
    re.IGNORECASE,
)

# Positive, explicit battery / cell mentions (checked after negations are removed).
_POSITIVE_BATTERY_RE = re.compile(
    r"\bbatter(?:y|ies)\b|\bcoin[\s\-]?cells?\b|\bbutton[\s\-]?cells?\b|\bcr20\d\d\b|\bcr16\d\d\b|"
    r"\bli[\s\-]?po\b|\blipo\b|\bli[\s\-]?ion\b|\blithium\b|\brechargeable\b|"
    r"\b(?:aa|aaa)\s+(?:batter|cell)|\b(?:1|2|3|4)x\s*(?:aa|aaa)\b",
    re.IGNORECASE,
)


def _strip_power_negations(text_low: str) -> str:
    return _NEGATED_POWER_RE.sub(" ", text_low)


def product_has_battery_or_electronics(
    product: Any,
    text_low: str,
    elec_hits: list[str] | None = None,
) -> bool:
    """True only when the product really has batteries / electronics.

    * Explicit positive mention of a battery / coin / button / AA / AAA / Li-Po cell,
      or another electronics cue, AFTER removing negations such as "no batteries",
      "battery-free", "non-electronic".
    * OR the product is classified electronic/hybrid (unless the text explicitly
      says it is passive / battery-free AND there is no positive battery mention).
    A Mechanical / Passive product that merely mentions a "child-resistant cap"
    therefore never requires a battery-compartment safeguard.
    """
    cleaned = _strip_power_negations(text_low or "")
    positive_battery = bool(_POSITIVE_BATTERY_RE.search(cleaned))
    if elec_hits is None:
        elec_hits = _match_cues(cleaned, _BATTERY_ELEC_CUES)
    else:
        elec_hits = _match_cues(cleaned, _BATTERY_ELEC_CUES)
    explicitly_passive = any(p in (text_low or "") for p in _PASSIVE_OVERRIDE_CUES) or bool(
        _NEGATED_POWER_RE.search(text_low or "")
    )
    if positive_battery or elec_hits:
        return True
    ptype = (getattr(product, "product_type", "") or "") if product is not None else ""
    if ptype in ("electronic", "hybrid") and not explicitly_passive:
        return True
    return False


def _match_cues(text_low: str, cues: tuple[str, ...]) -> list[str]:
    matched = []
    for cue in cues:
        if " " in cue or "-" in cue:
            if cue in text_low:
                matched.append(cue.strip())
        else:
            if re.search(rf"\b{re.escape(cue)}\b", text_low):
                matched.append(cue)
    return matched


def _gather_product_text(product: Any, spec_text: str = "", extra_text: str = "") -> str:
    parts: list[str] = []
    if product is not None:
        title = getattr(product, "title", "") or ""
        idea = getattr(product, "idea", "") or ""
        if title:
            parts.append(title)
        if idea:
            parts.append(idea)
        # Include answered clarifying questions when product is saved in DB
        if getattr(product, "pk", None) is not None and hasattr(product, "questions"):
            try:
                for q in product.questions.all():
                    if q.question:
                        parts.append(q.question)
                    if q.answer:
                        parts.append(q.answer)
            except Exception:
                pass
        # If spec_text not explicitly supplied, pull from specification if it exists
        if not spec_text and getattr(product, "pk", None) is not None:
            try:
                if getattr(product, "has_specification", False):
                    spec = product.specification
                    for s in spec.sections.all():
                        if s.body:
                            parts.append(s.body)
                    for b in spec.bom_items.all():
                        parts.append(f"{b.component} {b.category} {b.description}")
            except Exception:
                pass
    if spec_text:
        parts.append(spec_text)
    if extra_text:
        parts.append(extra_text)
    return "\n".join(parts)


def analyze_product_safety(
    product: Any,
    spec_text: str = "",
    extra_text: str = "",
) -> dict[str, Any]:
    """Analyze a product across the 5 universal physical hazard classes."""
    combined = _gather_product_text(product, spec_text=spec_text, extra_text=extra_text)
    low = combined.lower()

    ptype = getattr(product, "product_type", "") if product is not None else ""
    ptype_override = bool(getattr(product, "product_type_override", False)) if product is not None else False
    has_spec = bool(spec_text) or (
        product is not None
        and getattr(product, "pk", None) is not None
        and getattr(product, "has_specification", False)
    )
    is_explicitly_passive = any(p in low for p in _PASSIVE_OVERRIDE_CUES)

    triggered: list[dict[str, Any]] = []

    # 1. Mouth-Contact & Liquid Aspiration / Backflow
    mouth_hits = _match_cues(low, _MOUTH_CUES)
    liquid_hits = _match_cues(low, _LIQUID_CUES)
    if mouth_hits and liquid_hits:
        h = _HAZARD_BY_KEY["mouth_fluid_aspiration"]
        triggered.append({
            "key": h["key"],
            "name": h["name"],
            "icon": h["icon"],
            "misuse": h["misuse"],
            "matched_cues": sorted(set(mouth_hits + liquid_hits))[:8],
            "safeguards": [
                {
                    "id": s["id"],
                    "title": s["title"],
                    "requirement": s["requirement"],
                    "critical": s["critical"],
                }
                for s in h["safeguards"]
            ],
        })

    # 2. Children's / Small Parts / Choking / Button Battery
    child_hits = _match_cues(low, _CHILD_CUES)
    elec_hits = _match_cues(_strip_power_negations(low), _BATTERY_ELEC_CUES)
    has_battery_context = product_has_battery_or_electronics(product, low, elec_hits)
    if child_hits:
        h = _HAZARD_BY_KEY["child_choking_ingestion"]
        safeguards = []
        for s in h["safeguards"]:
            if s.get("applies_if_battery") and not has_battery_context:
                continue
            safeguards.append({
                "id": s["id"],
                "title": s["title"],
                "requirement": s["requirement"],
                "critical": s["critical"],
            })
        triggered.append({
            "key": h["key"],
            "name": h["name"],
            "icon": h["icon"],
            "misuse": h["misuse"],
            "matched_cues": sorted(set(child_hits))[:8],
            "safeguards": safeguards,
        })

    # 3. Battery / Electrical / Thermal / Charging
    if has_battery_context:
        h = _HAZARD_BY_KEY["battery_thermal_electrical"]
        cues = sorted(set(elec_hits))[:8] or [f"product_type:{ptype}"]
        triggered.append({
            "key": h["key"],
            "name": h["name"],
            "icon": h["icon"],
            "misuse": h["misuse"],
            "matched_cues": cues,
            "safeguards": [
                {
                    "id": s["id"],
                    "title": s["title"],
                    "requirement": s["requirement"],
                    "critical": s["critical"],
                }
                for s in h["safeguards"]
            ],
        })

    # 4. Mechanical Pinch / Spring / Sharp Edge / Pressure
    pinch_hits = _match_cues(low, _PINCH_PRESSURE_CUES)
    if pinch_hits:
        h = _HAZARD_BY_KEY["mechanical_pinch_pressure"]
        triggered.append({
            "key": h["key"],
            "name": h["name"],
            "icon": h["icon"],
            "misuse": h["misuse"],
            "matched_cues": sorted(set(pinch_hits))[:8],
            "safeguards": [
                {
                    "id": s["id"],
                    "title": s["title"],
                    "requirement": s["requirement"],
                    "critical": s["critical"],
                }
                for s in h["safeguards"]
            ],
        })

    # 5. Liquid / Soap / Chemical / Skin & Eye Contact
    chem_hits = _match_cues(low, _CHEMICAL_LIQUID_CUES)
    if chem_hits:
        h = _HAZARD_BY_KEY["chemical_skin_leak"]
        triggered.append({
            "key": h["key"],
            "name": h["name"],
            "icon": h["icon"],
            "misuse": h["misuse"],
            "matched_cues": sorted(set(chem_hits))[:8],
            "safeguards": [
                {
                    "id": s["id"],
                    "title": s["title"],
                    "requirement": s["requirement"],
                    "critical": s["critical"],
                }
                for s in h["safeguards"]
            ],
        })

    return {
        "triggered": triggered,
        "hazard_keys": [h["key"] for h in triggered],
        "has_hazards": bool(triggered),
        "has_battery_or_electronics": has_battery_context,
    }


def build_safety_prompt_block(
    product: Any,
    extra_text: str = "",
    mode: str = "spec",
    missing_safeguards: list[str] | None = None,
) -> str:
    """Format an imperative MANDATORY SAFETY & MISUSE-PREVENTION DESIGN BRIEF."""
    analysis = analyze_product_safety(product, extra_text=extra_text)
    triggered = analysis["triggered"]

    lines: list[str] = [
        "=== MANDATORY SAFETY & MISUSE-PREVENTION DESIGN BRIEF ===",
    ]

    if not triggered:
        lines.append(
            "Engineer for foreseeable real-world misuse: use non-toxic materials, "
            "rounded accessible edges (R >= 0.5 mm), and fail-safe mechanical/electrical "
            "protections appropriate to the product's target user."
        )
        if mode == "intake":
            lines.append(
                "Include at least 1 clarifying question about target user age/safety "
                "or foreseeable misuse constraints if not already stated."
            )
        return "\n".join(lines)

    if mode == "intake":
        lines.append(
            "Real-world physical safety hazards were detected in this product idea. "
            "In your clarifying questions (still <= 6 total), proactively include "
            "1-2 plain-English questions about preventing foreseeable misuse "
            "(for example: preventing accidental liquid inhalation, target age group / "
            "child-safety, food-contact/skin-safe materials, or battery/thermal safety) "
            "before the specification is written:"
        )
    elif mode == "fix":
        lines.append(
            "You are repairing an existing specification. You MUST engineer EVERY "
            "mandatory physical safeguard below directly into hardware_requirements, "
            "user_flow, compliance, prototype_requirements, and BOM:"
        )
    else:
        lines.append(
            "Real-world physical safety & foreseeable-misuse hazards were detected. "
            "You MUST engineer EVERY mandatory physical safeguard below into the "
            "mechanism, materials, dimensions, user_flow, compliance, and BOM — do NOT "
            "rely on warnings alone when a physical mechanism can prevent the hazard:"
        )

    for idx, haz in enumerate(triggered, 1):
        lines.append(f"\n{idx}. HAZARD: {haz['name']}")
        lines.append(f"   Foreseeable Misuse: {haz['misuse']}")
        lines.append("   Mandatory Physical Safeguards:")
        for sg in haz["safeguards"]:
            tag = "[CRITICAL]" if sg["critical"] else "[REQUIRED]"
            lines.append(f"   - {tag} {sg['title']}: {sg['requirement']}")

    if missing_safeguards:
        lines.append("\nCURRENTLY MISSING SAFEGUARDS THAT MUST BE ADDED IN THIS REVISION:")
        for item in missing_safeguards:
            lines.append(f"- {item}")

    lines.append("=== END SAFETY & MISUSE-PREVENTION BRIEF ===")
    return "\n".join(lines)


def evaluate_spec_safety(product: Any, spec_text: str) -> dict[str, Any]:
    """Evaluate which triggered mandatory safeguards are present vs. missing in spec_text."""
    analysis = analyze_product_safety(product, spec_text=spec_text)
    low = (spec_text or "").lower()

    # Detect contradictory inhalation instructions on a blow-through liquid product
    has_contradictory_inhale = bool(
        re.search(r"\binhal(?:e|ation)\s+(?:end|port|mouthpiece|tip|the\s+(?:solution|liquid|bubble))", low)
    )

    evaluated_hazards: list[dict[str, Any]] = []
    all_missing: list[str] = []
    total_safeguards = 0
    passed_count = 0
    critical_missing = 0

    for haz in analysis["triggered"]:
        defn = _HAZARD_BY_KEY[haz["key"]]
        pattern_lookup = {s["id"]: s["patterns"] for s in defn["safeguards"]}
        sg_results: list[dict[str, Any]] = []
        haz_missing: list[str] = []
        haz_crit_missing = 0

        for sg in haz["safeguards"]:
            total_safeguards += 1
            patterns = pattern_lookup.get(sg["id"], [])
            matched = any(re.search(pat, low, re.IGNORECASE) for pat in patterns)

            if sg["id"] == "blow_only_labeling" and has_contradictory_inhale:
                matched = False

            if matched:
                passed_count += 1
            else:
                haz_missing.append(f"{sg['title']}: {sg['requirement']}")
                all_missing.append(f"[{haz['name']}] {sg['title']}: {sg['requirement']}")
                if sg["critical"]:
                    critical_missing += 1
                    haz_crit_missing += 1

            sg_results.append({
                "id": sg["id"],
                "title": sg["title"],
                "requirement": sg["requirement"],
                "critical": sg["critical"],
                "passed": matched,
            })

        if haz_crit_missing > 0 or (sg_results and len(haz_missing) > len(sg_results) / 2):
            haz_status = "fail"
        elif haz_missing:
            haz_status = "warn"
        else:
            haz_status = "pass"

        evaluated_hazards.append({
            "key": haz["key"],
            "name": haz["name"],
            "icon": haz["icon"],
            "misuse": haz["misuse"],
            "status": haz_status,
            "safeguards": sg_results,
            "missing_items": haz_missing,
        })

    missing_count = total_safeguards - passed_count
    if not evaluated_hazards:
        overall = "pass"
    elif critical_missing > 0 or (total_safeguards > 0 and missing_count > total_safeguards / 2):
        overall = "fail"
    elif missing_count > 0:
        overall = "warn"
    else:
        overall = "pass"

    return {
        "status": overall,
        "total_hazards": len(evaluated_hazards),
        "total_safeguards": total_safeguards,
        "passed_count": passed_count,
        "missing_count": missing_count,
        "critical_missing_count": critical_missing,
        "hazards": evaluated_hazards,
        "missing_items": all_missing,
    }


# ---------------------------------------------------------------------------
# Prototype Kit Integration Helpers (Hardware + Misuse Bench Tests)
# ---------------------------------------------------------------------------
def get_safety_bench_tests(
    safety_analysis: dict[str, Any],
    mating: dict[str, Any] | None = None,
) -> list[tuple[str, str, str]]:
    """Return misuse-prevention bench tests for every triggered hazard class."""
    keys = set(safety_analysis.get("hazard_keys") or [])
    m = mating or {}
    usable_ml = m.get("usable_ml", "5")
    dash = m.get("as568_dash", "AS568")

    tests: list[tuple[str, str, str]] = []

    if "mouth_fluid_aspiration" in keys:
        tests.append((
            "Anti-Inhale Suction Block Test (Misuse Safety)",
            "Fill reservoir with plain dyed water and apply deliberate suction at the mouthpiece (simulating an accidental smoker/straw inhale reflex) for 5 seconds.",
            "One-way check valve seals immediately; zero liquid or mist reaches the mouthpiece tip.",
        ))

    if "child_choking_ingestion" in keys:
        if safety_analysis.get("has_battery_or_electronics"):
            tests.append((
                "Choke-Tube & Drop Retention Test (Child Safety)",
                "Drop the assembled prototype 4 times from 1.0 m onto a hard floor, attempt to pry detachable parts and battery door by hand, and check any loose part against a 31.7 mm small-parts choke cylinder.",
                "Zero small parts detach (<31.7 mm); battery door stays screw-locked and intact.",
            ))
        else:
            tests.append((
                "Choke-Tube & Drop Retention Test (Child Safety)",
                "Drop the assembled prototype 4 times from 1.0 m onto a hard floor, attempt to pry detachable parts (cap, mouthpiece, nozzle) off by hand, and check any loose part against a 31.7 mm small-parts choke cylinder.",
                "Zero small parts detach (<31.7 mm); cap and mouthpiece stay retained.",
            ))

    if "battery_thermal_electrical" in keys:
        tests.append((
            "Battery Thermal & Short-Circuit Protection Test (Safety)",
            "Run a full charge cycle while monitoring cell surface temperature with an IR thermometer/thermocouple, and verify BMS/PCM overcurrent cutoff on a bench load.",
            "Cell surface stays <= 45 °C during charge/load; BMS trips cleanly on overcurrent/short with zero swelling or smoke.",
        ))

    if "mechanical_pinch_pressure" in keys:
        tests.append((
            "Pinch-Point & Spring/Pressure Retention Test (Safety)",
            "Cycle moving hinges, latches, or springs 25 times while probing gaps with a 5 mm / 12 mm finger-clearance gauge; inspect retainers and sharp edges.",
            "Zero hazardous finger-pinch zones, captive springs remain seated, and all accessible edges are smooth (R >= 0.8 mm).",
        ))

    if "chemical_skin_leak" in keys:
        tests.append((
            "Pocket Leak & Invert Containment Test (Safety)",
            f"Fill with {usable_ml} mL dyed test fluid, tighten closure against {dash} elastomer seal, invert and agitate over a white paper towel for 15 minutes.",
            "Zero drips, weeping, or solution transfer onto hands/towel; refill cap closes cleanly without spilling.",
        ))

    return tests


def get_safety_hardware_items(
    safety_analysis: dict[str, Any],
    mating: dict[str, Any] | None = None,
    existing_keys: set[str] | None = None,
    link_builder=None,
) -> list[dict[str, Any]]:
    """Return off-the-shelf safety hardware items for triggered hazards not yet in kit."""
    keys = set(safety_analysis.get("hazard_keys") or [])
    present = set(existing_keys or set())
    m = mating or {}
    items: list[dict[str, Any]] = []

    def _links(query: str, **kwargs):
        if link_builder:
            return link_builder(query, **kwargs)
        return []

    if "mouth_fluid_aspiration" in keys and "valve" not in present:
        vod = m.get("valve_od_mm", 6.0)
        vseat = m.get("valve_seat_id_mm", 6.2)
        items.append({
            "key": "valve",
            "name": f"Food-Grade Silicone One-Way Anti-Inhale Check Valve (Ø{vod} mm)",
            "category": "Safety & Misuse Prevention",
            "standard_spec": f"FDA food-grade silicone duckbill/umbrella check valve, Ø{vod} mm OD",
            "qty_for_one": "1 (buy 5-pack)",
            "est_proto_cost": Decimal("8.99"),
            "mating_note": f"Press-fits into mouthpiece anti-inhale valve seat (Ø{vseat} mm pocket) to block reverse suction",
            "local_hint": "Aquarium air-line check valve locally, or exact food-grade silicone duckbill on Amazon / McMaster",
            "buy_links": _links(f"food grade silicone duckbill check valve {vod}mm", include_homedepot=False),
        })

    if "chemical_skin_leak" in keys and "oring" not in present:
        dash = m.get("as568_dash", "AS568-012")
        items.append({
            "key": "oring",
            "name": f"Food-Grade Silicone O-Ring Seal ({dash})",
            "category": "Safety & Leak Containment",
            "standard_spec": f"{dash} FDA silicone O-ring, 70A durometer",
            "qty_for_one": "1–2 (buy 10-pack)",
            "est_proto_cost": Decimal("4.99"),
            "mating_note": "Double-barrier leak seal at cap/reservoir joint",
            "local_hint": "Home Depot / Ace Hardware plumbing O-ring aisle",
            "buy_links": _links(f"{dash} food grade silicone o-ring"),
        })

    # Battery-door safety screws only apply when the product actually has batteries/electronics.
    if (
        "child_choking_ingestion" in keys
        and "child_screws" not in present
        and safety_analysis.get("has_battery_or_electronics")
    ):
        items.append({
            "key": "child_screws",
            "name": "Captive M2.5/M3 Stainless Safety Screws (Child-Safe Enclosure / Battery Door)",
            "category": "Safety & Misuse Prevention",
            "standard_spec": "M2.5×8 mm 304 stainless pan-head screws + captive washers (ASTM F963 / Reese's Law)",
            "qty_for_one": "2–4 screws",
            "est_proto_cost": Decimal("5.49"),
            "mating_note": "Locks battery door and enclosure halves so children cannot pry open small parts",
            "local_hint": "Home Depot / Lowe's / Ace Hardware metric machine screw drawer",
            "buy_links": _links("M2.5 stainless pan head machine screws"),
        })

    if "battery_thermal_electrical" in keys and "bms" not in present:
        items.append({
            "key": "bms",
            "name": "1S Li-Po BMS / PCM Protection Board with NTC Thermistor",
            "category": "Safety & Misuse Prevention",
            "standard_spec": "1S 3.7V 3A PCM/BMS protection board (overcharge, overcurrent, short-circuit) + 10kΩ NTC thermistor",
            "qty_for_one": "1 board + 1 NTC",
            "est_proto_cost": Decimal("4.50"),
            "mating_note": "Wired directly in series with battery cell leads inside isolated battery pocket",
            "local_hint": "Online electronics supplier (Digi-Key / Amazon / Micro Center)",
            "buy_links": _links("1S LiPo BMS protection board 10k NTC thermistor", include_homedepot=False, include_electronics=True),
        })

    return items
