"""Product concept render generation (Design V2).

Generates component-aware SVG concept sketches (mock) or DALL-E 3 images
(when RENDER_PROVIDER=openai + OPENAI_API_KEY).  SVG sketches use actual
component geometry — speaker grilles, keycap buttons, USB-C slot, LED glow,
screen bezels — so a user can recognise the product category at a glance.

All images stored in ProductRender.image_data (BinaryField) — no filesystem.
"""

from __future__ import annotations

import os

from .models import ProductDesignConcept, ProductRender


# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------

BTN_PALETTE = [
    "#ef4444", "#3b82f6", "#22c55e", "#f59e0b",
    "#a855f7", "#06b6d4", "#ec4899", "#84cc16",
]


def _btn_col(i: int) -> str:
    return BTN_PALETTE[i % len(BTN_PALETTE)]


def _hex_to_dark(col: str, factor: float = 0.6) -> str:
    col = col.lstrip("#")
    r, g, b = int(col[0:2], 16), int(col[2:4], 16), int(col[4:6], 16)
    return f"#{int(r*factor):02x}{int(g*factor):02x}{int(b*factor):02x}"


# ---------------------------------------------------------------------------
# Product-category detection
# ---------------------------------------------------------------------------

def _detect_category(idea: str) -> str:
    t = (idea or "").lower()
    if any(w in t for w in ["voice changer", "voice mod", "voice effect"]):
        return "voice_changer"
    if any(w in t for w in ["walkie", "walkie-talkie", "two-way radio"]):
        return "walkie_talkie"
    if any(w in t for w in ["calculator", "math", "learning game", "educational"]):
        return "math_game"
    if any(w in t for w in ["microphone", "karaoke", "mic "]):
        return "microphone"
    if any(w in t for w in ["game", "gaming", "handheld game"]):
        return "handheld_game"
    return "handheld"


def _category_accent(category: str) -> str:
    return {
        "voice_changer": "#7c3aed",
        "walkie_talkie": "#0f766e",
        "math_game": "#1d4ed8",
        "microphone": "#9d174d",
        "handheld_game": "#065f46",
        "handheld": "#1e3a5f",
    }.get(category, "#1e3a5f")


def _body_color(category: str) -> tuple[str, str, str]:
    """Returns (fill_start, fill_end, stroke)."""
    palettes = {
        "voice_changer":  ("#ddd6fe", "#ede9fe", "#8b5cf6"),
        "walkie_talkie":  ("#d1fae5", "#ecfdf5", "#059669"),
        "math_game":      ("#dbeafe", "#eff6ff", "#2563eb"),
        "microphone":     ("#fce7f3", "#fdf2f8", "#db2777"),
        "handheld_game":  ("#d1fae5", "#ecfdf5", "#059669"),
        "handheld":       ("#e2e8f0", "#f8fafc", "#94a3b8"),
    }
    return palettes.get(category, palettes["handheld"])


# ---------------------------------------------------------------------------
# SVG element builders
# ---------------------------------------------------------------------------

def _e(tag: str, **attrs) -> str:
    """Return a self-closing SVG element string."""
    parts = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f"<{tag} {parts}/>"


def _t(text: str, **attrs) -> str:
    parts = " ".join(f'{k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f"<text {parts}>{text}</text>"


def _speaker_grille_rect(x: float, y: float, w: float, h: float) -> list[str]:
    """Rectangular speaker grille with dot matrix."""
    out = [
        _e("rect", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}",
           rx="5", fill="#c8ccda", stroke="#9aa0b8", stroke_width="1"),
        _e("rect", x=f"{x+2:.1f}", y=f"{y+2:.1f}", width=f"{w-4:.1f}", height=f"{h-4:.1f}",
           rx="3", fill="#b8bece", stroke="none"),
    ]
    dot_x, dot_y = x + 5, y + 4
    while dot_y < y + h - 3:
        dx = dot_x
        while dx < x + w - 3:
            out.append(_e("circle", cx=f"{dx:.1f}", cy=f"{dot_y:.1f}", r="1.4", fill="#8890aa"))
            dx += 4.5
        dot_y += 4.5
    return out


def _speaker_grille_round(cx: float, cy: float, r: float) -> list[str]:
    """Circular speaker grille with concentric rings and radial dots."""
    out = [
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r:.1f}",
           fill="#c0c4d4", stroke="#9aa0b8", stroke_width="1.5"),
    ]
    # Concentric rings
    for ri in [0.7, 0.5, 0.3]:
        out.append(_e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r*ri:.1f}",
                      fill="none", stroke="#9aa0b8", stroke_width="0.8"))
    # Central dome
    out.append(_e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r*0.15:.1f}", fill="#7880a0"))
    # Radial mounting dots
    import math
    for ang in range(0, 360, 45):
        dx = cx + r * 0.85 * math.cos(math.radians(ang))
        dy = cy + r * 0.85 * math.sin(math.radians(ang))
        out.append(_e("circle", cx=f"{dx:.1f}", cy=f"{dy:.1f}", r="1.2", fill="#7880a0"))
    return out


