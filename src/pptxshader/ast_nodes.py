"""AST node definitions for the pptxshader language."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

from .errors import SourceLocation


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------

@dataclass
class Node:
    """Base class for all AST nodes."""
    loc: SourceLocation


# ---------------------------------------------------------------------------
# Top-level
# ---------------------------------------------------------------------------

@dataclass
class Program(Node):
    """Root node: a list of shader declarations."""
    shaders: list[ShaderDecl]


@dataclass
class PixelAnnotation(Node):
    """@pixel(grid: WxH) annotation."""
    grid_w: int
    grid_h: int


@dataclass
class ShapeAnnotation(Node):
    """@shape annotation."""
    pass


@dataclass
class FXAnnotation(Node):
    """@fx annotation — post-processing effects mode."""
    pass


@dataclass
class ShaderDecl(Node):
    """A shader block: annotation + name + body."""
    annotation: PixelAnnotation | ShapeAnnotation
    name: str
    uniforms: list[UniformDecl]
    functions: list[FunctionDecl]


# ---------------------------------------------------------------------------
# Declarations
# ---------------------------------------------------------------------------

@dataclass
class UniformDecl(Node):
    """uniform <type> <name>;"""
    type_name: str
    name: str


@dataclass
class Param(Node):
    """Function parameter: <type> <name>"""
    type_name: str
    name: str


@dataclass
class FunctionDecl(Node):
    """A function declaration with return type, name, params, and body."""
    return_type: str
    name: str
    params: list[Param]
    body: Block


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

@dataclass
class Block(Node):
    """A { ... } block of statements."""
    stmts: list[Stmt]


# Union type for all statements
Stmt = Any  # Will be one of the statement types below


@dataclass
class VarDecl(Node):
    """<type> <name> = <expr>;"""
    type_name: str
    name: str
    init: Expr


@dataclass
class AssignStmt(Node):
    """<target> = <expr>;"""
    target: Expr
    value: Expr


@dataclass
class ReturnStmt(Node):
    """return <expr>;"""
    value: Expr | None


@dataclass
class EmitStmt(Node):
    """emit(<expr>);"""
    value: Expr


@dataclass
class AnimateStmt(Node):
    """animate(<target>, <effect>, delay: <d>, duration: <dur>);"""
    target: Expr
    effect: Expr
    named_args: dict[str, Expr]


@dataclass
class ForStmt(Node):
    """for (<init>; <cond>; <update>) { ... }"""
    init: VarDecl | AssignStmt | None
    cond: Expr | None
    update: AssignStmt | Expr | None
    body: Block


@dataclass
class IfStmt(Node):
    """if (<cond>) { ... } else { ... }"""
    cond: Expr
    then_branch: Block
    else_branch: Block | IfStmt | None


@dataclass
class ExprStmt(Node):
    """An expression used as a statement (e.g., function call)."""
    expr: Expr


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------

Expr = Any  # Will be one of the expression types below


@dataclass
class Literal(Node):
    """A literal value: int, float, string, bool."""
    value: int | float | str | bool
    kind: str  # "int", "float", "string", "bool"


@dataclass
class Identifier(Node):
    """A variable or name reference."""
    name: str


@dataclass
class BinaryExpr(Node):
    """<left> <op> <right>"""
    op: str
    left: Expr
    right: Expr


@dataclass
class UnaryExpr(Node):
    """<op> <operand>"""
    op: str
    operand: Expr


@dataclass
class CallExpr(Node):
    """<callee>(<args>, name: <val>, ...)"""
    callee: Expr
    args: list[Expr]
    named_args: dict[str, Expr] = field(default_factory=dict)


@dataclass
class MemberExpr(Node):
    """<object>.<member> — used for swizzle and field access."""
    obj: Expr
    member: str


@dataclass
class IndexExpr(Node):
    """<object>[<index>]"""
    obj: Expr
    index: Expr


@dataclass
class ConstructorExpr(Node):
    """Type constructor: vec2(1.0, 2.0) or circle(center: ..., radius: ...)."""
    type_name: str
    args: list[Expr]
    named_args: dict[str, Expr] = field(default_factory=dict)
