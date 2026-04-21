"""Tests for the semantic analyzer."""

import pytest
from pptxshader.lexer import Lexer
from pptxshader.parser import Parser
from pptxshader.analyzer import Analyzer
from pptxshader.errors import AnalysisError


def analyze(src: str):
    tokens = Lexer(src).tokenize()
    ast = Parser(tokens).parse()
    Analyzer().analyze(ast)
    return ast


class TestValidShaders:
    def test_pixel_shader(self):
        analyze("""
            @pixel(grid: 10x10)
            shader test {
                vec4 main(vec2 uv) {
                    return vec4(uv.x, uv.y, 0.0, 1.0);
                }
            }
        """)

    def test_shape_shader(self):
        analyze("""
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

    def test_for_loop_with_var(self):
        analyze("""
            @shape
            shader test {
                void main() {
                    for (int i = 0; i < 5; i = i + 1) {
                        circle c = circle(
                            center: vec2(float(i) * 0.2, 0.5),
                            radius: 0.05,
                            color: vec4(1.0, 0.0, 0.0, 1.0)
                        );
                        emit(c);
                    }
                }
            }
        """)

    def test_builtin_math(self):
        analyze("""
            @pixel(grid: 5x5)
            shader test {
                vec4 main(vec2 uv) {
                    float s = sin(uv.x * 3.14);
                    float c = cos(uv.y * 3.14);
                    return vec4(abs(s), abs(c), 0.0, 1.0);
                }
            }
        """)


class TestTypeErrors:
    def test_undefined_variable(self):
        with pytest.raises(AnalysisError, match="undefined"):
            analyze("""
                @pixel(grid: 1x1)
                shader t { vec4 main(vec2 uv) { return vec4(x, 0.0, 0.0, 1.0); } }
            """)

    def test_wrong_return_type(self):
        with pytest.raises(AnalysisError, match="return type"):
            analyze("""
                @pixel(grid: 1x1)
                shader t { vec4 main(vec2 uv) { return 42.0; } }
            """)

    def test_emit_in_pixel_shader(self):
        with pytest.raises(AnalysisError, match="emit"):
            analyze("""
                @pixel(grid: 1x1)
                shader t {
                    vec4 main(vec2 uv) {
                        circle c = circle(center: vec2(0.5, 0.5), radius: 0.1, color: vec4(1.0, 0.0, 0.0, 1.0));
                        emit(c);
                        return vec4(0.0, 0.0, 0.0, 1.0);
                    }
                }
            """)

    def test_animate_in_pixel_shader(self):
        with pytest.raises(AnalysisError, match="animate"):
            analyze("""
                @pixel(grid: 1x1)
                shader t {
                    vec4 main(vec2 uv) {
                        circle c = circle(center: vec2(0.5, 0.5), radius: 0.1, color: vec4(1.0, 0.0, 0.0, 1.0));
                        animate(c, "fade", delay: 1.0);
                        return vec4(0.0, 0.0, 0.0, 1.0);
                    }
                }
            """)

    def test_pixel_shader_wrong_signature(self):
        with pytest.raises(AnalysisError, match="vec2"):
            analyze("""
                @pixel(grid: 1x1)
                shader t { vec4 main(float x) { return vec4(0.0, 0.0, 0.0, 1.0); } }
            """)

    def test_shape_shader_wrong_return(self):
        with pytest.raises(AnalysisError, match="return void"):
            analyze("""
                @shape
                shader t { vec4 main() { return vec4(0.0, 0.0, 0.0, 1.0); } }
            """)

    def test_invalid_swizzle(self):
        with pytest.raises(AnalysisError, match="swizzle"):
            analyze("""
                @pixel(grid: 1x1)
                shader t { vec4 main(vec2 uv) { float z = uv.z; return vec4(0.0, 0.0, 0.0, 1.0); } }
            """)