def _screen(x: float, y: float, w: float, h: float) -> list[str]:
    """Screen with bezel, status bar, and subtle glow."""
    out = [
        # Outer bezel
        _e("rect", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}",
           rx="4", fill="#0f172a", stroke="#1e293b", stroke_width="1.5"),
        # Screen area (inset 2px)
        _e("rect", x=f"{x+2:.1f}", y=f"{y+2:.1f}", width=f"{w-4:.1f}", height=f"{h-4:.1f}",
           rx="2", fill="#0d1b3e"),
        # Status bar
        _e("rect", x=f"{x+2:.1f}", y=f"{y+2:.1f}", width=f"{w-4:.1f}", height="5",
           rx="1", fill="#1e3a8a", opacity="0.6"),
        # Content area subtle glow
        _e("rect", x=f"{x+4:.1f}", y=f"{y+9:.1f}", width=f"{w-8:.1f}", height=f"{h-14:.1f}",
           rx="1", fill="#172554", opacity="0.5"),
    ]
    return out


def _button_keycap(cx: float, cy: float, r: float, col: str, label: str = "") -> list[str]:
    """Realistic keycap with shadow, raised surface, and highlight."""
    dark = _hex_to_dark(col)
    out = [
        # Drop shadow
        _e("circle", cx=f"{cx+1:.1f}", cy=f"{cy+1.5:.1f}", r=f"{r:.1f}", fill="rgba(0,0,0,0.35)"),
        # Side (darker ring — gives 3D raised look)
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy+0.8:.1f}", r=f"{r:.1f}", fill=dark),
        # Top surface
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r:.1f}", fill=col),
        # Specular highlight
        _e("circle", cx=f"{cx-r*0.3:.1f}", cy=f"{cy-r*0.3:.1f}", r=f"{r*0.35:.1f}",
           fill="white", opacity="0.35"),
    ]
    if label and r >= 7:
        out.append(_t(label[:6], x=f"{cx:.1f}", y=f"{cy+r+10:.1f}",
                      text_anchor="middle", font_family="system-ui,sans-serif",
                      font_size="7.5", fill="#475569", font_weight="500"))
    return out


def _power_button(cx: float, cy: float, r: float) -> list[str]:
    """Power button with power icon."""
    out = [
        _e("circle", cx=f"{cx+0.8:.1f}", cy=f"{cy+1.2:.1f}", r=f"{r:.1f}", fill="rgba(0,0,0,0.35)"),
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r:.1f}", fill="#374151"),
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r:.1f}",
           fill="none", stroke="#6b7280", stroke_width="0.8"),
    ]
    # Power icon (simplified arc + line)
    import math
    ar = r * 0.55
    # Arc (270° starting from top)
    sx = cx + ar * math.cos(math.radians(-210))
    sy = cy + ar * math.sin(math.radians(-210))
    ex = cx + ar * math.cos(math.radians(-330))
    ey = cy + ar * math.sin(math.radians(-330))
    out.append(f'<path d="M{sx:.1f},{sy:.1f} A{ar:.1f},{ar:.1f} 0 1,1 {ex:.1f},{ey:.1f}"'
               f' fill="none" stroke="#9ca3af" stroke-width="1.5" stroke-linecap="round"/>')
    out.append(f'<line x1="{cx:.1f}" y1="{cy-ar:.1f}" x2="{cx:.1f}" y2="{cy:.1f}"'
               f' stroke="#9ca3af" stroke-width="1.5" stroke-linecap="round"/>')
    return out


def _volume_rocker(x: float, y: float, w: float, h: float) -> list[str]:
    """Elongated volume rocker with divider."""
    return [
        _e("rect", x=f"{x+0.8:.1f}", y=f"{y+1.5:.1f}", width=f"{w:.1f}", height=f"{h:.1f}",
           rx="3", fill="rgba(0,0,0,0.35)"),
        _e("rect", x=f"{x:.1f}", y=f"{y+0.8:.1f}", width=f"{w:.1f}", height=f"{h:.1f}",
           rx="3", fill="#4b5563"),
        _e("rect", x=f"{x:.1f}", y=f"{y:.1f}", width=f"{w:.1f}", height=f"{h:.1f}",
           rx="3", fill="#6b7280", stroke="#9ca3af", stroke_width="0.8"),
        # Divider
        _e("line", x1=f"{x+w/2:.1f}", y1=f"{y+2:.1f}", x2=f"{x+w/2:.1f}", y2=f"{y+h-2:.1f}",
           stroke="#374151", stroke_width="1"),
        _t("+", x=f"{x+w*0.25:.1f}", y=f"{y+h/2+3:.1f}", text_anchor="middle",
           font_family="system-ui", font_size="8", fill="#d1d5db"),
        _t("−", x=f"{x+w*0.75:.1f}", y=f"{y+h/2+3:.1f}", text_anchor="middle",
           font_family="system-ui", font_size="10", fill="#d1d5db"),
    ]


