"""Product concept render generation (Design V2 — Step 3).

Calls OpenAI DALL-E 3 to generate front/side/isometric renders of a
design concept. Falls back to detailed SVG concept sketches when
RENDER_PROVIDER != "openai" or when the API key is not configured.

Images are stored as binary in the ProductRender model so they survive
Railway container restarts (no filesystem dependency).
"""

from __future__ import annotations

import os

from .models import ProductDesignConcept, ProductRender


# ---------------------------------------------------------------------------
# Mock SVG renders (detailed product concept sketch)
# ---------------------------------------------------------------------------

def _btn_color(i: int) -> str:
    palette = ["#ef4444", "#3b82f6", "#22c55e", "#f59e0b", "#a855f7", "#06b6d4", "#ec4899"]
    return palette[i % len(palette)]


def _svg_front(concept: ProductDesignConcept) -> bytes:
    W = concept.outer_width_mm
    H = concept.outer_height_mm

    scale = min(280 / W, 380 / H)
    sw, sh = W * scale, H * scale
    vw, vh = sw + 80, sh + 80
    ox, oy = 40, 40

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{vh:.0f}" viewBox="0 0 {vw:.0f} {vh:.0f}">',
        '<defs>',
        '  <filter id="drop" x="-20%" y="-20%" width="140%" height="140%">',
        '    <feDropShadow dx="4" dy="6" stdDeviation="8" flood-color="#00000033"/>',
        '  </filter>',
        '  <linearGradient id="body-grad" x1="0" y1="0" x2="1" y2="0">',
        '    <stop offset="0%" stop-color="#e8eaf0"/>',
        '    <stop offset="50%" stop-color="#f5f6fa"/>',
        '    <stop offset="100%" stop-color="#d8dae4"/>',
        '  </linearGradient>',
        '  <linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1">',
        '    <stop offset="0%" stop-color="#ffffff" stop-opacity="0.6"/>',
        '    <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>',
        '  </linearGradient>',
        '</defs>',
        f'<rect width="{vw:.0f}" height="{vh:.0f}" fill="#f0f2f7"/>',
        # Shadow + body
        f'<rect x="{ox+4:.1f}" y="{oy+6:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="14" fill="#00000022"/>',
        f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="12" fill="url(#body-grad)" filter="url(#drop)"/>',
        # Sheen
        f'<rect x="{ox+2:.1f}" y="{oy+2:.1f}" width="{sw-4:.1f}" height="{sh*0.35:.1f}" rx="10" fill="url(#sheen)"/>',
        # Outline
        f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="12" fill="none" stroke="#a0a8c0" stroke-width="1.5"/>',
    ]

    # Screen
    scr = concept.screen_placement or {}
    if scr.get("x_pct"):
        sw2 = (scr.get("width_mm", 30)) * scale
        sh2 = (scr.get("height_mm", 20)) * scale
        sx = ox + scr["x_pct"] * W * scale - sw2 / 2
        sy = oy + scr["y_pct"] * H * scale - sh2 / 2
        lines += [
            f'<rect x="{sx:.1f}" y="{sy:.1f}" width="{sw2:.1f}" height="{sh2:.1f}" rx="4" fill="#1a1a2e" stroke="#3b4f7a" stroke-width="1.5"/>',
            f'<rect x="{sx+3:.1f}" y="{sy+3:.1f}" width="{sw2-6:.1f}" height="5" rx="2" fill="#3b82f6" opacity="0.35"/>',
        ]

    # Speaker grille
    spk = concept.speaker_placement or {}
    if spk.get("x_pct"):
        gw = max((spk.get("width_mm", 36)) * scale, 24)
        gh = max((spk.get("height_mm", 14)) * scale, 10)
        gx = ox + spk["x_pct"] * W * scale - gw / 2
        gy = oy + spk["y_pct"] * H * scale - gh / 2
        lines.append(f'<rect x="{gx:.1f}" y="{gy:.1f}" width="{gw:.1f}" height="{gh:.1f}" rx="6" fill="#ccd0dc" stroke="#9aa0b8" stroke-width="1"/>'),
        cx, cy = gx + 5, gy + 4
        while cy < gy + gh - 3:
            dx = cx
            while dx < gx + gw - 3:
                lines.append(f'<circle cx="{dx:.1f}" cy="{cy:.1f}" r="1.3" fill="#8890aa"/>')
                dx += 4.5
            cy += 4.5

    # Ports
    for port in (concept.port_placement or []):
        if not port.get("x_pct"):
            continue
        pw = max((port.get("width_mm", 9)) * scale, 8)
        ph = max((port.get("height_mm", 3.5)) * scale, 4)
        px = ox + port["x_pct"] * W * scale - pw / 2
        py = oy + port["y_pct"] * H * scale - ph / 2
        lines += [
            f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="2" fill="#9aa0b8" stroke="#6b7280" stroke-width="1"/>',
        ]

    # Buttons
    for i, btn in enumerate(concept.button_placement or []):
        if not btn.get("x_pct"):
            continue
        r = max((btn.get("diameter_mm", 10)) * scale / 2, 5)
        bx = ox + btn["x_pct"] * W * scale
        by = oy + btn["y_pct"] * H * scale
        col = _btn_color(i)
        lines += [
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{r+1:.1f}" fill="#00000022"/>',
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{r:.1f}" fill="{col}"/>',
            f'<circle cx="{bx-r*0.28:.1f}" cy="{by-r*0.28:.1f}" r="{r*0.38:.1f}" fill="#ffffff" opacity="0.35"/>',
        ]
        label = (btn.get("name") or "")[:10]
        if label:
            lines.append(
                f'<text x="{bx:.1f}" y="{by+r+10:.1f}" text-anchor="middle" '
                f'font-family="system-ui,sans-serif" font-size="8" fill="#555">{label}</text>'
            )

    # Dimension annotation
    lines += [
        f'<line x1="{ox:.1f}" y1="{oy+sh+12:.1f}" x2="{ox+sw:.1f}" y2="{oy+sh+12:.1f}" stroke="#9aa0b8" stroke-width="0.8"/>',
        f'<text x="{ox+sw/2:.1f}" y="{oy+sh+22:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="9" fill="#666">{W:.0f} mm</text>',
        f'<line x1="{ox+sw+12:.1f}" y1="{oy:.1f}" x2="{ox+sw+12:.1f}" y2="{oy+sh:.1f}" stroke="#9aa0b8" stroke-width="0.8"/>',
        f'<text x="{ox+sw+22:.1f}" y="{oy+sh/2:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="9" fill="#666" transform="rotate(-90 {ox+sw+22:.1f} {oy+sh/2:.1f})">{H:.0f} mm</text>',
        # View label
        f'<text x="8" y="{vh-8:.0f}" font-family="system-ui,sans-serif" font-size="8" fill="#aaa" font-weight="600" letter-spacing="1">FRONT VIEW</text>',
        '</svg>',
    ]
    return "\n".join(lines).encode()


