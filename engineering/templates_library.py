"""Architecture Template Library — hardcoded structural templates.

Each template defines the *product silhouette* and *named regions* BEFORE any
component is placed. Components are then fitted INTO those regions.

Template SVGs are generated here as recognisable product diagrams (not abstract
geometry). A user should recognise the product category from the SVG alone,
without reading the title.

Flow:
  1. User browses templates matching their product category
  2. User selects a template — this calls apply_template()
  3. apply_template() runs fit_analysis: do real component dimensions fit?
  4. Layout engine uses template region constraints for positioning
  5. Concept generator uses template identity cues for visual language
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class RegionDef:
    key: str
    label: str
    component_category: str      # matches ProjectComponent.category values
    required: bool
    # Position as fraction of template bounding box (0.0–1.0), centre point
    cx: float
    cy: float
    # Suggested size fraction of total width/height
    w_frac: float
    h_frac: float
    # Hard minimum physical dimensions (mm); None = no constraint
    min_w_mm: float | None = None
    min_h_mm: float | None = None
    max_w_mm: float | None = None
    max_h_mm: float | None = None
    notes: str = ""


@dataclass
class ArchTemplate:
    key: str
    name: str
    category: str                # internal category slug
    category_display: str
    description: str
    tagline: str
    # Physical proportion hints (mm) — derived from ergonomics, not from components
    nominal_w_mm: float
    nominal_h_mm: float
    nominal_d_mm: float
    # Regions, ordered top → bottom (primary flow)
    regions: list[RegionDef] = field(default_factory=list)
    # Visual identity cues injected into render / concept prompts
    identity_cues: list[str] = field(default_factory=list)
    # Extra SVG class added to the body shape (used in template SVG)
    body_shape: str = "rect"     # "rect" | "rounded" | "tapered_top" | "oval"
    # Grip zone description for ergonomic scoring
    grip_zone: str = ""


# ---------------------------------------------------------------------------
# Template definitions
# ---------------------------------------------------------------------------

TEMPLATES: dict[str, ArchTemplate] = {}


def _reg(**kw) -> RegionDef:
    return RegionDef(**kw)


# ── Voice Changer / Megaphone ──────────────────────────────────────────────

TEMPLATES["megaphone"] = ArchTemplate(
    key="megaphone",
    name="Megaphone",
    category="voice_changer",
    category_display="Voice Changer",
    description="Wide flared horn at the front, microphone intake at rear, "
                "grip handle in the middle. Classic bullhorn silhouette.",
    tagline="Flared-horn voice changer everyone recognises",
    nominal_w_mm=180,
    nominal_h_mm=80,
    nominal_d_mm=80,
    body_shape="tapered_top",
    grip_zone="centre barrel, right-hand wrap",
    regions=[
        _reg(key="horn", label="Speaker Horn", component_category="speaker",
             required=True, cx=0.15, cy=0.5, w_frac=0.25, h_frac=0.80,
             min_w_mm=40, min_h_mm=40, notes="Flared front opening"),
        _reg(key="grip", label="Grip Barrel", component_category="battery",
             required=True, cx=0.55, cy=0.5, w_frac=0.30, h_frac=0.55,
             min_w_mm=35, max_w_mm=55, notes="Diameter 40-55 mm for adult grip"),
        _reg(key="mic_intake", label="Mic Intake", component_category="microphone",
             required=True, cx=0.88, cy=0.5, w_frac=0.12, h_frac=0.30,
             min_w_mm=10, notes="Rear opening pointing away from user"),
        _reg(key="trigger", label="Push-to-Talk", component_category="button",
             required=True, cx=0.55, cy=0.80, w_frac=0.15, h_frac=0.12,
             notes="Index-finger trigger position"),
        _reg(key="pitch_ctrl", label="Pitch / Effect Controls", component_category="button",
             required=False, cx=0.55, cy=0.20, w_frac=0.25, h_frac=0.12,
             notes="Top of grip — thumb-reachable dials or buttons"),
        _reg(key="charge_port", label="Charge Port", component_category="usb",
             required=False, cx=0.70, cy=0.95, w_frac=0.08, h_frac=0.05,
             notes="Bottom of grip"),
    ],
    identity_cues=[
        "flared megaphone horn at one end",
        "cylindrical grip barrel",
        "trigger button on underside",
        "tapered body from horn to mic",
    ],
)

TEMPLATES["toy_microphone"] = ArchTemplate(
    key="toy_microphone",
    name="Handheld Microphone",
    category="voice_changer",
    category_display="Voice Changer",
    description="Classic stick microphone silhouette: large round mic head at "
                "the top, cylindrical handle body, USB-C at the bottom.",
    tagline="Stick-mic voice changer — iconic shape",
    nominal_w_mm=55,
    nominal_h_mm=190,
    nominal_d_mm=55,
    body_shape="oval",
    grip_zone="lower third of handle",
    regions=[
        _reg(key="mic_head", label="Microphone Head", component_category="microphone",
             required=True, cx=0.50, cy=0.12, w_frac=0.90, h_frac=0.22,
             min_w_mm=40, notes="Spherical grille housing"),
        _reg(key="speaker_band", label="Speaker Band", component_category="speaker",
             required=True, cx=0.50, cy=0.32, w_frac=0.85, h_frac=0.10,
             notes="Wrapped speaker strip below head"),
        _reg(key="display", label="Effect Display", component_category="display",
             required=False, cx=0.50, cy=0.46, w_frac=0.65, h_frac=0.10,
             notes="Small OLED or LED strip showing effect mode"),
        _reg(key="effect_buttons", label="Effect Buttons", component_category="button",
             required=True, cx=0.50, cy=0.60, w_frac=0.80, h_frac=0.14,
             notes="Row of effect-select buttons in grip zone"),
        _reg(key="battery_body", label="Battery", component_category="battery",
             required=True, cx=0.50, cy=0.78, w_frac=0.75, h_frac=0.18,
             notes="Lower handle — battery cylindrical stack"),
        _reg(key="charge_port", label="Charge Port", component_category="usb",
             required=False, cx=0.50, cy=0.97, w_frac=0.25, h_frac=0.04,
             notes="Bottom of handle"),
    ],
    identity_cues=[
        "round microphone head at top",
        "cylindrical handle body",
        "effect buttons in the grip zone",
        "USB-C port at the very bottom",
    ],
)


# ── Walkie Talkie ──────────────────────────────────────────────────────────

TEMPLATES["handheld_communicator"] = ArchTemplate(
    key="handheld_communicator",
    name="Handheld Communicator",
    category="walkie_talkie",
    category_display="Walkie Talkie",
    description="Tall slim body with antenna top-left, speaker grille at top, "
                "large PTT button on side, channel knob at top, mic slot at bottom.",
    tagline="Classic walkie-talkie proportions — instantly recognisable",
    nominal_w_mm=55,
    nominal_h_mm=145,
    nominal_d_mm=28,
    body_shape="rounded",
    grip_zone="centre height, one-hand wrap",
    regions=[
        _reg(key="antenna", label="Antenna", component_category="antenna",
             required=True, cx=0.20, cy=0.04, w_frac=0.08, h_frac=0.10,
             notes="Top-left stub antenna, 30-50 mm extension above body"),
        _reg(key="channel_knob", label="Channel / Volume Knob", component_category="button",
             required=True, cx=0.75, cy=0.05, w_frac=0.30, h_frac=0.07,
             notes="Top-right rotary knob"),
        _reg(key="speaker", label="Speaker Grille", component_category="speaker",
             required=True, cx=0.50, cy=0.18, w_frac=0.80, h_frac=0.22,
             min_w_mm=35, notes="Rows of horizontal slots"),
        _reg(key="display", label="Status Display", component_category="display",
             required=False, cx=0.50, cy=0.38, w_frac=0.75, h_frac=0.12,
             notes="Channel / battery / signal indicators"),
        _reg(key="ptt", label="Push-to-Talk", component_category="button",
             required=True, cx=-0.05, cy=0.50, w_frac=0.12, h_frac=0.18,
             notes="Left-side protruding PTT bar — thumb of holding hand"),
        _reg(key="keypad", label="Keypad / Controls", component_category="button",
             required=False, cx=0.50, cy=0.60, w_frac=0.80, h_frac=0.20,
             notes="Channel-select buttons or numeric keypad"),
        _reg(key="battery", label="Battery Pack", component_category="battery",
             required=True, cx=0.50, cy=0.82, w_frac=0.85, h_frac=0.16,
             notes="Removable battery compartment at bottom of body"),
        _reg(key="mic_port", label="Mic / Accessory Port", component_category="microphone",
             required=True, cx=0.50, cy=0.95, w_frac=0.30, h_frac=0.05,
             notes="Bottom mic slot or 3.5 mm jack"),
    ],
    identity_cues=[
        "stub antenna upper-left",
        "tall narrow body for one-hand grip",
        "horizontal speaker grille slots at top",
        "side PTT bar",
        "channel knob on top face",
    ],
)

TEMPLATES["classic_radio"] = ArchTemplate(
    key="classic_radio",
    name="Classic Radio",
    category="walkie_talkie",
    category_display="Walkie Talkie",
    description="Wider, squarer body inspired by military radios — belt-clip "
                "back, large speaker front, chunky PTT button on the side.",
    tagline="Wide-body military-radio look",
    nominal_w_mm=72,
    nominal_h_mm=130,
    nominal_d_mm=34,
    body_shape="rounded",
    grip_zone="lower half",
    regions=[
        _reg(key="antenna", label="Antenna", component_category="antenna",
             required=True, cx=0.15, cy=0.03, w_frac=0.07, h_frac=0.08),
        _reg(key="speaker", label="Speaker Grille", component_category="speaker",
             required=True, cx=0.50, cy=0.22, w_frac=0.85, h_frac=0.30,
             min_w_mm=50, notes="Large front speaker, concentric circle pattern"),
        _reg(key="display", label="Status Display", component_category="display",
             required=False, cx=0.50, cy=0.44, w_frac=0.70, h_frac=0.10),
        _reg(key="ptt", label="Push-to-Talk", component_category="button",
             required=True, cx=-0.05, cy=0.55, w_frac=0.12, h_frac=0.20,
             notes="Left side bar"),
        _reg(key="controls", label="Channel Controls", component_category="button",
             required=True, cx=0.50, cy=0.60, w_frac=0.85, h_frac=0.18),
        _reg(key="battery", label="Battery", component_category="battery",
             required=True, cx=0.50, cy=0.82, w_frac=0.85, h_frac=0.16),
        _reg(key="mic", label="Microphone", component_category="microphone",
             required=True, cx=0.50, cy=0.95, w_frac=0.20, h_frac=0.04),
    ],
    identity_cues=[
        "wide square body",
        "large circular speaker grille",
        "side PTT bar",
        "antenna top-left",
    ],
)


# ── Wearable Mask ──────────────────────────────────────────────────────────

TEMPLATES["wearable_mask"] = ArchTemplate(
    key="wearable_mask",
    name="Wearable Face Mask",
    category="wearable_mask",
    category_display="Wearable Mask",
    description="Face-contoured shell with eye opening in the upper third, "
                "speaker/mic mouth region at lower centre, strap attachment "
                "points on both sides.",
    tagline="Face mask — eye slot, mouth grille, strap tabs",
    nominal_w_mm=180,
    nominal_h_mm=120,
    nominal_d_mm=60,
    body_shape="oval",
    grip_zone="strap attachment points",
    regions=[
        _reg(key="eye_region", label="Eye Opening", component_category="display",
             required=True, cx=0.50, cy=0.22, w_frac=0.70, h_frac=0.22,
             notes="Visor or transparent panel — must clear user eye line"),
        _reg(key="forehead", label="Forehead Electronics Bay", component_category="pcb",
             required=False, cx=0.50, cy=0.08, w_frac=0.60, h_frac=0.12,
             notes="PCB / MCU behind forehead shell"),
        _reg(key="mouth_speaker", label="Mouth / Speaker Grille", component_category="speaker",
             required=True, cx=0.50, cy=0.72, w_frac=0.55, h_frac=0.22,
             notes="Voice output and microphone — stylised mouth region"),
        _reg(key="cheek_battery", label="Cheek Battery Pods", component_category="battery",
             required=True, cx=0.15, cy=0.55, w_frac=0.18, h_frac=0.28,
             notes="Left cheek pod — balanced weight"),
        _reg(key="cheek_battery_r", label="Cheek Battery (right)", component_category="battery",
             required=False, cx=0.85, cy=0.55, w_frac=0.18, h_frac=0.28,
             notes="Right cheek pod — optional second cell"),
        _reg(key="strap_left", label="Strap Attachment (left)", component_category="other",
             required=True, cx=0.02, cy=0.50, w_frac=0.06, h_frac=0.20,
             notes="Elastic strap anchor tab"),
        _reg(key="strap_right", label="Strap Attachment (right)", component_category="other",
             required=True, cx=0.98, cy=0.50, w_frac=0.06, h_frac=0.20,
             notes="Elastic strap anchor tab"),
        _reg(key="mic_nose", label="Microphone (nose bridge)", component_category="microphone",
             required=True, cx=0.50, cy=0.48, w_frac=0.12, h_frac=0.08,
             notes="Centred below eye opening"),
        _reg(key="charge_chin", label="Charge Port (chin)", component_category="usb",
             required=False, cx=0.50, cy=0.95, w_frac=0.12, h_frac=0.05,
             notes="Bottom-centre chin"),
    ],
    identity_cues=[
        "oval face contour shell",
        "eye visor opening in upper third",
        "stylised mouth speaker grille",
        "strap attachment tabs on both sides",
        "cheek battery pods for weight balance",
    ],
)


# ── Educational Handheld ───────────────────────────────────────────────────

TEMPLATES["screen_first_handheld"] = ArchTemplate(
    key="screen_first_handheld",
    name="Screen-First Handheld",
    category="educational_handheld",
    category_display="Educational Handheld",
    description="Game-Boy style: large screen occupies the top 55% of the "
                "face, D-pad and action buttons in the lower grip zone.",
    tagline="Big screen, game-pad controls below — tablet-in-hand feel",
    nominal_w_mm=75,
    nominal_h_mm=130,
    nominal_d_mm=22,
    body_shape="rounded",
    grip_zone="lower grip wings",
    regions=[
        _reg(key="screen", label="Main Display", component_category="display",
             required=True, cx=0.50, cy=0.28, w_frac=0.80, h_frac=0.45,
             min_w_mm=50, min_h_mm=40, notes="Primary interaction surface"),
        _reg(key="speaker_left", label="Speaker (left)", component_category="speaker",
             required=True, cx=0.12, cy=0.28, w_frac=0.10, h_frac=0.20,
             notes="Stereo left grille beside screen"),
        _reg(key="speaker_right", label="Speaker (right)", component_category="speaker",
             required=False, cx=0.88, cy=0.28, w_frac=0.10, h_frac=0.20,
             notes="Stereo right grille beside screen"),
        _reg(key="dpad", label="D-Pad", component_category="button",
             required=True, cx=0.22, cy=0.70, w_frac=0.28, h_frac=0.22,
             notes="4-way directional control, left grip"),
        _reg(key="action_buttons", label="Action Buttons", component_category="button",
             required=True, cx=0.75, cy=0.70, w_frac=0.28, h_frac=0.22,
             notes="A/B/X/Y cluster, right grip"),
        _reg(key="menu_buttons", label="Start / Select", component_category="button",
             required=False, cx=0.50, cy=0.72, w_frac=0.18, h_frac=0.10,
             notes="Centre menu buttons"),
        _reg(key="battery", label="Battery", component_category="battery",
             required=True, cx=0.50, cy=0.88, w_frac=0.75, h_frac=0.14,
             notes="Bottom of body below grip"),
        _reg(key="charge_port", label="Charge Port", component_category="usb",
             required=False, cx=0.50, cy=0.97, w_frac=0.20, h_frac=0.04,
             notes="Bottom centre"),
    ],
    identity_cues=[
        "large portrait screen in upper half",
        "left d-pad and right button cluster",
        "rounded shoulder corners",
        "USB-C at bottom",
    ],
)

TEMPLATES["button_grid_handheld"] = ArchTemplate(
    key="button_grid_handheld",
    name="Button-Grid Handheld",
    category="educational_handheld",
    category_display="Educational Handheld",
    description="Calculator / learning toy style: small screen at top, large "
                "grid of labelled buttons covers the lower two-thirds.",
    tagline="Chunky button grid — math toy, calculator, quiz device",
    nominal_w_mm=80,
    nominal_h_mm=140,
    nominal_d_mm=20,
    body_shape="rounded",
    grip_zone="sides and back",
    regions=[
        _reg(key="screen", label="Display", component_category="display",
             required=True, cx=0.50, cy=0.14, w_frac=0.75, h_frac=0.18,
             min_w_mm=40, notes="Small status / answer display"),
        _reg(key="speaker", label="Speaker", component_category="speaker",
             required=True, cx=0.50, cy=0.31, w_frac=0.60, h_frac=0.10,
             notes="Horizontal grille below display"),
        _reg(key="button_grid", label="Button Grid", component_category="button",
             required=True, cx=0.50, cy=0.64, w_frac=0.88, h_frac=0.52,
             notes="4×4 or 5×4 labelled button matrix"),
        _reg(key="battery", label="Battery", component_category="battery",
             required=True, cx=0.50, cy=0.90, w_frac=0.75, h_frac=0.12,
             notes="Behind button grid panel"),
        _reg(key="charge_port", label="Charge Port", component_category="usb",
             required=False, cx=0.50, cy=0.97, w_frac=0.18, h_frac=0.04),
    ],
    identity_cues=[
        "small display at top",
        "large button grid in lower two-thirds",
        "uniform button spacing",
        "calculator / quiz device proportions",
    ],
)


_register(
    key="tubular_device",
    name="Tubular / Cylindrical Device",
    category="mechanical_tubular",
    category_display="Mechanical · Tubular",
    tagline="Multi-part cylindrical body, reservoir, threaded cap, O-ring seal, and mouthpiece",
    description="Ideal for passive blow-through devices, bubble tubes, pens, inhalers, and cylindrical dispensers.",
    nominal_w_mm=16.0,
    nominal_h_mm=95.0,
    nominal_d_mm=16.0,
    regions=[
        _reg(key="mouthpiece", label="Mouthpiece / Nozzle", component_category="nozzle", required=True, cx=0.50, cy=0.12, w_frac=0.55, h_frac=0.18),
        _reg(key="mesh_ring", label="Mesh / Baffle Ring", component_category="mechanism", required=False, cx=0.50, cy=0.26, w_frac=0.55, h_frac=0.08),
        _reg(key="reservoir", label="Body & Reservoir Tube", component_category="reservoir", required=True, cx=0.50, cy=0.56, w_frac=0.65, h_frac=0.46),
        _reg(key="oring", label="O-Ring Seal", component_category="seal", required=True, cx=0.50, cy=0.82, w_frac=0.65, h_frac=0.05),
        _reg(key="fill_cap", label="Threaded Fill Cap", component_category="cap", required=True, cx=0.50, cy=0.92, w_frac=0.70, h_frac=0.12),
    ],
    identity_cues=["slim cylindrical tube", "tapered mouthpiece", "threaded bottom fill cap", "clear Tritan reservoir"],
)

_register(
    key="container_cap",
    name="Multi-Part Container & Cap",
    category="mechanical_container",
    category_display="Mechanical · Container",
    tagline="Closed-bottom vessel body, threaded lid, silicone gasket, and dispensing insert",
    description="Ideal for refillable bottles, pods, jars, cartridges, and liquid/powder consumer containers.",
    nominal_w_mm=42.0,
    nominal_h_mm=110.0,
    nominal_d_mm=42.0,
    regions=[
        _reg(key="lid", label="Threaded Cap / Lid", component_category="cap", required=True, cx=0.50, cy=0.14, w_frac=0.72, h_frac=0.18),
        _reg(key="gasket", label="Silicone Gasket", component_category="seal", required=True, cx=0.50, cy=0.25, w_frac=0.65, h_frac=0.05),
        _reg(key="insert", label="Dispensing Insert", component_category="mechanism", required=False, cx=0.50, cy=0.33, w_frac=0.60, h_frac=0.09),
        _reg(key="vessel", label="Vessel Body", component_category="reservoir", required=True, cx=0.50, cy=0.68, w_frac=0.82, h_frac=0.58),
    ],
    identity_cues=["cylindrical vessel", "threaded screw lid", "child-resistant collar", "silicone gasket"],
)

_register(
    key="handheld_mechanical",
    name="Handheld Mechanical Assembly",
    category="mechanical_handheld",
    category_display="Mechanical · Handheld",
    tagline="Ergonomic hollow body shell, snap-fit end cap, internal baffle, and tapered nozzle",
    description="Ideal for non-electronic handheld tools, mechanical toys, squeeze dispensers, and passive assemblies.",
    nominal_w_mm=38.0,
    nominal_h_mm=120.0,
    nominal_d_mm=28.0,
    regions=[
        _reg(key="nozzle", label="Tapered Nozzle Tip", component_category="nozzle", required=True, cx=0.50, cy=0.14, w_frac=0.45, h_frac=0.20),
        _reg(key="baffle", label="Internal Baffle", component_category="mechanism", required=False, cx=0.50, cy=0.38, w_frac=0.72, h_frac=0.08),
        _reg(key="grip", label="Ergonomic Body Shell", component_category="body", required=True, cx=0.50, cy=0.62, w_frac=0.82, h_frac=0.46),
        _reg(key="end_cap", label="Snap-Fit End Cap", component_category="cap", required=True, cx=0.50, cy=0.92, w_frac=0.82, h_frac=0.10),
    ],
    identity_cues=["ergonomic grip housing", "snap-fit end cap", "tapered output nozzle"],
)

_register(
    key="custom_mechanical",
    name="Custom Mechanical Breakdown",
    category="mechanical_custom",
    category_display="Mechanical · Custom",
    tagline="Parametric multi-part mechanical assembly synced to your specification dimensions",
    description="Start from your spec's parsed dimensions and customize wall thickness, tolerances, threads, and 3D-print clearances.",
    nominal_w_mm=24.0,
    nominal_h_mm=100.0,
    nominal_d_mm=24.0,
    regions=[
        _reg(key="top_part", label="Proximal / Top Part", component_category="nozzle", required=True, cx=0.50, cy=0.16, w_frac=0.65, h_frac=0.20),
        _reg(key="main_body", label="Primary Housing / Body", component_category="body", required=True, cx=0.50, cy=0.54, w_frac=0.75, h_frac=0.48),
        _reg(key="closure", label="Closure & Seal", component_category="cap", required=True, cx=0.50, cy=0.88, w_frac=0.72, h_frac=0.14),
    ],
    identity_cues=["parametric multi-part mechanical CAD", "3D-printable STL assembly"],
)


# ---------------------------------------------------------------------------
# Lookup helpers
# ---------------------------------------------------------------------------

def all_templates() -> list[ArchTemplate]:
    return list(TEMPLATES.values())


def get_template(key: str) -> ArchTemplate | None:
    return TEMPLATES.get(key)


def templates_for_category(category: str) -> list[ArchTemplate]:
    return [t for t in TEMPLATES.values() if t.category == category]


def detect_matching_templates(idea: str) -> list[ArchTemplate]:
    """Return templates whose category matches keywords in the product idea."""
    idea_lower = idea.lower()
    category_keywords = {
        "voice_changer": ["voice changer", "voice change", "pitch", "megaphone", "microphone toy", "karaoke"],
        "walkie_talkie": ["walkie talkie", "walkie-talkie", "radio", "communicator", "two-way", "push to talk"],
        "wearable_mask": ["mask", "face mask", "wearable", "helmet", "visor", "face shield"],
        "educational_handheld": ["math", "learning", "educational", "quiz", "spelling", "calculator", "game boy", "handheld game"],
        "mechanical_tubular": ["bubble", "cigarette", "tube", "inhaler", "pen", "wand", "straw", "mouthpiece", "passive", "blow"],
        "mechanical_container": ["bottle", "container", "jar", "pod", "cartridge", "dispenser", "cap", "reservoir"],
        "mechanical_handheld": ["mechanical", "non-electronic", "nozzle", "tool", "baffle", "squeeze"],
    }
    matched_categories: set[str] = set()
    for cat, keywords in category_keywords.items():
        if any(kw in idea_lower for kw in keywords):
            matched_categories.add(cat)

    if matched_categories:
        result = []
        for cat in matched_categories:
            result.extend(templates_for_category(cat))
        return result

    # Default: return all templates
    return all_templates()


# ---------------------------------------------------------------------------
# Component fit analysis
# ---------------------------------------------------------------------------

def _get_dims(pc) -> tuple[float, float, float]:
    """Return (w, h, d) in mm for a ProjectComponent."""
    comp = pc.component
    attrs = (comp.attributes or {}) if comp else {}

    def _f(*keys):
        for k in keys:
            try:
                v = attrs.get(k)
                if v:
                    return float(v)
            except (TypeError, ValueError):
                pass
        return 0.0

    w = _f("width_mm", "pcb_width_mm", "size_mm")
    h = _f("height_mm", "pcb_height_mm", "size_mm")
    d = _f("depth_mm", "thickness_mm")

    if not w:
        dia = _f("diameter_mm")
        w = w or dia
        h = h or dia
    return w, h, d


def fit_components(template: ArchTemplate, project) -> dict[str, Any]:
    """Check whether project components fit in template regions.

    Returns:
        {
          region_key: {
            "region": RegionDef,
            "component": display_name | None,
            "fits": True | False | None (no component),
            "notes": str,
          },
          "_summary": {"ok": int, "warn": int, "missing": int}
        }
    """
    # Build a map: component_category → [ProjectComponent]
    cat_map: dict[str, list] = {}
    for pc in project.components.select_related("component").all():
        cat = pc.category  # raw category slug
        cat_map.setdefault(cat, []).append(pc)

    results: dict[str, Any] = {}
    ok = warn = missing = 0

    for region in template.regions:
        cat = region.component_category
        pcs = cat_map.get(cat, [])
        if not pcs:
            # Try display name matching
            pcs_display = [
                pc for pc in project.components.select_related("component").all()
                if cat in pc.get_category_display().lower()
            ]
            pcs = pcs_display

        if not pcs:
            entry = {
                "region": region,
                "component": None,
                "fits": None,
                "notes": "No component assigned" if region.required else "Optional — no component",
            }
            if region.required:
                missing += 1
            results[region.key] = entry
            continue

        pc = pcs[0]
        w, h, d = _get_dims(pc)
        issues = []

        if region.min_w_mm and w and w < region.min_w_mm:
            issues.append(f"width {w:.0f} mm < min {region.min_w_mm:.0f} mm")
        if region.min_h_mm and h and h < region.min_h_mm:
            issues.append(f"height {h:.0f} mm < min {region.min_h_mm:.0f} mm")
        if region.max_w_mm and w and w > region.max_w_mm:
            issues.append(f"width {w:.0f} mm > max {region.max_w_mm:.0f} mm")
        if region.max_h_mm and h and h > region.max_h_mm:
            issues.append(f"height {h:.0f} mm > max {region.max_h_mm:.0f} mm")

        fits = len(issues) == 0
        if fits:
            ok += 1
        else:
            warn += 1

        results[region.key] = {
            "region": region,
            "component": pc.display_name,
            "fits": fits,
            "notes": "; ".join(issues) if issues else "OK",
        }

    results["_summary"] = {"ok": ok, "warn": warn, "missing": missing}
    return results


def compute_dimensions_from_template(template: ArchTemplate, project) -> dict[str, float]:
    """Derive enclosure dimensions from the template's nominal proportions.

    Adjusts for the largest component in each primary region (speaker / battery).
    Returns {width_mm, height_mm, depth_mm}.
    """
    w = template.nominal_w_mm
    h = template.nominal_h_mm
    d = template.nominal_d_mm

    for pc in project.components.select_related("component").all():
        pw, ph, pd = _get_dims(pc)
        cat = pc.get_category_display().lower()
        if "speaker" in cat and pw:
            w = max(w, pw + 10)
        if "battery" in cat and ph:
            h = max(h, ph + 20)
        if pd:
            d = max(d, pd + 8)

    return {"width_mm": round(w), "height_mm": round(h), "depth_mm": round(d)}


# ---------------------------------------------------------------------------
# Template SVG generator
# ---------------------------------------------------------------------------

def render_template_svg(template: ArchTemplate, width: int = 300, height: int = 400) -> bytes:
    """Generate a structural SVG showing the product silhouette and labelled regions."""

    tw = template.nominal_w_mm
    th = template.nominal_h_mm

    # Padding inside the SVG canvas
    pad = 30
    scale_x = (width - pad * 2) / tw
    scale_y = (height - pad * 2) / th

    def px(frac_x: float, frac_y: float, w_frac: float = 0, h_frac: float = 0):
        """Convert template fractions to SVG px (cx/cy = centre)."""
        cx = pad + frac_x * (width - pad * 2)
        cy = pad + frac_y * (height - pad * 2)
        rw = w_frac * (width - pad * 2)
        rh = h_frac * (height - pad * 2)
        return cx, cy, rw, rh

    lines: list[str] = []

    lines.append(f'<svg xmlns="http://www.w3.org/2000/svg" '
                 f'viewBox="0 0 {width} {height}" '
                 f'width="{width}" height="{height}">')

    lines.append("""
  <defs>
    <style>
      .body { fill: #1e293b; stroke: #475569; stroke-width: 2; }
      .region { fill: #0f172a; stroke: #64748b; stroke-width: 1; stroke-dasharray: 4 3; }
      .region-required { stroke: #3b82f6; }
      .region-optional  { stroke: #475569; }
      .label { font-family: monospace; font-size: 9px; fill: #94a3b8; text-anchor: middle; }
      .label-small { font-size: 7px; fill: #64748b; }
      .title { font-family: monospace; font-size: 12px; fill: #e2e8f0; text-anchor: middle; font-weight: bold; }
      .tagline { font-family: monospace; font-size: 8px; fill: #64748b; text-anchor: middle; }
    </style>
  </defs>""")

    # ── Body silhouette ────────────────────────────────────────────────────
    bx, by = pad, pad
    bw, bh = width - pad * 2, height - pad * 2
    r = 16 if template.body_shape in ("rounded", "oval") else 4

    if template.body_shape == "tapered_top":
        # Tapered left edge (megaphone)
        taper = bw * 0.18
        points = (
            f"{bx + taper},{by} "
            f"{bx + bw},{by} "
            f"{bx + bw},{by + bh} "
            f"{bx},{by + bh} "
            f"{bx},{by + bh * 0.25}"
        )
        lines.append(f'  <polygon class="body" points="{points}"/>')
    else:
        lines.append(f'  <rect class="body" x="{bx}" y="{by}" '
                     f'width="{bw}" height="{bh}" rx="{r}" ry="{r}"/>')

    # ── Regions ────────────────────────────────────────────────────────────
    for region in template.regions:
        # Skip side-mounted regions (cx < 0 or cx > 1) from body SVG
        if region.cx < 0 or region.cx > 1:
            # Draw as a side tab
            tab_y = pad + region.cy * (height - pad * 2)
            tab_h = region.h_frac * (height - pad * 2)
            if region.cx < 0:
                lines.append(f'  <rect class="region region-required" '
                             f'x="{pad - 14}" y="{tab_y - tab_h/2:.1f}" '
                             f'width="14" height="{tab_h:.1f}"/>')
                lines.append(f'  <text class="label label-small" '
                             f'x="{pad - 7}" y="{tab_y + 3:.1f}" '
                             f'transform="rotate(-90 {pad-7} {tab_y})">{region.label}</text>')
            continue

        cx, cy, rw, rh = px(region.cx, region.cy, region.w_frac, region.h_frac)
        x1 = cx - rw / 2
        y1 = cy - rh / 2
        cls = "region-required" if region.required else "region-optional"

        # Special rendering for specific region types
        if "speaker" in region.key or "horn" in region.key:
            lines.append(_svg_speaker_region(x1, y1, rw, rh, cls))
        elif "eye" in region.key or "screen" in region.key or "display" in region.key:
            lines.append(_svg_screen_region(x1, y1, rw, rh, cls))
        elif "antenna" in region.key:
            lines.append(_svg_antenna_region(cx, y1, rh, cls))
        elif "button" in region.key or "keypad" in region.key or "grid" in region.key:
            lines.append(_svg_button_region(x1, y1, rw, rh, cls))
        elif "mic" in region.key:
            lines.append(_svg_mic_region(cx, cy, rw * 0.4, cls))
        else:
            lines.append(f'  <rect class="region {cls}" '
                        f'x="{x1:.1f}" y="{y1:.1f}" '
                        f'width="{rw:.1f}" height="{rh:.1f}" rx="3" ry="3"/>')

        lines.append(f'  <text class="label" x="{cx:.1f}" y="{cy + 4:.1f}">'
                    f'{region.label}</text>')

    # ── Title ──────────────────────────────────────────────────────────────
    lines.append(f'  <text class="title" x="{width//2}" y="{height - 10}">'
                f'{template.name}</text>')

    lines.append("</svg>")
    return "\n".join(lines).encode()


# ── SVG sub-shapes ─────────────────────────────────────────────────────────

def _svg_speaker_region(x: float, y: float, w: float, h: float, cls: str) -> str:
    lines = [f'  <rect class="region {cls}" x="{x:.1f}" y="{y:.1f}" '
             f'width="{w:.1f}" height="{h:.1f}" rx="4" ry="4"/>']
    slot_h = max(1.5, h * 0.08)
    n = max(2, int(h / (slot_h * 2.8)))
    gap = h / (n + 1)
    for i in range(n):
        sy = y + gap * (i + 1) - slot_h / 2
        lines.append(f'  <rect x="{x+4:.1f}" y="{sy:.1f}" '
                    f'width="{w-8:.1f}" height="{slot_h:.1f}" '
                    f'rx="1" fill="#3b82f6" opacity="0.6"/>')
    return "\n".join(lines)


def _svg_screen_region(x: float, y: float, w: float, h: float, cls: str) -> str:
    return (f'  <rect class="region {cls}" x="{x:.1f}" y="{y:.1f}" '
            f'width="{w:.1f}" height="{h:.1f}" rx="5" ry="5"/>'
            f'\n  <rect x="{x+3:.1f}" y="{y+3:.1f}" '
            f'width="{w-6:.1f}" height="{h-6:.1f}" '
            f'rx="3" fill="#1d4ed8" opacity="0.35"/>')


def _svg_antenna_region(cx: float, top_y: float, h: float, cls: str) -> str:
    x1 = cx - 2
    return (f'  <rect class="region {cls}" x="{x1:.1f}" y="{top_y - h*1.5:.1f}" '
            f'width="4" height="{h * 1.5:.1f}" rx="2"/>'
            f'\n  <circle cx="{cx:.1f}" cy="{top_y - h*1.5:.1f}" r="5" '
            f'fill="none" stroke="#64748b" stroke-width="1"/>')


def _svg_button_region(x: float, y: float, w: float, h: float, cls: str) -> str:
    lines = [f'  <rect class="region {cls}" x="{x:.1f}" y="{y:.1f}" '
             f'width="{w:.1f}" height="{h:.1f}" rx="4" ry="4"/>']
    cols, rows = 4, 3
    bw = (w - 8) / cols
    bh = (h - 8) / rows
    for r in range(rows):
        for c in range(cols):
            bx = x + 4 + c * bw
            by = y + 4 + r * bh
            lines.append(f'  <rect x="{bx+1:.1f}" y="{by+1:.1f}" '
                        f'width="{bw-2:.1f}" height="{bh-2:.1f}" '
                        f'rx="2" fill="#334155" stroke="#475569" stroke-width="0.5"/>')
    return "\n".join(lines)


def _svg_mic_region(cx: float, cy: float, r: float, cls: str) -> str:
    return (f'  <circle class="region {cls}" cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}"/>'
            f'\n  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{max(1,r*0.4):.1f}" '
            f'fill="#64748b" opacity="0.8"/>')