def _usbc_port(cx: float, cy: float, w: float, h: float) -> list[str]:
    """USB-C oval port opening."""
    rx = min(w, h) * 0.45
    return [
        _e("rect", x=f"{cx-w/2-0.5:.1f}", y=f"{cy-h/2+0.5:.1f}",
           width=f"{w+1:.1f}", height=f"{h+1:.1f}", rx=f"{rx:.1f}", fill="#0f172a"),
        _e("rect", x=f"{cx-w/2:.1f}", y=f"{cy-h/2:.1f}",
           width=f"{w:.1f}", height=f"{h:.1f}", rx=f"{rx:.1f}",
           fill="#1f2937", stroke="#6b7280", stroke_width="1"),
        # Center pin divider
        _e("rect", x=f"{cx-w*0.08:.1f}", y=f"{cy-h/2+1:.1f}",
           width=f"{w*0.16:.1f}", height=f"{h-2:.1f}", rx="0.5", fill="#374151"),
    ]


def _headphone_jack(cx: float, cy: float, r: float) -> list[str]:
    """3.5mm headphone jack — circular hole."""
    return [
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r+1:.1f}", fill="#0f172a"),
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r:.1f}", fill="#111827",
           stroke="#4b5563", stroke_width="1"),
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r*0.4:.1f}", fill="#000"),
    ]


def _led(cx: float, cy: float, r: float = 3, col: str = "#22c55e") -> list[str]:
    """LED indicator with glow halo."""
    return [
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r*2.8:.1f}", fill=col, opacity="0.12"),
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r*1.7:.1f}", fill=col, opacity="0.25"),
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r:.1f}", fill=col),
        _e("circle", cx=f"{cx-r*0.3:.1f}", cy=f"{cy-r*0.3:.1f}", r=f"{r*0.4:.1f}",
           fill="white", opacity="0.6"),
    ]


def _microphone_hole(cx: float, cy: float, r: float) -> list[str]:
    """Microphone hole with mesh."""
    out = [
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r+1:.1f}", fill="#0f172a"),
        _e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r=f"{r:.1f}",
           fill="#111827", stroke="#374151", stroke_width="0.8"),
    ]
    # Tiny mesh dots
    import math
    for angle in range(0, 360, 60):
        dr = r * 0.55
        dx = cx + dr * math.cos(math.radians(angle))
        dy = cy + dr * math.sin(math.radians(angle))
        out.append(_e("circle", cx=f"{dx:.1f}", cy=f"{dy:.1f}", r="0.8", fill="#4b5563"))
    out.append(_e("circle", cx=f"{cx:.1f}", cy=f"{cy:.1f}", r="0.8", fill="#4b5563"))
    return out


def _antenna(x: float, y: float, h: float) -> list[str]:
    """Walkie-talkie antenna stub."""
    return [
        _e("rect", x=f"{x-1.5:.1f}", y=f"{y-h:.1f}", width="3", height=f"{h:.1f}",
           rx="1.5", fill="#6b7280", stroke="#9ca3af", stroke_width="0.8"),
        _e("circle", cx=f"{x:.1f}", cy=f"{y-h:.1f}", r="2.5", fill="#9ca3af"),
    ]


def _push_button_array(cx: float, cy: float, rows: int, cols: int, r: float,
                        gap: float, start_idx: int = 0) -> list[str]:
    """Grid of keycaps for a keypad area (calculator/game)."""
    out = []
    total_w = cols * r * 2 + (cols - 1) * gap
    total_h = rows * r * 2 + (rows - 1) * gap
    ox = cx - total_w / 2 + r
    oy = cy - total_h / 2 + r
    for row in range(rows):
        for col in range(cols):
            bx = ox + col * (r * 2 + gap)
            by = oy + row * (r * 2 + gap)
            col_idx = start_idx + row * cols + col
            out.extend(_button_keycap(bx, by, r, _btn_col(col_idx)))
    return out


# ---------------------------------------------------------------------------
# Port dispatcher
# ---------------------------------------------------------------------------

def _draw_port(name: str, cx: float, cy: float, w: float, h: float) -> list[str]:
    nl = (name or "").lower()
    if "usb" in nl or "type-c" in nl or "usb-c" in nl:
        return _usbc_port(cx, cy, max(w, 9), max(h, 3.5))
    if "3.5" in nl or "headphone" in nl or "audio" in nl or "jack" in nl:
        return _headphone_jack(cx, cy, min(w, h) / 2)
    if "mic" in nl or "microphone" in nl:
        return _microphone_hole(cx, cy, min(w, h) / 2)
    # Generic port
    return [
        _e("rect", x=f"{cx-w/2:.1f}", y=f"{cy-h/2:.1f}", width=f"{w:.1f}", height=f"{h:.1f}",
           rx="2", fill="#1f2937", stroke="#6b7280", stroke_width="1"),
    ]


# ---------------------------------------------------------------------------
# Button dispatcher (keycap vs rocker vs power)
# ---------------------------------------------------------------------------

