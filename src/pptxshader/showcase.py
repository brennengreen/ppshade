"""3D Card Showcase compositor.

Renders perspective-warped cards with grounded reflections using Pillow.
Each card is composited as a separate PNG (card + reflection + glow).
"""

from __future__ import annotations

import io
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter, ImageEnhance


@dataclass
class CardConfig:
    """Configuration for a single showcase card."""
    image_path: str
    y_rotation: float = 0.0      # degrees, negative = turned left, positive = turned right
    x_offset: float = 0.0        # horizontal offset from computed position (px)
    y_offset: float = 0.0        # vertical offset (px, positive = down)
    scale: float = 1.0           # size multiplier
    z_order: int = 0


@dataclass
class ShowcaseConfig:
    """Configuration for the full card showcase scene."""
    # Canvas
    width: int = 1920
    height: int = 1080

    # Card layout
    card_width: int = 280
    card_height: int = 380
    card_spacing: int = 40
    card_y: float = 0.28          # vertical position as fraction of height
    card_corner_radius: int = 16
    perspective_strength: float = 0.12  # how much perspective warp (0=none, 0.3=strong)
    auto_fan: bool = True         # auto-rotate cards in a fan pattern

    # Reflection
    refl_enabled: bool = True
    refl_opacity: float = 0.30
    refl_height_ratio: float = 0.5  # how much of card height the reflection covers
    refl_blur: float = 2.0
    refl_distance: int = 4        # gap between card and reflection
    refl_vertical_compress: float = 0.92  # slight vertical squish
    refl_roughness: float = 0.4   # noise displacement strength (0=mirror, 1=rough)
    refl_fade_power: float = 1.8  # fade exponent (higher = faster fade)

    # Glow / floor
    glow_enabled: bool = True
    glow_color: tuple[int, int, int] = (107, 203, 119)
    glow_radius: int = 60
    glow_opacity: float = 0.15
    floor_color: tuple[int, int, int] = (8, 12, 8)
    floor_opacity: float = 0.6
    floor_height_ratio: float = 0.45

    # Background
    bg_color: tuple[int, int, int] = (8, 8, 14)

    # Seed for deterministic noise
    seed: int = 42


def _round_corners(img: Image.Image, radius: int) -> Image.Image:
    """Apply rounded corners to an RGBA image."""
    if radius <= 0:
        return img
    mask = Image.new("L", img.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), img.size], radius, fill=255)
    out = img.copy()
    out.putalpha(mask)
    return out


def _perspective_warp(img: Image.Image, angle_deg: float, strength: float) -> Image.Image:
    """Apply perspective warp to simulate Y-axis rotation.

    Positive angle = right side comes forward (right edge taller).
    Negative angle = left side comes forward (left edge taller).
    """
    if abs(angle_deg) < 0.3 and strength < 0.01:
        return img

    w, h = img.size
    # How much to pinch one side vs expand the other
    # Strength of 0.25 with 10 degrees should be very visible
    factor = math.sin(math.radians(angle_deg)) * strength

    # Padding for the warped image
    pad_x = int(w * 0.15) + 10
    pad_y = int(h * 0.1) + 10
    out_w = w + pad_x * 2
    out_h = h + pad_y * 2

    # Source corners (the original image rect, centered in output)
    sx, sy = pad_x, pad_y

    # Destination quad: pinch one side vertically
    # factor > 0: right side forward = left pinches in, right stays
    # factor < 0: left side forward = right pinches in, left stays
    pinch = abs(factor) * h * 0.35  # how many pixels to pinch
    shift = factor * w * 0.06       # horizontal skew

    if factor > 0:
        # Left side pinches (farther away)
        tl = (sx + shift + pinch * 0.3, sy + pinch)
        bl = (sx + shift - pinch * 0.1, sy + h - pinch)
        tr = (sx + w + shift, sy)
        br = (sx + w + shift, sy + h)
    else:
        # Right side pinches (farther away)
        pinch = abs(pinch)
        tl = (sx + shift, sy)
        bl = (sx + shift, sy + h)
        tr = (sx + w + shift - pinch * 0.3, sy + pinch)
        br = (sx + w + shift + pinch * 0.1, sy + h - pinch)

    # Compute perspective coefficients
    src_quad = [
        (sx, sy), (sx + w, sy), (sx + w, sy + h), (sx, sy + h)
    ]
    dst_quad = [tl, tr, br, bl]

    coeffs = _find_perspective_coeffs(dst_quad, src_quad)

    # Render at 2x then downscale for anti-aliasing
    scale = 2
    img_big = img.resize((w * scale, h * scale), Image.LANCZOS)
    src_q2 = [(x * scale, y * scale) for x, y in src_quad]
    dst_q2 = [(x * scale, y * scale) for x, y in dst_quad]
    coeffs2 = _find_perspective_coeffs(dst_q2, src_q2)

    warped = img_big.transform(
        (out_w * scale, out_h * scale),
        Image.PERSPECTIVE,
        coeffs2,
        Image.BICUBIC,
    )
    result = warped.resize((out_w, out_h), Image.LANCZOS)
    return result


