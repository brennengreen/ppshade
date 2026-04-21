"""PPTX Renderer: converts render operations into a PowerPoint file."""

from __future__ import annotations
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE

from .compiler import AddAnimation, PlacePixel, PlaceShape, RenderOp, SlideConfig, Vec
from .animations import inject_animations
from .errors import RenderError


class Renderer:
    """Converts render operations into a .pptx file."""

    def __init__(self) -> None:
        self._prs: Presentation | None = None
        self._slide = None
        self._slide_w = 9144000   # default 10"
        self._slide_h = 6858000   # default 7.5"
        self._shape_id_map: dict[int, int] = {}  # our shape_id → pptx shape.shape_id
        self._animations: list[tuple[int, str, float, float]] = []

    def render(self, ops: list[RenderOp], output_path: str | Path) -> None:
        """Render operations to a .pptx file."""
        self._prs = Presentation()
        self._prs.slide_width = Emu(self._slide_w)
        self._prs.slide_height = Emu(self._slide_h)
        self._animations = []
        self._shape_id_map = {}

        # Use blank layout
        layout = self._prs.slide_layouts[6]  # Blank
        self._slide = self._prs.slides.add_slide(layout)

        # Process config first, then shapes/pixels, then animations
        configs = [op for op in ops if isinstance(op, SlideConfig)]
        pixels = [op for op in ops if isinstance(op, PlacePixel)]
        shapes = [op for op in ops if isinstance(op, PlaceShape)]
        anims = [op for op in ops if isinstance(op, AddAnimation)]

        for cfg in configs:
            self._apply_config(cfg)

        if pixels:
            self._render_pixel_grid(pixels)

        for shape_op in shapes:
            self._render_shape(shape_op)

        for anim_op in anims:
            self._queue_animation(anim_op)

        # Inject animations into slide XML
        if self._animations:
            slide_element = self._slide._element
            inject_animations(slide_element, self._animations)

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self._prs.save(str(output_path))

    def _apply_config(self, cfg: SlideConfig) -> None:
        self._slide_w = cfg.width_emu
        self._slide_h = cfg.height_emu
        self._prs.slide_width = Emu(self._slide_w)
        self._prs.slide_height = Emu(self._slide_h)

    def _render_pixel_grid(self, pixels: list[PlacePixel]) -> None:
        """Render pixel grid as tiny colored rectangles."""
        if not pixels:
            return

        max_gx = max(p.gx for p in pixels) + 1
        max_gy = max(p.gy for p in pixels) + 1
        cell_w = self._slide_w // max_gx
        cell_h = self._slide_h // max_gy

        for p in pixels:
            left = p.gx * cell_w
            top = p.gy * cell_h
            r = int(max(0, min(255, p.r * 255)))
            g = int(max(0, min(255, p.g * 255)))
            b = int(max(0, min(255, p.b * 255)))

            shape = self._slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE,
                Emu(left), Emu(top), Emu(cell_w), Emu(cell_h),
            )
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor(r, g, b)
            shape.line.fill.background()  # no border

    def _render_shape(self, op: PlaceShape) -> None:
        """Render a shape primitive."""
        props = op.props

        if op.shape_type == "circle":
            center = props.get("center", Vec(0.5, 0.5))
            radius = float(props.get("radius", 0.05))
            color = props.get("color", Vec(1.0, 1.0, 1.0, 1.0))

            cx = center[0] * self._slide_w if isinstance(center, Vec) else 0.5 * self._slide_w
            cy = center[1] * self._slide_h if isinstance(center, Vec) else 0.5 * self._slide_h
            r_emu = radius * min(self._slide_w, self._slide_h)

            shape = self._slide.shapes.add_shape(
                MSO_SHAPE.OVAL,
                Emu(int(cx - r_emu)), Emu(int(cy - r_emu)),
                Emu(int(2 * r_emu)), Emu(int(2 * r_emu)),
            )
            self._apply_color(shape, color)
            shape.line.fill.background()
            self._shape_id_map[op.shape_id] = shape.shape_id

        elif op.shape_type == "rect":
            pos = props.get("pos", Vec(0.0, 0.0))
            size = props.get("size", Vec(0.1, 0.1))
            color = props.get("color", Vec(1.0, 1.0, 1.0, 1.0))

            left = pos[0] * self._slide_w if isinstance(pos, Vec) else 0
            top = pos[1] * self._slide_h if isinstance(pos, Vec) else 0
            w = size[0] * self._slide_w if isinstance(size, Vec) else 0.1 * self._slide_w
            h = size[1] * self._slide_h if isinstance(size, Vec) else 0.1 * self._slide_h

            shape = self._slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE,
                Emu(int(left)), Emu(int(top)), Emu(int(w)), Emu(int(h)),
            )
            self._apply_color(shape, color)
            shape.line.fill.background()
            self._shape_id_map[op.shape_id] = shape.shape_id

        elif op.shape_type == "text":
            pos = props.get("pos", Vec(0.5, 0.5))
            content = str(props.get("content", ""))
            color = props.get("color", Vec(0.0, 0.0, 0.0, 1.0))
            size = float(props.get("size", 18.0))

            left = pos[0] * self._slide_w if isinstance(pos, Vec) else 0.5 * self._slide_w
            top = pos[1] * self._slide_h if isinstance(pos, Vec) else 0.5 * self._slide_h

            txBox = self._slide.shapes.add_textbox(
                Emu(int(left)), Emu(int(top)),
                Emu(int(0.5 * self._slide_w)), Emu(int(0.1 * self._slide_h)),
            )
            tf = txBox.text_frame
            tf.text = content
            for para in tf.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(size)
                    if isinstance(color, Vec) and len(color) >= 3:
                        run.font.color.rgb = RGBColor(
                            int(color[0] * 255), int(color[1] * 255), int(color[2] * 255)
                        )
            self._shape_id_map[op.shape_id] = txBox.shape_id

        elif op.shape_type == "line":
            start = props.get("start", Vec(0.0, 0.0))
            end = props.get("end", Vec(1.0, 1.0))
            color = props.get("color", Vec(0.0, 0.0, 0.0, 1.0))
            width = float(props.get("width", 1.0))

            x1 = start[0] * self._slide_w if isinstance(start, Vec) else 0
            y1 = start[1] * self._slide_h if isinstance(start, Vec) else 0
            x2 = end[0] * self._slide_w if isinstance(end, Vec) else self._slide_w
            y2 = end[1] * self._slide_h if isinstance(end, Vec) else self._slide_h

            connector = self._slide.shapes.add_connector(
                1,  # straight connector
                Emu(int(x1)), Emu(int(y1)),
                Emu(int(x2)), Emu(int(y2)),
            )
            if isinstance(color, Vec) and len(color) >= 3:
                connector.line.color.rgb = RGBColor(
                    int(color[0] * 255), int(color[1] * 255), int(color[2] * 255)
                )
            connector.line.width = Pt(width)
            self._shape_id_map[op.shape_id] = connector.shape_id

    def _apply_color(self, shape, color) -> None:
        """Apply a Vec4 color to a shape fill."""
        if isinstance(color, Vec) and len(color) >= 3:
            r = int(max(0, min(255, color[0] * 255)))
            g = int(max(0, min(255, color[1] * 255)))
            b = int(max(0, min(255, color[2] * 255)))
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor(r, g, b)

    def _queue_animation(self, op: AddAnimation) -> None:
        """Queue an animation for later injection into slide XML."""
        pptx_id = self._shape_id_map.get(op.shape_id)
        if pptx_id is not None:
            self._animations.append((pptx_id, op.effect, op.delay, op.duration))