def _draw_button(name: str, cx: float, cy: float, r: float, col_idx: int) -> list[str]:
    nl = (name or "").lower()
    if "power" in nl or "on/off" in nl:
        return _power_button(cx, cy, max(r, 6))
    if "volume" in nl or "vol" in nl:
        rw = max(r * 1.6, 10)
        return _volume_rocker(cx - rw / 2, cy - r / 2, rw, max(r, 6))
    if "mic" in nl or "microphone" in nl:
        return _microphone_hole(cx, cy, max(r, 3))
    if "led" in nl or "light" in nl:
        return _led(cx, cy, max(r * 0.7, 2.5))
    return _button_keycap(cx, cy, r, _btn_col(col_idx), name[:6] if r >= 8 else "")


# ---------------------------------------------------------------------------
# Category-specific extras
# ---------------------------------------------------------------------------

def _category_extras(category: str, ox: float, oy: float,
                     sw: float, sh: float, scale: float) -> list[str]:
    """Add visual elements that make the product category immediately recognisable."""
    out = []
    if category == "walkie_talkie":
        # Antenna at top-right
        out.extend(_antenna(ox + sw - 6, oy, sh * 0.28))
        # Belt clip hint at bottom right
        out.append(_e("rect", x=f"{ox+sw-4:.1f}", y=f"{oy+sh*0.55:.1f}",
                       width="6", height=f"{sh*0.35:.1f}", rx="2",
                       fill="#4b5563", stroke="#6b7280", stroke_width="0.8"))
    elif category == "voice_changer":
        # Pitch indicator strip at top
        for i in range(5):
            h_bar = 4 + i * 2
            out.append(_e("rect", x=f"{ox+sw*0.1+i*sw*0.16:.1f}", y=f"{oy+sh*0.06-h_bar/2:.1f}",
                           width=f"{sw*0.1:.1f}", height=f"{h_bar:.1f}", rx="1",
                           fill="#a855f7", opacity=f"{0.4+i*0.12:.2f}"))
    elif category == "math_game":
        # Equation in screen area hint
        pass  # screen drawing already covers this
    return out


# ---------------------------------------------------------------------------
# Main SVG generators
# ---------------------------------------------------------------------------

def _svg_front(concept: ProductDesignConcept, product_idea: str = "") -> bytes:
    W = concept.outer_width_mm
    H = concept.outer_height_mm
    category = _detect_category(product_idea)
    c1, c2, stroke_col = _body_color(category)

    scale = min(280 / W, 400 / H)
    sw, sh = W * scale, H * scale
    vw, vh = sw + 80, sh + 80
    ox, oy = 40, 40

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{vh:.0f}" '
        f'viewBox="0 0 {vw:.0f} {vh:.0f}">',
        "<defs>",
        f'  <linearGradient id="bg{concept.pk}" x1="0" y1="0" x2="1" y2="0">',
        f'    <stop offset="0%" stop-color="{c1}"/>',
        f'    <stop offset="60%" stop-color="{c2}"/>',
        f'    <stop offset="100%" stop-color="{c1}"/>',
        "  </linearGradient>",
        '  <linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1">',
        '    <stop offset="0%" stop-color="#ffffff" stop-opacity="0.55"/>',
        '    <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>',
        "  </linearGradient>",
        f'  <filter id="drop{concept.pk}" x="-20%" y="-20%" width="140%" height="140%">',
        f'    <feDropShadow dx="4" dy="7" stdDeviation="10" flood-color="#00000025"/>',
        "  </filter>",
        "</defs>",
        _e("rect", width=f"{vw:.0f}", height=f"{vh:.0f}", fill="#f0f2f7"),
        # Drop shadow
        _e("rect", x=f"{ox+5:.1f}", y=f"{oy+8:.1f}", width=f"{sw:.1f}", height=f"{sh:.1f}",
           rx="14", fill="#00000020"),
        # Body
        _e("rect", x=f"{ox:.1f}", y=f"{oy:.1f}", width=f"{sw:.1f}", height=f"{sh:.1f}",
           rx="12", ry="12", fill=f"url(#bg{concept.pk})",
           stroke=stroke_col, stroke_width="1.5"),
        # Sheen (upper half highlight)
        _e("rect", x=f"{ox+2:.1f}", y=f"{oy+2:.1f}", width=f"{sw-4:.1f}",
           height=f"{sh*0.4:.1f}", rx="10", fill="url(#sheen)"),
    ]

    # Category-specific extras
    lines.extend(_category_extras(category, ox, oy, sw, sh, scale))

    # Screen
    scr = concept.screen_placement or {}
    if scr.get("x_pct"):
        fw = max((scr.get("width_mm") or 30) * scale, 20)
        fh = max((scr.get("height_mm") or 20) * scale, 14)
        sx = ox + scr["x_pct"] * W * scale - fw / 2
        sy = oy + scr["y_pct"] * H * scale - fh / 2
        lines.extend(_screen(sx, sy, fw, fh))

    # Speaker grille
    spk = concept.speaker_placement or {}
    if spk.get("x_pct"):
        gw = max((spk.get("width_mm") or 36) * scale, 24)
        gh = max((spk.get("height_mm") or 14) * scale, 12)
        gx = ox + spk["x_pct"] * W * scale
        gy = oy + spk["y_pct"] * H * scale
        spk_type = (spk.get("type") or "").lower()
        if "round" in spk_type or gh > gw * 0.7:
            r_grille = min(gw, gh) / 2
            lines.extend(_speaker_grille_round(gx, gy, r_grille))
        else:
            lines.extend(_speaker_grille_rect(gx - gw / 2, gy - gh / 2, gw, gh))

    # Ports
    for port in (concept.port_placement or []):
        if not port.get("x_pct"):
            continue
        pw = max((port.get("width_mm") or 9) * scale, 8)
        ph = max((port.get("height_mm") or 3.5) * scale, 4)
        px = ox + port["x_pct"] * W * scale
        py = oy + port["y_pct"] * H * scale
        lines.extend(_draw_port(port.get("name", ""), px, py, pw, ph))

    # Buttons
    for i, btn in enumerate(concept.button_placement or []):
        if not btn.get("x_pct"):
            continue
        r = max((btn.get("diameter_mm") or 10) * scale / 2, 5)
        bx = ox + btn["x_pct"] * W * scale
        by = oy + btn["y_pct"] * H * scale
        lines.extend(_draw_button(btn.get("name", ""), bx, by, r, i))

    # Dimension annotations
    lines += [
        _e("line", x1=f"{ox:.1f}", y1=f"{oy+sh+14:.1f}", x2=f"{ox+sw:.1f}", y2=f"{oy+sh+14:.1f}",
           stroke="#94a3b8", stroke_width="0.8", stroke_dasharray="2,2"),
        _t(f"{W:.0f} mm", x=f"{ox+sw/2:.1f}", y=f"{oy+sh+24:.1f}",
           text_anchor="middle", font_family="system-ui,sans-serif", font_size="9", fill="#94a3b8"),
        _e("line", x1=f"{ox+sw+14:.1f}", y1=f"{oy:.1f}", x2=f"{ox+sw+14:.1f}", y2=f"{oy+sh:.1f}",
           stroke="#94a3b8", stroke_width="0.8", stroke_dasharray="2,2"),
        _t(f"{H:.0f} mm", x=f"{ox+sw+24:.1f}", y=f"{oy+sh/2:.1f}",
           text_anchor="middle", font_family="system-ui,sans-serif", font_size="9", fill="#94a3b8",
           transform=f"rotate(-90 {ox+sw+24:.1f} {oy+sh/2:.1f})"),
        _t("FRONT", x="8", y=f"{vh-8:.0f}",
           font_family="system-ui,sans-serif", font_size="8", fill="#94a3b8", font_weight="600",
           letter_spacing="1.5"),
        "</svg>",
    ]
    return "\n".join(lines).encode()


