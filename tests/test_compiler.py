"""Tests for the compiler and end-to-end integration."""

import os
import tempfile

import pytest
from pptxshader.lexer import Lexer
from pptxshader.parser import Parser
from pptxshader.analyzer import Analyzer
from pptxshader.compiler import Compiler, PlacePixel, PlaceShape, AddAnimation
from pptxshader.renderer import Renderer


def compile_shader(src: str, uniforms=None):
    tokens = Lexer(src).tokenize()
    ast = Parser(tokens).parse()
    Analyzer().analyze(ast)
    return Compiler().compile(ast, uniforms)


class TestPixelShader:
    def test_gradient_produces_pixels(self):
        ops = compile_shader("""
            @pixel(grid: 5x5)
            shader gradient {
                vec4 main(vec2 uv) {
                    return vec4(uv.x, uv.y, 0.0, 1.0);
                }
            }
        """)
        pixels = [op for op in ops if isinstance(op, PlacePixel)]
        assert len(pixels) == 25  # 5x5 grid

    def test_pixel_colors_vary(self):
        ops = compile_shader("""
            @pixel(grid: 3x3)
            shader test {
                vec4 main(vec2 uv) {
                    return vec4(uv.x, uv.y, 0.5, 1.0);
                }
            }
        """)
        pixels = [op for op in ops if isinstance(op, PlacePixel)]
        # Corner pixels should have different colors
        top_left = next(p for p in pixels if p.gx == 0 and p.gy == 0)
        bottom_right = next(p for p in pixels if p.gx == 2 and p.gy == 2)
        assert top_left.r < bottom_right.r
        assert top_left.g < bottom_right.g

    def test_uniform_time(self):
        ops = compile_shader("""
            @pixel(grid: 2x2)
            shader test {
                uniform float time;
                vec4 main(vec2 uv) {
                    return vec4(time, 0.0, 0.0, 1.0);
                }
            }
        """, uniforms={"time": 0.7})
        pixels = [op for op in ops if isinstance(op, PlacePixel)]
        assert all(abs(p.r - 0.7) < 0.01 for p in pixels)


class TestShapeShader:
    def test_emit_shapes(self):
        ops = compile_shader("""
            @shape
            shader test {
                void main() {
                    circle c = circle(
                        center: vec2(0.5, 0.5),
                        radius: 0.1,
                        color: vec4(1.0, 0.0, 0.0, 1.0)
                    );
                    emit(c);
                }
            }
        """)
        shapes = [op for op in ops if isinstance(op, PlaceShape)]
        assert len(shapes) == 1
        assert shapes[0].shape_type == "circle"

    def test_for_loop_emits_multiple(self):
        ops = compile_shader("""
            @shape
            shader test {
                void main() {
                    for (int i = 0; i < 5; i = i + 1) {
                        circle c = circle(
                            center: vec2(float(i) * 0.2, 0.5),
                            radius: 0.04,
                            color: vec4(1.0, 0.0, 0.0, 1.0)
                        );
                        emit(c);
                    }
                }
            }
        """)
        shapes = [op for op in ops if isinstance(op, PlaceShape)]
        assert len(shapes) == 5

    def test_animate_produces_ops(self):
        ops = compile_shader("""
            @shape
            shader test {
                void main() {
                    circle c = circle(
                        center: vec2(0.5, 0.5),
                        radius: 0.1,
                        color: vec4(1.0, 0.0, 0.0, 1.0)
                    );
                    emit(c);
                    animate(c, "fade", delay: 0.5, duration: 1.0);
                }
            }
        """)
        anims = [op for op in ops if isinstance(op, AddAnimation)]
        assert len(anims) == 1
        assert anims[0].effect == "fade"
        assert anims[0].delay == 0.5
        assert anims[0].duration == 1.0


class TestEndToEnd:
    def test_pixel_shader_to_pptx(self):
        ops = compile_shader("""
            @pixel(grid: 5x5)
            shader gradient {
                vec4 main(vec2 uv) {
                    return vec4(uv.x, uv.y, 0.0, 1.0);
                }
            }
        """)
        with tempfile.NamedTemporaryFile(suffix=".pptx", delete=False) as f:
            tmp_path = f.name
        try:
            Renderer().render(ops, tmp_path)
            assert os.path.exists(tmp_path)
            assert os.path.getsize(tmp_path) > 0
        finally:
            os.unlink(tmp_path)

    def test_shape_shader_to_pptx(self):
        ops = compile_shader("""
            @shape
            shader test {
                void main() {
                    circle c = circle(
                        center: vec2(0.5, 0.5),
                        radius: 0.1,
                        color: vec4(1.0, 0.0, 0.0, 1.0)
                    );
                    emit(c);
                    animate(c, "appear", delay: 0.0);
                }
            }
        """)
        with tempfile.NamedTemporaryFile(suffix=".pptx", delete=False) as f:
            tmp_path = f.name
        try:
            Renderer().render(ops, tmp_path)
            assert os.path.exists(tmp_path)
            assert os.path.getsize(tmp_path) > 0
        finally:
            os.unlink(tmp_path)

    def test_example_gradient(self):
        """Compile the gradient example end-to-end."""
        src = open("examples/gradient.ppshader").read()
        ops = compile_shader(src)
        with tempfile.NamedTemporaryFile(suffix=".pptx", delete=False) as f:
            tmp_path = f.name
        try:
            Renderer().render(ops, tmp_path)
            assert os.path.getsize(tmp_path) > 0
        finally:
            os.unlink(tmp_path)