def _find_perspective_coeffs(src_pts, dst_pts):
    """Compute perspective transform coefficients from 4 point pairs."""
    import numpy as np

    A = []
    B = []
    for (sx, sy), (dx, dy) in zip(src_pts, dst_pts):
        A.append([sx, sy, 1, 0, 0, 0, -dx * sx, -dx * sy])
        A.append([0, 0, 0, sx, sy, 1, -dy * sx, -dy * sy])
        B.append(dx)
        B.append(dy)

    A = np.array(A, dtype=float)
    B = np.array(B, dtype=float)
    coeffs = np.linalg.solve(A, B)
    return tuple(coeffs.flatten())


def _make_reflection(
    card_img: Image.Image,
    cfg: ShowcaseConfig,
    rng: random.Random,
) -> Image.Image:
    """Create a grounded reflection of the card image."""
    w, h = card_img.size
    refl_h = int(h * cfg.refl_height_ratio)

    # 1. Flip vertically
    flipped = card_img.transpose(Image.FLIP_TOP_BOTTOM)

    # 2. Crop to reflection height (take top portion of flipped = bottom of original)
    flipped = flipped.crop((0, 0, w, refl_h))

    # 3. Vertical compress
    if cfg.refl_vertical_compress < 1.0:
        compressed_h = int(refl_h * cfg.refl_vertical_compress)
        flipped = flipped.resize((w, compressed_h), Image.LANCZOS)
        # Pad back to original reflection height
        padded = Image.new("RGBA", (w, refl_h), (0, 0, 0, 0))
        padded.paste(flipped, (0, 0))
        flipped = padded

    # 4. Noise-based displacement (roughness)
    if cfg.refl_roughness > 0:
        pixels = flipped.load()
        displaced = Image.new("RGBA", (w, refl_h), (0, 0, 0, 0))
        d_pixels = displaced.load()

        for y in range(refl_h):
            depth_factor = y / max(refl_h, 1)
            disp_amount = cfg.refl_roughness * depth_factor * 6
            for x in range(w):
                # Noise displacement
                dx = int(rng.gauss(0, disp_amount * 0.5))
                dy = int(rng.gauss(0, disp_amount * 0.3))
                sx = min(max(x + dx, 0), w - 1)
                sy = min(max(y + dy, 0), refl_h - 1)
                d_pixels[x, y] = pixels[sx, sy]

        flipped = displaced

    # 5. Progressive blur (more blur further from card)
    if cfg.refl_blur > 0:
        # Apply base blur
        flipped = flipped.filter(ImageFilter.GaussianBlur(cfg.refl_blur))
        # Extra blur on bottom half
        bottom = flipped.crop((0, refl_h // 2, w, refl_h))
        bottom = bottom.filter(ImageFilter.GaussianBlur(cfg.refl_blur * 2))
        flipped.paste(bottom, (0, refl_h // 2))

    # 6. Desaturate slightly
    enhancer = ImageEnhance.Color(flipped)
    flipped = enhancer.enhance(0.7)

    # 7. Fade with power curve
    alpha = flipped.split()[3]
    alpha_data = list(alpha.getdata())
    new_alpha = []
    for i, a in enumerate(alpha_data):
        y = i // w
        t = y / max(refl_h, 1)
        fade = (1.0 - t) ** cfg.refl_fade_power
        new_alpha.append(int(a * fade * cfg.refl_opacity))
    alpha.putdata(new_alpha)
    flipped.putalpha(alpha)

    return flipped


def _make_glow(card_w: int, card_h: int, cfg: ShowcaseConfig) -> Image.Image:
    """Create an ambient glow pool under a card."""
    glow_w = card_w + cfg.glow_radius * 4
    glow_h = cfg.glow_radius * 4
    glow = Image.new("RGBA", (glow_w, glow_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(glow)

    cx, cy = glow_w // 2, glow_h // 3
    rx = card_w // 2 + cfg.glow_radius
    ry = cfg.glow_radius
    gc = cfg.glow_color
    alpha = int(cfg.glow_opacity * 255)

    # Draw multiple ellipses for a richer glow
    for i in range(5):
        spread = i * cfg.glow_radius * 0.3
        a = max(1, alpha // (i + 1))
        draw.ellipse(
            [cx - rx - spread, cy - ry - spread * 0.3,
             cx + rx + spread, cy + ry + spread * 0.3],
            fill=(*gc, a),
        )

    glow = glow.filter(ImageFilter.GaussianBlur(cfg.glow_radius))
    return glow


def render_card_composite(
    image_path: str,
    card_cfg: CardConfig,
    scene_cfg: ShowcaseConfig,
) -> Image.Image:
    """Render a single card with perspective, reflection, and glow.

    Returns an RGBA image containing the card + its effects.
    """
    rng = random.Random(scene_cfg.seed + hash(image_path))

    # Load and prepare card image
    card = Image.open(image_path).convert("RGBA")
    cw = int(scene_cfg.card_width * card_cfg.scale)
    ch = int(scene_cfg.card_height * card_cfg.scale)
    card = card.resize((cw, ch), Image.LANCZOS)
    card = _round_corners(card, scene_cfg.card_corner_radius)

    # Apply perspective warp
    warped = _perspective_warp(card, card_cfg.y_rotation, scene_cfg.perspective_strength)
    ww, wh = warped.size

    # Create reflection from the warped card
    refl_h = int(ch * scene_cfg.refl_height_ratio)
    reflection = None
    if scene_cfg.refl_enabled:
        reflection = _make_reflection(warped, scene_cfg, rng)

    # Create glow
    glow = None
    if scene_cfg.glow_enabled:
        glow = _make_glow(cw, ch, scene_cfg)

    # Composite everything — use wider canvas to fit glow overhang
    glow_pad = scene_cfg.glow_radius * 2 if glow else 0
    comp_w = ww + glow_pad * 2
    refl_h_actual = int(ch * scene_cfg.refl_height_ratio)
    total_h = wh + scene_cfg.refl_distance + (refl_h_actual if reflection else 0) + 20 + glow_pad
    composite = Image.new("RGBA", (comp_w, total_h), (0, 0, 0, 0))

    card_x = glow_pad  # offset card to center in wider canvas

    # Paste glow FIRST (behind everything)
    if glow:
        gw, gh = glow.size
        glow_x = card_x + ww // 2 - gw // 2
        glow_y = wh - gh // 3  # centered at bottom edge of card
        composite.paste(glow, (glow_x, glow_y), glow)

    # Paste card on top
    composite.paste(warped, (card_x, 0), warped)

    # Paste reflection
    if reflection:
        ry = wh + scene_cfg.refl_distance
        rw, rh = reflection.size
        rx = card_x + (ww - rw) // 2
        composite.paste(reflection, (rx, ry), reflection)

    return composite


def render_showcase_scene(
    card_images: list[str],
    cfg: ShowcaseConfig,
    card_configs: Optional[list[CardConfig]] = None,
) -> Image.Image:
    """Render the full showcase scene with all cards.

    Returns a complete RGBA scene image.
    """
    scene = Image.new("RGBA", (cfg.width, cfg.height), (*cfg.bg_color, 255))

    # Draw gradient floor
    if cfg.floor_opacity > 0:
        floor_h = int(cfg.height * cfg.floor_height_ratio)
        floor_top = cfg.height - floor_h
        floor = Image.new("RGBA", (cfg.width, floor_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(floor)
        fc = cfg.floor_color
        for y in range(floor_h):
            t = y / max(floor_h, 1)
            alpha = int(t ** 1.2 * cfg.floor_opacity * 255)
            draw.line([(0, y), (cfg.width, y)], fill=(*fc, alpha))
        scene.paste(floor, (0, floor_top), floor)

    num = len(card_images)
    if num == 0:
        return scene

    # Auto-generate card configs if not provided
    if card_configs is None:
        card_configs = []
        for i in range(num):
            t = (i / max(num - 1, 1)) - 0.5  # -0.5 to 0.5
            angle = t * 12 if cfg.auto_fan else 0  # fan rotation
            y_off = abs(t) * 15  # cards at edges sit slightly lower
            card_configs.append(CardConfig(
                image_path=card_images[i],
                y_rotation=angle,
                y_offset=y_off,
                scale=1.0 - abs(t) * 0.05,  # center card slightly larger
            ))

    # Compute card positions
    total_w = num * cfg.card_width + (num - 1) * cfg.card_spacing
    start_x = (cfg.width - total_w) // 2
    card_y_base = int(cfg.height * cfg.card_y)

    # Render each card composite and place it
    composites = []
    for i, (img_path, cc) in enumerate(zip(card_images, card_configs)):
        cc.image_path = img_path
        comp = render_card_composite(img_path, cc, cfg)
        composites.append((i, cc, comp))

    # Sort by z-order (paint back-to-front)
    composites.sort(key=lambda x: x[1].z_order)

    for i, cc, comp in composites:
        cx = start_x + i * (cfg.card_width + cfg.card_spacing)
        cy = card_y_base + int(cc.y_offset)

        # Center the composite on the card position
        cw, ch = comp.size
        x = cx + cfg.card_width // 2 - cw // 2 + int(cc.x_offset)
        y = cy

        scene.paste(comp, (x, y), comp)

    # Subtle vignette
    vignette = Image.new("RGBA", (cfg.width, cfg.height), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    cx, cy = cfg.width // 2, cfg.height // 2
    max_r = math.sqrt(cx * cx + cy * cy)
    for r_step in range(40):
        t = r_step / 40
        radius = max_r * (0.6 + t * 0.4)
        alpha = int(t * t * 80)
        vdraw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=(0, 0, 0, alpha), width=int(max_r * 0.025),
        )
    vignette = vignette.filter(ImageFilter.GaussianBlur(30))
    scene = Image.alpha_composite(scene, vignette)

    return scene