def _svg_side(concept: ProductDesignConcept, product_idea: str = "") -> bytes:
    D = concept.outer_depth_mm
    H = concept.outer_height_mm
    category = _detect_category(product_idea)
    c1, c2, stroke_col = _body_color(category)

    scale = min(140 / D, 400 / H)
    sw, sh = D * scale, H * scale
    vw, vh = sw + 80, sh + 80
    ox, oy = 40, 40

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{vh:.0f}" '
        f'viewBox="0 0 {vw:.0f} {vh:.0f}">',
        "<defs>",
        f'  <linearGradient id="sg{concept.pk}" x1="0" y1="0" x2="1" y2="0">',
        f'    <stop offset="0%" stop-color="{c1}"/>',
        f'    <stop offset="100%" stop-color="{c2}"/>',
        "  </linearGradient>",
        "</defs>",
        _e("rect", width=f"{vw:.0f}", height=f"{vh:.0f}", fill="#f0f2f7"),
        _e("rect", x=f"{ox+4:.1f}", y=f"{oy+6:.1f}", width=f"{sw:.1f}", height=f"{sh:.1f}",
           rx="12", fill="#00000018"),
        _e("rect", x=f"{ox:.1f}", y=f"{oy:.1f}", width=f"{sw:.1f}", height=f"{sh:.1f}",
           rx="10", fill=f"url(#sg{concept.pk})", stroke=stroke_col, stroke_width="1.5"),
    ]

    # Show ports on appropriate face
    for port in (concept.port_placement or []):
        face = (port.get("face") or "").lower()
        if face not in ("bottom", "top", "side", "left", "right"):
            continue
        if not port.get("x_pct"):
            continue
        pw = max((port.get("width_mm") or 9) * scale * 0.7, 8)
        ph = max((port.get("height_mm") or 3.5) * scale, 4)
        px = ox + sw / 2
        py = oy + port["y_pct"] * H * scale if "y_pct" in port else oy + sh - ph - 4
        lines.extend(_draw_port(port.get("name", ""), px, py, pw, ph))

    # Volume buttons on side
    if any("vol" in (b.get("name") or "").lower() for b in (concept.button_placement or [])):
        bh = max(sh * 0.12, 16)
        lines.extend(_volume_rocker(ox + sw * 0.15, oy + sh * 0.3, sw * 0.7, bh))

    # Walkie talkie antenna on side
    if category == "walkie_talkie":
        lines.extend(_antenna(ox + sw * 0.8, oy, sh * 0.28))

    # Annotations
    lines += [
        _e("line", x1=f"{ox:.1f}", y1=f"{oy+sh+14:.1f}", x2=f"{ox+sw:.1f}", y2=f"{oy+sh+14:.1f}",
           stroke="#94a3b8", stroke_width="0.8", stroke_dasharray="2,2"),
        _t(f"{D:.0f} mm depth", x=f"{ox+sw/2:.1f}", y=f"{oy+sh+24:.1f}",
           text_anchor="middle", font_family="system-ui,sans-serif", font_size="9", fill="#94a3b8"),
        _t("SIDE", x="8", y=f"{vh-8:.0f}",
           font_family="system-ui,sans-serif", font_size="8", fill="#94a3b8", font_weight="600",
           letter_spacing="1.5"),
        "</svg>",
    ]
    return "\n".join(lines).encode()


