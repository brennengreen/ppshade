"""FX engine: applies visual effects to existing PowerPoint shapes.

Supports:
  - reflection: mirrored fade below shapes (native OOXML effect)
  - glow: soft colored halo around shapes
  - gradient_floor: dark gradient backdrop at bottom of slide
  - shadow: drop shadow behind shapes
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.util import Emu, Pt

# OOXML namespaces
NSMAP = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}


def _ns(prefix: str, tag: str) -> str:
    return f"{{{NSMAP[prefix]}}}{tag}"


# ---------------------------------------------------------------------------
# Effect configs
# ---------------------------------------------------------------------------

@dataclass
class ReflectionConfig:
    """Native PowerPoint reflection effect."""
    enabled: bool = True
    blur_radius_pt: float = 0.5      # blur amount in points
    start_opacity: float = 0.4       # opacity at reflection top (0-1)
    end_opacity: float = 0.0         # opacity at reflection bottom
    end_position: float = 0.55       # how far down the reflection extends (0-1)
    distance_pt: float = 2.0         # gap between shape and reflection
    direction: int = 5400000         # 90 degrees downward (in 60000ths of degree)
    scale_y: int = -100000           # -100% = full mirror


@dataclass
class GlowConfig:
    """Native PowerPoint glow effect."""
    enabled: bool = True
    radius_pt: float = 8.0           # glow radius in points
    color: tuple[int, int, int] = (68, 114, 196)  # RGB
    opacity: float = 0.6             # glow opacity (0-1)


@dataclass
class GradientFloorConfig:
    """Adds a gradient rectangle at the bottom of each slide."""
    enabled: bool = True
    height_ratio: float = 0.15       # fraction of slide height
    color: tuple[int, int, int] = (0, 0, 0)  # floor color RGB
    start_opacity: float = 0.8       # opacity at bottom
    end_opacity: float = 0.0         # opacity at top (transparent)


@dataclass
class ShadowConfig:
    """Native PowerPoint drop shadow."""
    enabled: bool = True
    blur_pt: float = 6.0
    distance_pt: float = 3.0
    direction: int = 2700000         # 45 degrees
    color: tuple[int, int, int] = (0, 0, 0)
    opacity: float = 0.5


@dataclass
class FXConfig:
    """Full FX configuration."""
    reflection: ReflectionConfig = field(default_factory=ReflectionConfig)
    glow: GlowConfig = field(default_factory=GlowConfig)
    gradient_floor: GradientFloorConfig = field(default_factory=GradientFloorConfig)
    shadow: ShadowConfig = field(default_factory=ShadowConfig)
    # Which slides to affect (None = all)
    slides: list[int] | None = None


# ---------------------------------------------------------------------------
# Effect application
# ---------------------------------------------------------------------------

def _emu(pt: float) -> int:
    """Convert points to EMUs."""
    return int(pt * 12700)


def _pct(val: float) -> str:
    """Convert 0-1 float to OOXML percentage (0-100000)."""
    return str(int(val * 100000))


def _find_or_create(parent: etree._Element, tag: str) -> etree._Element:
    """Find a child element by tag, or create it if missing."""
    el = parent.find(tag)
    if el is None:
        el = etree.SubElement(parent, tag)
    return el


def _get_spPr(shape_element: etree._Element) -> etree._Element | None:
    """Get the <a:spPr> or <p:spPr> shape properties element."""
    # Try common locations
    for tag in [_ns("p", "spPr"), _ns("a", "spPr")]:
        spPr = shape_element.find(f".//{tag}")
        if spPr is not None:
            return spPr

    # For picture shapes: p:pic/p:spPr
    for child in shape_element:
        tag = etree.QName(child).localname
        if tag == "spPr":
            return child

    return None


def _get_shape_elements(slide) -> list[etree._Element]:
    """Get all shape elements from a slide's spTree."""
    spTree = slide._element.find(f".//{_ns('p', 'spTree')}")
    if spTree is None:
        return []

    shapes = []
    for child in spTree:
        local = etree.QName(child).localname
        if local in ("sp", "pic", "grpSp", "cxnSp"):
            shapes.append(child)
    return shapes


