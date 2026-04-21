"""Live editor server: web-based shader editor with real-time preview."""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file, send_from_directory
from PIL import Image as PILImage

from ..analyzer import Analyzer
from ..compiler import (
    AddAnimation, Compiler, PlacePixel, PlaceShape, SlideConfig, Vec,
)
from ..errors import PPShaderError
from ..fx import (
    FXConfig, ReflectionConfig, GlowConfig, ShadowConfig,
    GradientFloorConfig, apply_fx,
)
from ..lexer import Lexer
from ..parser import Parser
from ..renderer import Renderer
from ..showcase import ShowcaseConfig, render_showcase_scene

app = Flask(__name__, static_folder="static", static_url_path="/static")

# Card images directory
CARDS_DIR = Path(__file__).parent.parent.parent.parent / "examples" / "cards"

# Store the default shader
DEFAULT_SHADER = """\
// Try editing this shader!
@pixel(grid: 50x40)
shader gradient {
    uniform float time;

    vec4 main(vec2 uv) {
        float r = uv.x;
        float g = uv.y;
        float b = sin(time * 3.14) * 0.5 + 0.5;
        return vec4(r, g, b, 1.0);
    }
}
"""


def _compile_source(source: str, uniforms: dict | None = None) -> list:
    """Compile shader source to render ops."""
    tokens = Lexer(source, "<editor>").tokenize()
    ast = Parser(tokens).parse()
    Analyzer().analyze(ast)
    return Compiler().compile(ast, uniforms)