def _svg_isometric(concept: ProductDesignConcept, product_idea: str = "") -> bytes:
    W = concept.outer_width_mm
    D = concept.outer_depth_mm
    H = concept.outer_height_mm
    category = _detect_category(product_idea)
    c1, c2, stroke_col = _body_color(category)

    scale = min(200 / W, 320 / H)
    sw, sh = W * scale, H * scale
    dep_x = (D * scale) * 0.58
    dep_y = (D * scale) * 0.33
    vw = sw + dep_x + 80
    vh = sh + dep_y + 80
    ox, oy = 40, 40 + dep_y

    c_side = "#c8ccd8"   # right face (darker)
    c_top  = "#dde0ed"   # top face (mid)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{vh:.0f}" '
        f'viewBox="0 0 {vw:.0f} {vh:.0f}">',
        "<defs>",
        f'  <linearGradient id="ig{concept.pk}" x1="0" y1="0" x2="1" y2="0">',
        f'    <stop offset="0%" stop-color="{c1}"/>',
        f'    <stop offset="100%" stop-color="{c2}"/>',
        "  </linearGradient>",
        "</defs>",
        _e("rect", width=f"{vw:.0f}", height=f"{vh:.0f}", fill="#f0f2f7"),
        # Right face
        f'<polygon points="{ox+sw:.1f},{oy:.1f} {ox+sw+dep_x:.1f},{oy-dep_y:.1f} '
        f'{ox+sw+dep_x:.1f},{oy+sh-dep_y:.1f} {ox+sw:.1f},{oy+sh:.1f}" '
        f'fill="{c_side}" stroke="{stroke_col}" stroke-width="1.2"/>',
        # Top face
        f'<polygon points="{ox:.1f},{oy:.1f} {ox+sw:.1f},{oy:.1f} '
        f'{ox+sw+dep_x:.1f},{oy-dep_y:.1f} {ox+dep_x:.1f},{oy-dep_y:.1f}" '
        f'fill="{c_top}" stroke="{stroke_col}" stroke-width="1.2"/>',
        # Front face
        _e("rect", x=f"{ox:.1f}", y=f"{oy:.1f}", width=f"{sw:.1f}", height=f"{sh:.1f}",
           rx="4", fill=f"url(#ig{concept.pk})", stroke=stroke_col, stroke_width="1.5"),
    ]

    # Front-face features
    scr = concept.screen_placement or {}
    if scr.get("x_pct"):
        fw = max((scr.get("width_mm") or 30) * scale, 18)
        fh = max((scr.get("height_mm") or 20) * scale, 12)
        sx = ox + scr["x_pct"] * W * scale - fw / 2
        sy = oy + scr["y_pct"] * H * scale - fh / 2
        lines.extend(_screen(sx, sy, fw, fh))

    spk = concept.speaker_placement or {}
    if spk.get("x_pct"):
        gw = max((spk.get("width_mm") or 36) * scale, 22)
        gh = max((spk.get("height_mm") or 14) * scale, 10)
        gx = ox + spk["x_pct"] * W * scale
        gy = oy + spk["y_pct"] * H * scale
        spk_type = (spk.get("type") or "").lower()
        if "round" in spk_type:
            lines.extend(_speaker_grille_round(gx, gy, min(gw, gh) / 2))
        else:
            lines.extend(_speaker_grille_rect(gx - gw / 2, gy - gh / 2, gw, gh))

    for i, btn in enumerate(concept.button_placement or []):
        if not btn.get("x_pct"):
            continue
        r = max((btn.get("diameter_mm") or 10) * scale / 2, 4)
        bx = ox + btn["x_pct"] * W * scale
        by = oy + btn["y_pct"] * H * scale
        lines.extend(_draw_button(btn.get("name", ""), bx, by, r, i))

    # Walkie talkie antenna on top face
    if category == "walkie_talkie":
        ax = ox + sw + dep_x - 8
        ay = oy - dep_y
        lines.extend(_antenna(ax, ay, sh * 0.25))

    lines += [
        _t("ISOMETRIC", x="8", y=f"{vh-8:.0f}",
           font_family="system-ui,sans-serif", font_size="8", fill="#94a3b8", font_weight="600",
           letter_spacing="1.5"),
        "</svg>",
    ]
    return "\n".join(lines).encode()