def _svg_side(concept: ProductDesignConcept) -> bytes:
    D = concept.outer_depth_mm
    H = concept.outer_height_mm
    scale = min(160 / D, 380 / H)
    sw, sh = D * scale, H * scale
    vw, vh = sw + 80, sh + 80
    ox, oy = 40, 40

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{vh:.0f}" viewBox="0 0 {vw:.0f} {vh:.0f}">',
        '<defs>',
        '  <linearGradient id="side-grad" x1="0" y1="0" x2="1" y2="0">',
        '    <stop offset="0%" stop-color="#d4d8e8"/>',
        '    <stop offset="100%" stop-color="#e8eaf0"/>',
        '  </linearGradient>',
        '</defs>',
        f'<rect width="{vw:.0f}" height="{vh:.0f}" fill="#f0f2f7"/>',
        f'<rect x="{ox+3:.1f}" y="{oy+5:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="12" fill="#00000022"/>',
        f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="10" fill="url(#side-grad)" stroke="#a0a8c0" stroke-width="1.5"/>',
    ]

    # Ports on bottom edge (show as slot)
    for port in (concept.port_placement or []):
        if not port.get("x_pct"):
            continue
        pw = max((port.get("width_mm", 9)) * scale * 0.6, 6)
        ph = max((port.get("height_mm", 3.5)) * scale, 3)
        px = ox + sw / 2 - pw / 2
        py = oy + sh - ph - 2
        lines.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="2" fill="#9aa0b8" stroke="#6b7280" stroke-width="1"/>')

    lines += [
        f'<line x1="{ox:.1f}" y1="{oy+sh+12:.1f}" x2="{ox+sw:.1f}" y2="{oy+sh+12:.1f}" stroke="#9aa0b8" stroke-width="0.8"/>',
        f'<text x="{ox+sw/2:.1f}" y="{oy+sh+22:.1f}" text-anchor="middle" font-family="system-ui,sans-serif" font-size="9" fill="#666">{D:.0f} mm</text>',
        f'<text x="8" y="{vh-8:.0f}" font-family="system-ui,sans-serif" font-size="8" fill="#aaa" font-weight="600" letter-spacing="1">SIDE VIEW</text>',
        '</svg>',
    ]
    return "\n".join(lines).encode()