def apply_reflection(shape_el: etree._Element, cfg: ReflectionConfig) -> None:
    """Apply a native OOXML reflection effect to a shape."""
    spPr = _get_spPr(shape_el)
    if spPr is None:
        return

    effectLst = _find_or_create(spPr, _ns("a", "effectLst"))

    # Remove existing reflection
    for old in effectLst.findall(_ns("a", "reflection")):
        effectLst.remove(old)

    refl = etree.SubElement(effectLst, _ns("a", "reflection"))
    refl.set("blurRad", str(_emu(cfg.blur_radius_pt)))
    refl.set("stA", _pct(cfg.start_opacity))
    refl.set("endA", _pct(cfg.end_opacity))
    refl.set("endPos", _pct(cfg.end_position))
    refl.set("dist", str(_emu(cfg.distance_pt)))
    refl.set("dir", str(cfg.direction))
    refl.set("sy", str(cfg.scale_y))
    refl.set("algn", "bl")
    refl.set("rotWithShape", "0")


def apply_glow(shape_el: etree._Element, cfg: GlowConfig) -> None:
    """Apply a native OOXML glow effect to a shape."""
    spPr = _get_spPr(shape_el)
    if spPr is None:
        return

    effectLst = _find_or_create(spPr, _ns("a", "effectLst"))

    # Remove existing glow
    for old in effectLst.findall(_ns("a", "glow")):
        effectLst.remove(old)

    glow = etree.SubElement(effectLst, _ns("a", "glow"))
    glow.set("rad", str(_emu(cfg.radius_pt)))

    srgb = etree.SubElement(glow, _ns("a", "srgbClr"))
    srgb.set("val", f"{cfg.color[0]:02X}{cfg.color[1]:02X}{cfg.color[2]:02X}")
    alpha = etree.SubElement(srgb, _ns("a", "alpha"))
    alpha.set("val", _pct(cfg.opacity))


def apply_shadow(shape_el: etree._Element, cfg: ShadowConfig) -> None:
    """Apply a native OOXML outer shadow to a shape."""
    spPr = _get_spPr(shape_el)
    if spPr is None:
        return

    effectLst = _find_or_create(spPr, _ns("a", "effectLst"))

    # Remove existing outer shadow
    for old in effectLst.findall(_ns("a", "outerShdw")):
        effectLst.remove(old)

    shdw = etree.SubElement(effectLst, _ns("a", "outerShdw"))
    shdw.set("blurRad", str(_emu(cfg.blur_pt)))
    shdw.set("dist", str(_emu(cfg.distance_pt)))
    shdw.set("dir", str(cfg.direction))
    shdw.set("rotWithShape", "0")

    srgb = etree.SubElement(shdw, _ns("a", "srgbClr"))
    srgb.set("val", f"{cfg.color[0]:02X}{cfg.color[1]:02X}{cfg.color[2]:02X}")
    alpha = etree.SubElement(srgb, _ns("a", "alpha"))
    alpha.set("val", _pct(cfg.opacity))