def _svg_internal(concept: ProductDesignConcept, layout=None,
                  product_idea: str = "") -> bytes:
    """Internal layout view: PCB, battery, speaker, and component footprints."""
    W = concept.outer_width_mm
    D = concept.outer_depth_mm
    H = concept.outer_height_mm

    scale = min(260 / W, 380 / H)
    sw, sh = W * scale, H * scale
    vw, vh = sw + 80, sh + 80
    ox, oy = 40, 40

    wall = 2.5
    if layout:
        wall = float((layout.internal_clearances or {}).get("min_wall_mm", 2.5))
    iw = (W - wall * 2) * scale
    ih = (H - wall * 2) * scale
    ioxo = ox + wall * scale
    ioyo = oy + wall * scale

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{vh:.0f}" '
        f'viewBox="0 0 {vw:.0f} {vh:.0f}">',
        _e("rect", width=f"{vw:.0f}", height=f"{vh:.0f}", fill="#0a0a10"),
        # Outer shell
        _e("rect", x=f"{ox:.1f}", y=f"{oy:.1f}", width=f"{sw:.1f}", height=f"{sh:.1f}",
           rx="12", fill="none", stroke="#3a3a5c", stroke_width="2", stroke_dasharray="4,3"),
        # Internal cavity
        _e("rect", x=f"{ioxo:.1f}", y=f"{ioyo:.1f}", width=f"{iw:.1f}", height=f"{ih:.1f}",
           rx="8", fill="#0f0f1e", stroke="#252540", stroke_width="1"),
        # Wall label
        _t(f"Wall {wall:.1f}mm", x=f"{ox+2:.1f}", y=f"{oy+sh/2:.1f}",
           font_family="system-ui", font_size="7", fill="#3a3a5c",
           transform=f"rotate(-90 {ox+2:.1f} {oy+sh/2:.1f})"),
    ]

    # Draw component positions from layout if available
    if layout and layout.component_positions:
        comp_colors = {
            "battery": ("#16a34a", "#dcfce7"),
            "mcu": ("#2563eb", "#dbeafe"),
            "speaker": ("#7c3aed", "#ede9fe"),
            "display": ("#0891b2", "#cffafe"),
            "wireless": ("#db2777", "#fce7f3"),
            "charging": ("#d97706", "#fef3c7"),
            "input": ("#dc2626", "#fee2e2"),
            "sensor": ("#059669", "#d1fae5"),
        }
        default_comp_colors = ("#374151", "#d1d5db")

        for cat, pos in layout.component_positions.items():
            cx_mm = float(pos.get("x_mm") or W / 2)
            cy_mm = float(pos.get("y_mm") or H / 2)
            # Map from internal coords to SVG coords
            px = ioxo + cx_mm / (W - wall * 2) * iw
            py = ioyo + cy_mm / (H - wall * 2) * ih

            cat_key = cat.lower().split()[0]
            fill_col, text_col = comp_colors.get(cat_key, default_comp_colors)

            # Draw component block (sized roughly by known typical sizes)
            comp_sizes = {
                "battery": (W * 0.6, H * 0.28),
                "mcu": (W * 0.55, H * 0.2),
                "speaker": (W * 0.5, H * 0.15),
                "display": (W * 0.45, H * 0.18),
            }
            cw_mm, ch_mm = comp_sizes.get(cat_key, (W * 0.4, H * 0.12))
            cw = cw_mm * scale / (W / (W - wall * 2))
            ch = ch_mm * scale / (H / (H - wall * 2))

            bx = px - cw / 2
            by = py - ch / 2

            lines += [
                _e("rect", x=f"{bx:.1f}", y=f"{by:.1f}", width=f"{cw:.1f}", height=f"{ch:.1f}",
                   rx="4", fill=fill_col, opacity="0.25"),
                _e("rect", x=f"{bx:.1f}", y=f"{by:.1f}", width=f"{cw:.1f}", height=f"{ch:.1f}",
                   rx="4", fill="none", stroke=fill_col, stroke_width="1.2"),
                _t(cat.upper(), x=f"{px:.1f}", y=f"{py+3:.1f}",
                   text_anchor="middle", font_family="system-ui,sans-serif",
                   font_size="7.5", fill=fill_col, font_weight="700"),
            ]
    else:
        # No layout data — show representative blocks based on concept placement
        # Battery block (bottom third)
        bby = ioyo + ih * 0.6
        lines += [
            _e("rect", x=f"{ioxo+iw*0.1:.1f}", y=f"{bby:.1f}",
               width=f"{iw*0.8:.1f}", height=f"{ih*0.28:.1f}", rx="4",
               fill="none", stroke="#16a34a", stroke_width="1.2", stroke_dasharray="3,2"),
            _t("BATTERY", x=f"{ioxo+iw/2:.1f}", y=f"{bby+ih*0.14+3:.1f}",
               text_anchor="middle", font_family="system-ui", font_size="7.5",
               fill="#16a34a", font_weight="700"),
        ]
        # PCB block (middle)
        lines += [
            _e("rect", x=f"{ioxo+iw*0.08:.1f}", y=f"{ioyo+ih*0.35:.1f}",
               width=f"{iw*0.84:.1f}", height=f"{ih*0.22:.1f}", rx="4",
               fill="none", stroke="#2563eb", stroke_width="1.2"),
            _t("PCB", x=f"{ioxo+iw/2:.1f}", y=f"{ioyo+ih*0.46+3:.1f}",
               text_anchor="middle", font_family="system-ui", font_size="7.5",
               fill="#2563eb", font_weight="700"),
        ]
        # Speaker (top)
        lines += [
            _e("rect", x=f"{ioxo+iw*0.15:.1f}", y=f"{ioyo+ih*0.05:.1f}",
               width=f"{iw*0.7:.1f}", height=f"{ih*0.26:.1f}", rx="4",
               fill="none", stroke="#7c3aed", stroke_width="1.2"),
            _t("SPEAKER", x=f"{ioxo+iw/2:.1f}", y=f"{ioyo+ih*0.18+3:.1f}",
               text_anchor="middle", font_family="system-ui", font_size="7.5",
               fill="#7c3aed", font_weight="700"),
        ]

    lines += [
        # Grid lines
        _e("line", x1=f"{ox:.1f}", y1=f"{oy+sh+14:.1f}", x2=f"{ox+sw:.1f}", y2=f"{oy+sh+14:.1f}",
           stroke="#252540", stroke_width="0.8"),
        _t(f"{W:.0f} mm", x=f"{ox+sw/2:.1f}", y=f"{oy+sh+24:.1f}",
           text_anchor="middle", font_family="system-ui", font_size="9", fill="#52528a"),
        _t("INTERNAL LAYOUT", x="8", y=f"{vh-8:.0f}",
           font_family="system-ui", font_size="8", fill="#52528a", font_weight="600",
           letter_spacing="1"),
        "</svg>",
    ]
    return "\n".join(lines).encode()