def _ops_to_json(ops: list) -> dict:
    """Convert render ops to a JSON-serializable dict."""
    pixels = []
    shapes = []
    animations = []
    config = {"width": 960, "height": 720}

    for op in ops:
        if isinstance(op, SlideConfig):
            # Convert EMUs to reasonable pixel dimensions
            config["width"] = max(100, op.width_emu // 9525)
            config["height"] = max(100, op.height_emu // 9525)
        elif isinstance(op, PlacePixel):
            pixels.append({
                "gx": op.gx, "gy": op.gy,
                "r": round(op.r, 4), "g": round(op.g, 4),
                "b": round(op.b, 4), "a": round(op.a, 4),
            })
        elif isinstance(op, PlaceShape):
            props = {}
            for k, v in op.props.items():
                if isinstance(v, Vec):
                    props[k] = [round(c, 4) for c in v.components]
                elif k == "_id":
                    props[k] = v
                else:
                    props[k] = v
            shapes.append({
                "type": op.shape_type,
                "props": props,
                "id": op.shape_id,
            })
        elif isinstance(op, AddAnimation):
            animations.append({
                "shape_id": op.shape_id,
                "effect": op.effect,
                "delay": op.delay,
                "duration": op.duration,
            })

    return {
        "config": config,
        "pixels": pixels,
        "shapes": shapes,
        "animations": animations,
    }


# ──────────────────────────────────────────────────────────
# Shared render helpers (used by both preview and export)
# ──────────────────────────────────────────────────────────

def render_shader_png(code: str, time_val: float = 0.0,
                      width: int = 960, height: int = 540) -> io.BytesIO:
    """Compile ppshader code and rasterize to a PNG BytesIO.

    Only supports @pixel mode. Returns an in-memory PNG image.
    """
    ops = _compile_source(code, {"time": time_val})

    # Extract grid dimensions and pixel data
    grid_w, grid_h = 1, 1
    pixels: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    for op in ops:
        if isinstance(op, SlideConfig):
            pass
        elif isinstance(op, PlacePixel):
            grid_w = max(grid_w, op.gx + 1)
            grid_h = max(grid_h, op.gy + 1)
            r = max(0, min(255, int(op.r * 255)))
            g = max(0, min(255, int(op.g * 255)))
            b = max(0, min(255, int(op.b * 255)))
            a = max(0, min(255, int(op.a * 255)))
            pixels[(op.gx, op.gy)] = (r, g, b, a)

    # Rasterize: create image at grid resolution, then resize
    img = PILImage.new("RGBA", (grid_w, grid_h), (0, 0, 0, 255))
    px = img.load()
    for (gx, gy), color in pixels.items():
        if 0 <= gx < grid_w and 0 <= gy < grid_h:
            px[gx, gy] = color

    # Scale up to requested size with nearest-neighbor for crisp pixels
    img = img.resize((width, height), PILImage.NEAREST)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def render_showcase_png(image_filenames: list[str],
                        config: dict,
                        width: int = 1920,
                        height: int = 1080) -> io.BytesIO:
    """Render a 3D card showcase scene to a PNG BytesIO.

    Validates filenames against CARDS_DIR for safety.
    """
    # Resolve and validate image paths
    image_paths: list[str] = []
    for fname in image_filenames:
        # Sanitize: only allow basenames, no path traversal
        safe_name = Path(fname).name
        img_path = CARDS_DIR / safe_name
        if img_path.exists():
            image_paths.append(str(img_path))

    if not image_paths:
        # Return a blank dark image
        img = PILImage.new("RGBA", (width, height), (8, 8, 14, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return buf

    # Build ShowcaseConfig from dict
    cfg = ShowcaseConfig(
        width=width,
        height=height,
        card_width=config.get("card_width", 280),
        card_height=config.get("card_height", 380),
        card_spacing=config.get("card_spacing", 40),
        card_y=config.get("card_y", 0.28),
        card_corner_radius=config.get("card_corner_radius", 16),
        perspective_strength=config.get("perspective_strength", 0.12),
        auto_fan=config.get("auto_fan", True),
        refl_enabled=config.get("refl_enabled", True),
        refl_opacity=config.get("refl_opacity", 0.30),
        refl_height_ratio=config.get("refl_height_ratio", 0.5),
        refl_blur=config.get("refl_blur", 2.0),
        refl_distance=config.get("refl_distance", 4),
        refl_vertical_compress=config.get("refl_vertical_compress", 0.92),
        refl_roughness=config.get("refl_roughness", 0.4),
        refl_fade_power=config.get("refl_fade_power", 1.8),
        glow_enabled=config.get("glow_enabled", True),
        glow_color=tuple(config.get("glow_color", [107, 203, 119])),
        glow_radius=config.get("glow_radius", 60),
        glow_opacity=config.get("glow_opacity", 0.15),
        floor_color=tuple(config.get("floor_color", [8, 12, 8])),
        floor_opacity=config.get("floor_opacity", 0.6),
        floor_height_ratio=config.get("floor_height_ratio", 0.45),
        bg_color=tuple(config.get("bg_color", [8, 8, 14])),
        seed=config.get("seed", 42),
    )

    scene = render_showcase_scene(image_paths, cfg)
    buf = io.BytesIO()
    scene.save(buf, format="PNG")
    buf.seek(0)
    return buf


@app.route("/")
def index():
    """Serve the editor page."""
    return (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")


@app.route("/graph")
def nodegraph():
    """Serve the node graph editor page."""
    return (Path(__file__).parent / "static" / "nodegraph.html").read_text(encoding="utf-8")


@app.route("/api/compile", methods=["POST"])
def compile_shader():
    """Compile shader source and return render ops as JSON."""
    data = request.get_json(force=True)
    source = data.get("source", "")
    time_val = data.get("time", 0.0)

    try:
        ops = _compile_source(source, {"time": time_val})
        result = _ops_to_json(ops)
        return jsonify({"ok": True, **result})
    except PPShaderError as e:
        return jsonify({"ok": False, "error": str(e)})
    except Exception as e:
        return jsonify({"ok": False, "error": f"Internal error: {e}"})


@app.route("/api/export", methods=["POST"])
def export_pptx():
    """Compile and export as .pptx download."""
    data = request.get_json(force=True)
    source = data.get("source", "")
    time_val = data.get("time", 0.0)

    try:
        ops = _compile_source(source, {"time": time_val})
        buf = io.BytesIO()
        renderer = Renderer()
        # Render to a temp file then read into buffer
        with tempfile.NamedTemporaryFile(suffix=".pptx", delete=False) as f:
            tmp_path = f.name
        renderer.render(ops, tmp_path)
        with open(tmp_path, "rb") as f:
            buf.write(f.read())
        Path(tmp_path).unlink(missing_ok=True)
        buf.seek(0)
        return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                         as_attachment=True, download_name="shader.pptx")
    except PPShaderError as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/default")
def default_shader():
    """Return the default shader source."""
    return jsonify({"source": DEFAULT_SHADER})


@app.route("/api/render-shader", methods=["POST"])
def api_render_shader():
    """Render ppshader code to a PNG image for preview."""
    data = request.get_json(force=True)
    code = data.get("code", "")
    time_val = data.get("time", 0.0)
    width = min(data.get("width", 480), 1920)
    height = min(data.get("height", 270), 1080)

    try:
        buf = render_shader_png(code, time_val, width, height)
        return send_file(buf, mimetype="image/png")
    except PPShaderError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": f"Shader error: {e}"}), 400


@app.route("/api/render-showcase", methods=["POST"])
def api_render_showcase():
    """Render a 3D card showcase scene to a PNG image for preview."""
    data = request.get_json(force=True)
    images = data.get("images", [])
    config = data.get("config", {})
    width = min(data.get("width", 960), 1920)
    height = min(data.get("height", 540), 1080)

    try:
        buf = render_showcase_png(images, config, width, height)
        return send_file(buf, mimetype="image/png")
    except Exception as e:
        return jsonify({"ok": False, "error": f"Showcase error: {e}"}), 400


@app.route("/api/compile-graph", methods=["POST"])
def compile_graph():
    """Compile a node graph IR into a PPTX presentation."""
    ir = request.get_json(force=True)

    try:
        from pptx import Presentation as Prs
        from pptx.util import Inches, Pt, Emu
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.oxml.ns import qn
        from lxml import etree

        slide_w = ir.get("slide_width", 16)
        slide_h = ir.get("slide_height", 9)

        prs = Prs()
        prs.slide_width = Inches(slide_w)
        prs.slide_height = Inches(slide_h)

        slides_ir = ir.get("slides", [])
        if not slides_ir:
            return jsonify({"ok": False, "error": "No slides in graph"}), 400

        for slide_ir in slides_ir:
            slide = prs.slides.add_slide(prs.slide_layouts[6])

            # Background color
            bg = slide_ir.get("bg_color", [255, 255, 255])
            bgfill = slide.background.fill
            bgfill.solid()
            bgfill.fore_color.rgb = RGBColor(*[int(c) for c in bg])

            # Render elements
            for el in slide_ir.get("elements", []):
                etype = el.get("type")
                ex = Inches(el.get("x", 0) * slide_w)
                ey = Inches(el.get("y", 0) * slide_h)
                ew = Inches(el.get("width", 0.1) * slide_w)
                eh = Inches(el.get("height", 0.1) * slide_h)

                shape = None

                if etype == "image":
                    src = el.get("src", "")
                    if src and CARDS_DIR.exists():
                        img_path = CARDS_DIR / src
                        if img_path.exists():
                            shape = slide.shapes.add_picture(
                                str(img_path), int(ex), int(ey), int(ew), int(eh)
                            )

                elif etype == "text":
                    txBox = slide.shapes.add_textbox(int(ex), int(ey), int(ew), int(eh))
                    tf = txBox.text_frame
                    tf.word_wrap = True
                    p = tf.paragraphs[0]
                    p.text = el.get("content", "")
                    p.font.size = Pt(el.get("font_size", 24))
                    p.font.bold = el.get("bold", False)
                    color = el.get("color", [0, 0, 0])
                    p.font.color.rgb = RGBColor(*[int(c) for c in color])
                    align_map = {
                        "left": PP_ALIGN.LEFT,
                        "center": PP_ALIGN.CENTER,
                        "right": PP_ALIGN.RIGHT,
                    }
                    p.alignment = align_map.get(el.get("align", "left"), PP_ALIGN.LEFT)
                    shape = txBox

                elif etype == "shape":
                    stype = el.get("shape_type", "rect")
                    if stype == "circle":
                        shape = slide.shapes.add_shape(MSO_SHAPE.OVAL, int(ex), int(ey), int(ew), int(eh))
                    else:
                        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, int(ex), int(ey), int(ew), int(eh))
                    # Remove theme style override
                    for style in shape._element.findall(qn("p:style")):
                        shape._element.remove(style)
                    color = el.get("color", [100, 100, 200])
                    shape.fill.solid()
                    shape.fill.fore_color.rgb = RGBColor(*[int(c) for c in color])
                    shape.line.fill.background()

                elif etype == "shader":
                    code = el.get("code", "")
                    time_val = el.get("time", 0.0)
                    if code.strip():
                        try:
                            # Render shader to PNG image
                            render_w = max(200, int(ew / 9525))
                            render_h = max(150, int(eh / 9525))
                            png_buf = render_shader_png(
                                code, time_val, render_w, render_h
                            )
                            shape = slide.shapes.add_picture(
                                png_buf, int(ex), int(ey), int(ew), int(eh)
                            )
                        except Exception as exc:
                            # Fallback: dark rect with error indicator
                            shape = slide.shapes.add_shape(
                                MSO_SHAPE.RECTANGLE,
                                int(ex), int(ey), int(ew), int(eh),
                            )
                            for style in shape._element.findall(qn("p:style")):
                                shape._element.remove(style)
                            shape.fill.solid()
                            shape.fill.fore_color.rgb = RGBColor(40, 10, 10)
                            shape.line.fill.background()

                elif etype == "showcase":
                    # Render 3D card showcase as a single image
                    sc_images = el.get("images", [])
                    sc_config = el.get("showcase_config", {})
                    if sc_images:
                        try:
                            render_w = max(400, int(ew / 9525))
                            render_h = max(300, int(eh / 9525))
                            png_buf = render_showcase_png(
                                sc_images, sc_config, render_w, render_h
                            )
                            shape = slide.shapes.add_picture(
                                png_buf, int(ex), int(ey), int(ew), int(eh)
                            )
                        except Exception:
                            pass

                elif etype == "gradient":
                    shape = slide.shapes.add_shape(
                        MSO_SHAPE.RECTANGLE, int(ex), int(ey), int(ew), int(eh)
                    )
                    shape.line.fill.background()
                    ct = el.get("color_top", [20, 20, 40])
                    cb = el.get("color_bottom", [5, 5, 15])

                    sp_el = shape._element
                    spPr = sp_el.spPr

                    # Remove the <p:style> — it overrides our fill
                    # with theme accent color
                    for style in sp_el.findall(qn("p:style")):
                        sp_el.remove(style)

                    # Remove any existing solid fill
                    for old in spPr.findall(qn("a:solidFill")):
                        spPr.remove(old)

                    # Insert gradFill BEFORE ln (OOXML element order)
                    ln = spPr.find(qn("a:ln"))
                    gradFill = etree.Element(qn("a:gradFill"))
                    gsLst = etree.SubElement(gradFill, qn("a:gsLst"))
                    gs0 = etree.SubElement(gsLst, qn("a:gs"))
                    gs0.set("pos", "0")
                    srgb0 = etree.SubElement(gs0, qn("a:srgbClr"))
                    srgb0.set("val", f"{int(ct[0]):02X}{int(ct[1]):02X}{int(ct[2]):02X}")
                    gs1 = etree.SubElement(gsLst, qn("a:gs"))
                    gs1.set("pos", "100000")
                    srgb1 = etree.SubElement(gs1, qn("a:srgbClr"))
                    srgb1.set("val", f"{int(cb[0]):02X}{int(cb[1]):02X}{int(cb[2]):02X}")
                    lin_el = etree.SubElement(gradFill, qn("a:lin"))
                    direction = el.get("direction", "vertical")
                    angle_map = {"vertical": "5400000", "horizontal": "0", "diagonal": "2700000"}
                    lin_el.set("ang", angle_map.get(direction, "5400000"))
                    lin_el.set("scaled", "1")

                    if ln is not None:
                        spPr.insert(list(spPr).index(ln), gradFill)
                    else:
                        spPr.append(gradFill)

                elif etype == "divider":
                    shape = slide.shapes.add_shape(
                        MSO_SHAPE.RECTANGLE, int(ex), int(ey), int(ew), int(eh)
                    )
                    # Remove theme style override
                    for style in shape._element.findall(qn("p:style")):
                        shape._element.remove(style)
                    dc = el.get("color", [255, 255, 255])
                    shape.fill.solid()
                    shape.fill.fore_color.rgb = RGBColor(*[int(c) for c in dc])
                    shape.line.fill.background()

                # Apply FX to the shape if present
                fx = el.get("fx")
                if fx and shape is not None:
                    shape_el = shape._element
                    if fx.get("reflection"):
                        from ..fx import ReflectionConfig, apply_reflection
                        apply_reflection(shape_el, ReflectionConfig(
                            enabled=True,
                            blur_radius_pt=fx.get("refl_blur", 2.0),
                            start_opacity=fx.get("refl_opacity", 0.3),
                            end_position=fx.get("refl_height", 0.45),
                        ))
                    if fx.get("glow"):
                        from ..fx import GlowConfig, apply_glow
                        gc = fx.get("glow_color", [16, 124, 16])
                        apply_glow(shape_el, GlowConfig(
                            enabled=True,
                            radius_pt=fx.get("glow_radius", 18),
                            color=tuple(int(c) for c in gc),
                            opacity=fx.get("glow_opacity", 0.35),
                        ))
                    if fx.get("shadow"):
                        from ..fx import ShadowConfig, apply_shadow
                        apply_shadow(shape_el, ShadowConfig(
                            enabled=True,
                            blur_pt=fx.get("shadow_blur", 24),
                            distance_pt=fx.get("shadow_dist", 10),
                            opacity=fx.get("shadow_opacity", 0.7),
                        ))

        # Save and return
        buf = io.BytesIO()
        with tempfile.NamedTemporaryFile(suffix=".pptx", delete=False) as f:
            tmp_path = f.name
        prs.save(tmp_path)
        with open(tmp_path, "rb") as f:
            buf.write(f.read())
        Path(tmp_path).unlink(missing_ok=True)
        buf.seek(0)

        return send_file(
            buf,
            mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            as_attachment=True,
            download_name="presentation.pptx",
        )
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/card-images")
def list_card_images():
    """Return list of available card images."""
    if not CARDS_DIR.exists():
        return jsonify({"images": []})
    images = sorted(
        f.name for f in CARDS_DIR.iterdir()
        if f.suffix.lower() in (".png", ".jpg", ".jpeg")
    )
    return jsonify({"images": images})


@app.route("/api/cards/<path:filename>")
def serve_card_image(filename):
    """Serve a card image file."""
    return send_from_directory(str(CARDS_DIR), filename)


@app.route("/api/export-fx", methods=["POST"])
def export_fx_pptx():
    """Build a PPTX from FX card config and export it."""
    data = request.get_json(force=True)
    cfg = data.get("config", {})

    try:
        from pptx import Presentation as Prs
        from pptx.util import Inches, Pt, Emu
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN

        prs = Prs()
        slide_w_in = cfg.get("slide_width", 16)
        slide_h_in = cfg.get("slide_height", 9)
        prs.slide_width = Inches(slide_w_in)
        prs.slide_height = Inches(slide_h_in)

        slide = prs.slides.add_slide(prs.slide_layouts[6])

        # Dark background
        bg_rgb = cfg.get("background", [15, 15, 25])
        bg = slide.background
        fill = bg.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(*bg_rgb)

        # Card images
        cards_cfg = cfg.get("cards", {})
        num = cards_cfg.get("count", 5)
        card_w = Inches(cards_cfg.get("width_in", 2.4))
        card_h = Inches(cards_cfg.get("height_in", 3.2))
        card_y = Inches(cards_cfg.get("y_in", 2.8))
        spacing = cards_cfg.get("spacing_mode", "even")

        if not CARDS_DIR.exists():
            return jsonify({"ok": False, "error": "No card images found"}), 400

        images = sorted(
            f.name for f in CARDS_DIR.iterdir()
            if f.suffix.lower() in (".png", ".jpg", ".jpeg")
        )[:num]

        total_w = len(images) * card_w
        gap = (prs.slide_width - total_w) / (len(images) + 1)

        for i, img_name in enumerate(images):
            img_path = str(CARDS_DIR / img_name)
            x = gap + i * (card_w + gap)
            slide.shapes.add_picture(img_path, int(x), int(card_y), int(card_w), int(card_h))

        # Title
        title_cfg = cfg.get("title", {})
        if title_cfg.get("text"):
            txBox = slide.shapes.add_textbox(
                Inches(0.5), Inches(float(title_cfg.get("y_in", 0.5))),
                Inches(slide_w_in - 1), Inches(1.2)
            )
            tf = txBox.text_frame
            p = tf.paragraphs[0]
            p.text = title_cfg["text"]
            p.font.size = Pt(title_cfg.get("size", 48))
            p.font.bold = True
            t_color = title_cfg.get("color", [220, 220, 240])
            p.font.color.rgb = RGBColor(*t_color)
            p.alignment = PP_ALIGN.CENTER

            if title_cfg.get("subtitle"):
                p2 = tf.add_paragraph()
                p2.text = title_cfg["subtitle"]
                p2.font.size = Pt(title_cfg.get("subtitle_size", 18))
                st_color = title_cfg.get("subtitle_color", [120, 130, 180])
                p2.font.color.rgb = RGBColor(*st_color)
                p2.alignment = PP_ALIGN.CENTER

        # Save base PPTX, then apply FX
        with tempfile.NamedTemporaryFile(suffix=".pptx", delete=False) as f:
            base_path = f.name
        prs.save(base_path)

        # Build FX config from user settings
        effects = cfg.get("effects", {})
        refl = effects.get("reflection", {})
        glow = effects.get("glow", {})
        shadow = effects.get("shadow", {})
        floor = effects.get("gradient_floor", {})

        fx_config = FXConfig(
            reflection=ReflectionConfig(
                enabled=refl.get("enabled", True),
                blur_radius_pt=refl.get("blur", 1.0),
                start_opacity=refl.get("opacity", 0.35),
                end_opacity=refl.get("end_opacity", 0.0),
                end_position=refl.get("height", 0.5),
                distance_pt=refl.get("distance", 3.0),
            ),
            glow=GlowConfig(
                enabled=glow.get("enabled", False),
                radius_pt=glow.get("radius", 6.0),
                color=tuple(glow.get("color", [80, 120, 255])),
                opacity=glow.get("opacity", 0.25),
            ),
            shadow=ShadowConfig(
                enabled=shadow.get("enabled", True),
                blur_pt=shadow.get("blur", 10.0),
                distance_pt=shadow.get("distance", 5.0),
                color=tuple(shadow.get("color", [0, 0, 0])),
                opacity=shadow.get("opacity", 0.6),
            ),
            gradient_floor=GradientFloorConfig(
                enabled=floor.get("enabled", True),
                height_ratio=floor.get("height", 0.35),
                color=tuple(floor.get("color", [10, 10, 30])),
                start_opacity=floor.get("opacity", 0.9),
                end_opacity=floor.get("end_opacity", 0.0),
            ),
        )

        with tempfile.NamedTemporaryFile(suffix=".pptx", delete=False) as f:
            out_path = f.name

        apply_fx(base_path, out_path, fx_config)
        Path(base_path).unlink(missing_ok=True)

        buf = io.BytesIO()
        with open(out_path, "rb") as f:
            buf.write(f.read())
        Path(out_path).unlink(missing_ok=True)
        buf.seek(0)

        return send_file(
            buf,
            mimetype="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            as_attachment=True,
            download_name="game_cards_fx.pptx",
        )
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


def run_editor(host: str = "127.0.0.1", port: int = 5555) -> None:
    """Start the live editor server."""
    app.run(host=host, port=port, debug=False)