def apply_gradient_floor(slide, prs: Presentation, cfg: GradientFloorConfig) -> None:
    """Add a gradient floor rectangle at the bottom of the slide."""
    slide_w = prs.slide_width
    slide_h = prs.slide_height
    floor_h = int(slide_h * cfg.height_ratio)
    floor_top = slide_h - floor_h

    spTree = slide._element.find(f".//{_ns('p', 'spTree')}")
    if spTree is None:
        return

    # Build the shape XML manually for gradient control
    sp = etree.SubElement(spTree, _ns("p", "sp"))

    # Non-visual properties
    nvSpPr = etree.SubElement(sp, _ns("p", "nvSpPr"))
    cNvPr = etree.SubElement(nvSpPr, _ns("p", "cNvPr"))
    cNvPr.set("id", "0")
    cNvPr.set("name", "GradientFloor")
    cNvSpPr = etree.SubElement(nvSpPr, _ns("p", "cNvSpPr"))
    nvPr = etree.SubElement(nvSpPr, _ns("p", "nvPr"))

    # Shape properties
    spPr = etree.SubElement(sp, _ns("p", "spPr"))

    # Transform (position + size)
    xfrm = etree.SubElement(spPr, _ns("a", "xfrm"))
    off = etree.SubElement(xfrm, _ns("a", "off"))
    off.set("x", "0")
    off.set("y", str(floor_top))
    ext = etree.SubElement(xfrm, _ns("a", "ext"))
    ext.set("cx", str(slide_w))
    ext.set("cy", str(floor_h))

    # Preset rectangle geometry
    prstGeom = etree.SubElement(spPr, _ns("a", "prstGeom"))
    prstGeom.set("prst", "rect")
    etree.SubElement(prstGeom, _ns("a", "avLst"))

    # Gradient fill (top transparent → bottom opaque)
    gradFill = etree.SubElement(spPr, _ns("a", "gradFill"))
    gsLst = etree.SubElement(gradFill, _ns("a", "gsLst"))

    # Stop 1: transparent at top
    gs0 = etree.SubElement(gsLst, _ns("a", "gs"))
    gs0.set("pos", "0")
    srgb0 = etree.SubElement(gs0, _ns("a", "srgbClr"))
    srgb0.set("val", f"{cfg.color[0]:02X}{cfg.color[1]:02X}{cfg.color[2]:02X}")
    alpha0 = etree.SubElement(srgb0, _ns("a", "alpha"))
    alpha0.set("val", _pct(cfg.end_opacity))

    # Stop 2: opaque at bottom
    gs1 = etree.SubElement(gsLst, _ns("a", "gs"))
    gs1.set("pos", "100000")
    srgb1 = etree.SubElement(gs1, _ns("a", "srgbClr"))
    srgb1.set("val", f"{cfg.color[0]:02X}{cfg.color[1]:02X}{cfg.color[2]:02X}")
    alpha1 = etree.SubElement(srgb1, _ns("a", "alpha"))
    alpha1.set("val", _pct(cfg.start_opacity))

    # Linear gradient direction (top to bottom)
    lin = etree.SubElement(gradFill, _ns("a", "lin"))
    lin.set("ang", "5400000")  # 90 degrees = top to bottom
    lin.set("scaled", "1")

    # No outline
    ln = etree.SubElement(spPr, _ns("a", "ln"))
    noFill = etree.SubElement(ln, _ns("a", "noFill"))

    # Move gradient floor behind other shapes (insert at beginning of spTree, after nvGrpSpPr and grpSpPr)
    # Find the right insertion point
    insert_idx = 0
    for i, child in enumerate(spTree):
        local = etree.QName(child).localname
        if local in ("nvGrpSpPr", "grpSpPr"):
            insert_idx = i + 1
    spTree.remove(sp)
    spTree.insert(insert_idx, sp)


# ---------------------------------------------------------------------------
# Main FX pipeline
# ---------------------------------------------------------------------------

def apply_fx(
    input_path: str | Path,
    output_path: str | Path,
    config: FXConfig,
) -> dict:
    """Apply effects to an existing PPTX file.

    Returns a stats dict with counts of what was modified.
    """
    prs = Presentation(str(input_path))
    stats = {"slides": 0, "shapes_modified": 0, "effects_applied": 0}

    for slide_idx, slide in enumerate(prs.slides):
        # Skip if specific slides requested and this isn't one
        if config.slides is not None and (slide_idx + 1) not in config.slides:
            continue

        stats["slides"] += 1
        shape_elements = _get_shape_elements(slide)

        # Apply gradient floor first (goes behind everything)
        if config.gradient_floor.enabled:
            apply_gradient_floor(slide, prs, config.gradient_floor)
            stats["effects_applied"] += 1

        # Apply per-shape effects
        for shape_el in shape_elements:
            modified = False

            if config.reflection.enabled:
                apply_reflection(shape_el, config.reflection)
                stats["effects_applied"] += 1
                modified = True

            if config.glow.enabled:
                apply_glow(shape_el, config.glow)
                stats["effects_applied"] += 1
                modified = True

            if config.shadow.enabled:
                apply_shadow(shape_el, config.shadow)
                stats["effects_applied"] += 1
                modified = True

            if modified:
                stats["shapes_modified"] += 1

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return stats