def _svg_isometric(concept: ProductDesignConcept) -> bytes:
    W = concept.outer_width_mm
    D = concept.outer_depth_mm
    H = concept.outer_height_mm

    # Cabinet-projection isometric
    scale = min(220 / W, 300 / H)
    sw, sh, sd = W * scale, H * scale, D * scale * 0.5

    vw = sw + sd + 80
    vh = sh + sd + 80
    ox, oy = 40, 40 + sd

    # Isometric face corners (front-face bottom-left = ox, oy)
    # Front face (rect)
    # Top face (parallelogram slanting up-right)
    # Right face (parallelogram slanting right)
    dep_x = sd * 0.7  # horizontal projection of depth
    dep_y = sd * 0.5  # vertical projection of depth (cabinet)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw:.0f}" height="{vh:.0f}" viewBox="0 0 {vw:.0f} {vh:.0f}">',
        f'<rect width="{vw:.0f}" height="{vh:.0f}" fill="#f0f2f7"/>',
        # Right face (darker)
        f'<polygon points="{ox+sw:.1f},{oy:.1f} {ox+sw+dep_x:.1f},{oy-dep_y:.1f} {ox+sw+dep_x:.1f},{oy+sh-dep_y:.1f} {ox+sw:.1f},{oy+sh:.1f}" fill="#c0c4d8" stroke="#9aa0b8" stroke-width="1.2"/>',
        # Top face (mid tone)
        f'<polygon points="{ox:.1f},{oy:.1f} {ox+sw:.1f},{oy:.1f} {ox+sw+dep_x:.1f},{oy-dep_y:.1f} {ox+dep_x:.1f},{oy-dep_y:.1f}" fill="#dde0ed" stroke="#9aa0b8" stroke-width="1.2"/>',
        # Front face (lightest)
        f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{sw:.1f}" height="{sh:.1f}" rx="4" fill="#e8eaf5" stroke="#a0a8c0" stroke-width="1.5"/>',
    ]

    # Front-face features
    scr = concept.screen_placement or {}
    if scr.get("x_pct"):
        sw2 = (scr.get("width_mm", 30)) * scale
        sh2 = (scr.get("height_mm", 20)) * scale
        sx = ox + scr["x_pct"] * W * scale - sw2 / 2
        sy = oy + scr["y_pct"] * H * scale - sh2 / 2
        lines.append(f'<rect x="{sx:.1f}" y="{sy:.1f}" width="{sw2:.1f}" height="{sh2:.1f}" rx="3" fill="#1a1a2e" stroke="#3b4f7a" stroke-width="1"/>'),

    spk = concept.speaker_placement or {}
    if spk.get("x_pct"):
        gw = max((spk.get("width_mm", 36)) * scale, 24)
        gh = max((spk.get("height_mm", 14)) * scale, 10)
        gx = ox + spk["x_pct"] * W * scale - gw / 2
        gy = oy + spk["y_pct"] * H * scale - gh / 2
        lines.append(f'<rect x="{gx:.1f}" y="{gy:.1f}" width="{gw:.1f}" height="{gh:.1f}" rx="5" fill="#ccd0dc" stroke="#9aa0b8" stroke-width="0.8"/>')
        cdx, cdy = gx + 5, gy + 4
        while cdy < gy + gh - 3:
            ddx = cdx
            while ddx < gx + gw - 3:
                lines.append(f'<circle cx="{ddx:.1f}" cy="{cdy:.1f}" r="1.2" fill="#8890aa"/>')
                ddx += 4
            cdy += 4

    for i, btn in enumerate(concept.button_placement or []):
        if not btn.get("x_pct"):
            continue
        r = max((btn.get("diameter_mm", 10)) * scale / 2, 4)
        bx = ox + btn["x_pct"] * W * scale
        by = oy + btn["y_pct"] * H * scale
        col = _btn_color(i)
        lines += [
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{r:.1f}" fill="{col}" opacity="0.9"/>',
            f'<circle cx="{bx-r*0.25:.1f}" cy="{by-r*0.25:.1f}" r="{r*0.35:.1f}" fill="#fff" opacity="0.3"/>',
        ]

    lines += [
        f'<text x="8" y="{vh-8:.0f}" font-family="system-ui,sans-serif" font-size="8" fill="#aaa" font-weight="600" letter-spacing="1">ISOMETRIC VIEW</text>',
        '</svg>',
    ]
    return "\n".join(lines).encode()