# ---------------------------------------------------------------------------
# OpenAI DALL-E 3 (optional)
# ---------------------------------------------------------------------------

def _openai_render(concept: ProductDesignConcept, layout, view_type: str,
                   product_idea: str) -> tuple[bytes, str, str]:
    import base64
    from openai import OpenAI

    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY", ""))
    W = concept.outer_width_mm
    H = concept.outer_height_mm
    D = concept.outer_depth_mm
    category = _detect_category(product_idea)

    category_style = {
        "voice_changer": "children's voice-changer toy, playful, colorful",
        "walkie_talkie": "two-way radio communicator, rugged, tactical",
        "math_game":     "educational math learning device, friendly, bright",
        "microphone":    "handheld toy microphone, shiny, colorful",
        "handheld_game": "handheld gaming device, modern, ergonomic",
        "handheld":      "handheld consumer electronic device, clean, modern",
    }.get(category, "consumer electronics product")

    view_desc = {
        "front": "straight-on front face view",
        "side": "right-side profile view",
        "isometric": "three-quarter isometric view from upper-right",
        "internal": "exploded internal component view, transparent shell",
    }.get(view_type, "front view")

    prompt = (
        f"Professional industrial product design concept render, {view_desc}. "
        f"Product: {category_style}. "
        f"Name: {concept.name}. Style: {concept.style}. "
        f"Dimensions: {W:.0f}mm wide × {D:.0f}mm deep × {H:.0f}mm tall. "
        f"Front face: {(concept.front_layout or '')[:180]}. "
        f"White studio background, product photography lighting, photorealistic, "
        f"no text labels, no background clutter. "
        f"Sony/Leapfrog/Hasbro product reveal quality render."
    )

    resp = client.images.generate(
        model="dall-e-3",
        prompt=prompt[:1000],
        size="1024x1024",
        quality="standard",
        n=1,
        response_format="b64_json",
    )
    img = base64.b64decode(resp.data[0].b64_json)
    return img, "png", prompt


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_renders(concept: ProductDesignConcept, layout=None,
                     product_idea: str = "") -> list[ProductRender]:
    """Generate front/side/isometric/internal renders. Returns ProductRender list."""
    use_openai = (
        os.environ.get("RENDER_PROVIDER", "mock").lower() == "openai"
        and bool(os.environ.get("OPENAI_API_KEY", ""))
    )

    ProductRender.objects.filter(concept=concept).delete()

    svg_fns = {
        "front":    lambda: _svg_front(concept, product_idea),
        "side":     lambda: _svg_side(concept, product_idea),
        "isometric": lambda: _svg_isometric(concept, product_idea),
        "internal": lambda: _svg_internal(concept, layout, product_idea),
    }

    VIEW_ORDER = ["front", "side", "isometric", "internal"]
    renders = []

    for vt in VIEW_ORDER:
        try:
            if use_openai and vt != "internal":
                img, fmt, prompt = _openai_render(concept, layout, vt, product_idea)
            else:
                img = svg_fns[vt]()
                fmt = "svg+xml"
                prompt = f"(concept sketch — {vt} view)"
        except Exception as exc:
            img = svg_fns[vt]()
            fmt = "svg+xml"
            prompt = f"(fallback sketch — {exc})"

        r = ProductRender.objects.create(
            concept=concept,
            view_type=vt,
            image_data=img,
            image_format=fmt,
            prompt_used=prompt,
        )
        renders.append(r)

    return renders
