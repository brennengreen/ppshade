"""Tests for the pptxshader parser."""

import pytest
from pptxshader.lexer import Lexer
from pptxshader.parser import Parser
from pptxshader.ast_nodes import (
    BinaryExpr, Block, CallExpr, ConstructorExpr, EmitStmt, ForStmt,
    FunctionDecl, Identifier, IfStmt, Literal, MemberExpr, PixelAnnotation,
    ReturnStmt, ShaderDecl, ShapeAnnotation, UniformDecl, VarDecl,
)
from pptxshader.errors import ParseError


def parse(src: str):
    tokens = Lexer(src).tokenize()
    return Parser(tokens).parse()


class TestShaderDecl:
    def test_pixel_shader(self):
        prog = parse("""
            @pixel(grid: 10x10)
            shader test {
                vec4 main(vec2 uv) {
                    return vec4(1.0, 0.0, 0.0, 1.0);
                }
            }
        """)
        assert len(prog.shaders) == 1
        s = prog.shaders[0]
        assert isinstance(s, ShaderDecl)
        assert isinstance(s.annotation, PixelAnnotation)
        assert s.annotation.grid_w == 10
        assert s.annotation.grid_h == 10
        assert s.name == "test"
        assert len(s.functions) == 1

    def test_shape_shader(self):
        prog = parse("""
            @shape
            shader circles {
                void main() {
                    emit(circle(center: vec2(0.5, 0.5), radius: 0.1, color: vec4(1.0, 0.0, 0.0, 1.0)));
                }
            }
        """)
        s = prog.shaders[0]
        assert isinstance(s.annotation, ShapeAnnotation)

    def test_uniforms(self):
        prog = parse("""
            @pixel(grid: 5x5)
            shader test {
                uniform float time;
                uniform int frame;
                vec4 main(vec2 uv) { return vec4(0.0, 0.0, 0.0, 1.0); }
            }
        """)
        assert len(prog.shaders[0].uniforms) == 2
        assert prog.shaders[0].uniforms[0].type_name == "float"
        assert prog.shaders[0].uniforms[0].name == "time"


class TestExpressions:
    def test_binary_precedence(self):
        prog = parse("""
            @pixel(grid: 1x1)
            shader t { vec4 main(vec2 uv) { return vec4(1.0 + 2.0 * 3.0, 0.0, 0.0, 1.0); } }
        """)
        fn = prog.shaders[0].functions[0]
        ret = fn.body.stmts[0]
        assert isinstance(ret, ReturnStmt)
        # The first arg to vec4 should be 1.0 + (2.0 * 3.0)
        constructor = ret.value
        assert isinstance(constructor, ConstructorExpr)
        first_arg = constructor.args[0]
        assert isinstance(first_arg, BinaryExpr)
        assert first_arg.op == "+"
        assert isinstance(first_arg.right, BinaryExpr)
        assert first_arg.right.op == "*"

    def test_member_access(self):
        prog = parse("""
            @pixel(grid: 1x1)
            shader t { vec4 main(vec2 uv) { float x = uv.x; return vec4(x, 0.0, 0.0, 1.0); } }
        """)
        fn = prog.shaders[0].functions[0]
        var_decl = fn.body.stmts[0]
        assert isinstance(var_decl, VarDecl)
        assert isinstance(var_decl.init, MemberExpr)
        assert var_decl.init.member == "x"

    def test_function_call(self):
        prog = parse("""
            @pixel(grid: 1x1)
            shader t { vec4 main(vec2 uv) { return vec4(sin(uv.x), 0.0, 0.0, 1.0); } }
        """)
        ret = prog.shaders[0].functions[0].body.stmts[0]
        first_arg = ret.value.args[0]
        assert isinstance(first_arg, CallExpr)
        assert first_arg.callee.name == "sin"


class TestStatements:
    def test_for_loop(self):
        prog = parse("""
            @shape
            shader t {
                void main() {
                    for (int i = 0; i < 10; i = i + 1) {
                        emit(circle(center: vec2(0.5, 0.5), radius: 0.1, color: vec4(1.0, 0.0, 0.0, 1.0)));
                    }
                }
            }
        """)
        fn = prog.shaders[0].functions[0]
        for_stmt = fn.body.stmts[0]
        assert isinstance(for_stmt, ForStmt)
        assert isinstance(for_stmt.init, VarDecl)
        assert isinstance(for_stmt.cond, BinaryExpr)

    def test_if_else(self):
        prog = parse("""
            @pixel(grid: 1x1)
            shader t {
                vec4 main(vec2 uv) {
                    if (uv.x > 0.5) {
                        return vec4(1.0, 0.0, 0.0, 1.0);
                    } else {
                        return vec4(0.0, 0.0, 1.0, 1.0);
                    }
                }
            }
        """)
        fn = prog.shaders[0].functions[0]
        if_stmt = fn.body.stmts[0]
        assert isinstance(if_stmt, IfStmt)
        assert if_stmt.else_branch is not None


class TestErrors:
    def test_missing_semicolon(self):
        with pytest.raises(ParseError):
            parse("""
                @pixel(grid: 1x1)
                shader t { vec4 main(vec2 uv) { return vec4(1.0, 0.0, 0.0, 1.0) } }
            """)

    def test_invalid_annotation(self):
        with pytest.raises(ParseError):
            parse("""
                @invalid
                shader t { void main() {} }
            """)