# ---------------------------------------------------------------------------
# OpenAI render (optional)
# ---------------------------------------------------------------------------

def _openai_render(concept: ProductDesignConcept, layout, view_type: str) -> bytes:
    import base64
    from openai import OpenAI

    key = os.environ.get("OPENAI_API_KEY", "")
    client = OpenAI(api_key=key)

    W = concept.outer_width_mm
    H = concept.outer_height_mm
    D = concept.outer_depth_mm

    view_desc = {
        "front": "straight-on front face",
        "side": "right-side profile",
        "isometric": "three-quarter isometric from upper-right",
    }.get(view_type, "front view")

    prompt = (
        f"Industrial product design concept render, {view_desc} view. "
        f"Product: {concept.name}. Form factor: {concept.style}. "
        f"Dimensions {W:.0f}mm wide × {D:.0f}mm deep × {H:.0f}mm tall. "
        f"Front face: {(concept.front_layout or '')[:200]}. "
        f"Clean white studio background, soft product photography lighting, "
        f"photorealistic consumer electronics, no text labels, no background objects. "
        f"Style: Sony/Apple product reveal render quality."
    )

    resp = client.images.generate(
        model="dall-e-3",
        prompt=prompt[:1000],
        size="1024x1024",
        quality="standard",
        n=1,
        response_format="b64_json",
    )
    return base64.b64decode(resp.data[0].b64_json), "png", prompt


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_renders(concept: ProductDesignConcept, layout=None) -> list[ProductRender]:
    """Generate front, side, isometric renders. Returns list of ProductRender objects."""
    use_openai = (
        os.environ.get("RENDER_PROVIDER", "mock").lower() == "openai"
        and os.environ.get("OPENAI_API_KEY", "")
    )

    # Delete old renders for this concept
    ProductRender.objects.filter(concept=concept).delete()

    renders = []
    generators = {
        ProductRender.VIEW_FRONT: _svg_front,
        ProductRender.VIEW_SIDE: _svg_side,
        ProductRender.VIEW_ISOMETRIC: _svg_isometric,
    }

    for view_type in (ProductRender.VIEW_FRONT, ProductRender.VIEW_SIDE, ProductRender.VIEW_ISOMETRIC):
        try:
            if use_openai:
                image_bytes, fmt, prompt = _openai_render(concept, layout, view_type)
            else:
                image_bytes = generators[view_type](concept)
                fmt = "svg+xml"
                prompt = "(concept sketch — set RENDER_PROVIDER=openai for AI renders)"
        except Exception as exc:
            image_bytes = generators[view_type](concept)
            fmt = "svg+xml"
            prompt = f"(fallback sketch — render failed: {exc})"

        r = ProductRender.objects.create(
            concept=concept,
            view_type=view_type,
            image_data=image_bytes,
            image_format=fmt,
            prompt_used=prompt,
        )
        renders.append(r)

    return renders
