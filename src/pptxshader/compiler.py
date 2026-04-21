"""Compiler: evaluates the AST and produces intermediate render operations."""

from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Any

from .ast_nodes import (
    AnimateStmt, AssignStmt, BinaryExpr, Block, CallExpr, ConstructorExpr,
    EmitStmt, ExprStmt, ForStmt, FunctionDecl, Identifier, IfStmt, IndexExpr,
    Literal, MemberExpr, PixelAnnotation, Program, ReturnStmt, ShaderDecl,
    ShapeAnnotation, UnaryExpr, VarDecl,
)
from .errors import CompileError


# ---------------------------------------------------------------------------
# Intermediate representation (render operations)
# ---------------------------------------------------------------------------

@dataclass
class RenderOp:
    """Base class for render operations."""
    pass


@dataclass
class PlacePixel(RenderOp):
    """Place a colored cell at grid position (gx, gy)."""
    gx: int
    gy: int
    r: float
    g: float
    b: float
    a: float = 1.0


@dataclass
class PlaceShape(RenderOp):
    """Place a shape on the slide."""
    shape_type: str  # "circle", "rect", "line", "text"
    props: dict[str, Any] = field(default_factory=dict)
    shape_id: int = 0


@dataclass
class AddAnimation(RenderOp):
    """Add a PowerPoint animation to a shape."""
    shape_id: int
    effect: str  # "appear", "fade", "fly_in", "grow", "spin", "wipe"
    delay: float = 0.0
    duration: float = 0.5


@dataclass
class SlideConfig(RenderOp):
    """Configure slide properties."""
    width_emu: int = 9144000   # 10 inches
    height_emu: int = 6858000  # 7.5 inches


# ---------------------------------------------------------------------------
# Runtime values
# ---------------------------------------------------------------------------

class Vec:
    """A vector value (2, 3, or 4 components)."""
    __slots__ = ("components",)

    def __init__(self, *components: float) -> None:
        self.components = list(components)

    def __len__(self) -> int:
        return len(self.components)

    def __getitem__(self, i: int) -> float:
        return self.components[i]

    def __repr__(self) -> str:
        return f"Vec({', '.join(f'{c:.3f}' for c in self.components)})"

    @property
    def x(self) -> float: return self.components[0]
    @property
    def y(self) -> float: return self.components[1]
    @property
    def z(self) -> float: return self.components[2] if len(self.components) > 2 else 0.0
    @property
    def w(self) -> float: return self.components[3] if len(self.components) > 3 else 0.0

    def binary_op(self, op: str, other) -> "Vec":
        if isinstance(other, Vec):
            assert len(self) == len(other)
            pairs = zip(self.components, other.components)
        else:
            pairs = ((c, float(other)) for c in self.components)
        ops = {"+": lambda a, b: a + b, "-": lambda a, b: a - b,
               "*": lambda a, b: a * b, "/": lambda a, b: a / b if b != 0 else 0.0,
               "%": lambda a, b: a % b if b != 0 else 0.0}
        return Vec(*(ops[op](a, b) for a, b in pairs))

    def swizzle(self, components: str) -> "Vec | float":
        idx_map = {"x": 0, "y": 1, "z": 2, "w": 3, "r": 0, "g": 1, "b": 2, "a": 3}
        vals = [self.components[idx_map[c]] for c in components]
        return vals[0] if len(vals) == 1 else Vec(*vals)


@dataclass
class ShapeVal:
    """A runtime shape value."""
    shape_type: str
    props: dict[str, Any] = field(default_factory=dict)


class ReturnSignal(Exception):
    """Used to implement return statements via exception unwinding."""
    def __init__(self, value: Any = None) -> None:
        self.value = value


# ---------------------------------------------------------------------------
# Built-in function implementations
# ---------------------------------------------------------------------------

def _hsv_to_rgba(h: float, s: float, v: float) -> Vec:
    """Convert HSV (h in degrees) to RGBA Vec4."""
    h = h % 360.0
    c = v * s
    x = c * (1 - abs((h / 60.0) % 2 - 1))
    m = v - c
    if h < 60:    r1, g1, b1 = c, x, 0
    elif h < 120: r1, g1, b1 = x, c, 0
    elif h < 180: r1, g1, b1 = 0, c, x
    elif h < 240: r1, g1, b1 = 0, x, c
    elif h < 300: r1, g1, b1 = x, 0, c
    else:         r1, g1, b1 = c, 0, x
    return Vec(r1 + m, g1 + m, b1 + m, 1.0)


def _apply_component_wise(fn, val):
    """Apply a scalar function to a float or Vec."""
    if isinstance(val, Vec):
        return Vec(*(fn(c) for c in val.components))
    return fn(float(val))


MATH_BUILTINS: dict[str, Any] = {
    "sin": lambda x: _apply_component_wise(math.sin, x),
    "cos": lambda x: _apply_component_wise(math.cos, x),
    "tan": lambda x: _apply_component_wise(math.tan, x),
    "asin": lambda x: _apply_component_wise(math.asin, x),
    "acos": lambda x: _apply_component_wise(math.acos, x),
    "atan": lambda x: _apply_component_wise(math.atan, x),
    "abs": lambda x: _apply_component_wise(abs, x),
    "floor": lambda x: _apply_component_wise(math.floor, x),
    "ceil": lambda x: _apply_component_wise(math.ceil, x),
    "fract": lambda x: _apply_component_wise(lambda v: v - math.floor(v), x),
    "sqrt": lambda x: _apply_component_wise(math.sqrt, x),
    "mod": lambda x, y: _apply_component_wise(lambda v: math.fmod(v, y) if not isinstance(y, Vec) else v, x) if not isinstance(y, Vec) else x.binary_op("%", y),
    "pow": lambda x, y: _apply_component_wise(lambda v: v ** float(y), x) if not isinstance(y, Vec) else Vec(*(a ** b for a, b in zip(x.components, y.components))),
    "min": lambda x, y: _apply_component_wise(lambda v: min(v, float(y)), x) if not isinstance(y, Vec) else Vec(*(min(a, b) for a, b in zip(x.components, y.components))),
    "max": lambda x, y: _apply_component_wise(lambda v: max(v, float(y)), x) if not isinstance(y, Vec) else Vec(*(max(a, b) for a, b in zip(x.components, y.components))),
    "clamp": lambda x, lo, hi: _apply_component_wise(lambda v: max(float(lo), min(float(hi), v)), x),
    "step": lambda edge, x: _apply_component_wise(lambda v: 0.0 if v < float(edge) else 1.0, x),
    "smoothstep": lambda e0, e1, x: _apply_component_wise(
        lambda v: (lambda t: t * t * (3 - 2 * t))(max(0.0, min(1.0, (v - float(e0)) / (float(e1) - float(e0)) if float(e1) != float(e0) else 0.0))), x
    ),
    "mix": lambda a, b, t: (
        Vec(*(aa + (bb - aa) * float(t) for aa, bb in zip(a.components, b.components)))
        if isinstance(a, Vec) else float(a) + (float(b) - float(a)) * float(t)
    ),
    "length": lambda v: math.sqrt(sum(c * c for c in v.components)) if isinstance(v, Vec) else abs(float(v)),
    "normalize": lambda v: (lambda l: Vec(*(c / l for c in v.components)) if l > 0 else v)(math.sqrt(sum(c * c for c in v.components))),
    "dot": lambda a, b: sum(x * y for x, y in zip(a.components, b.components)),
    "hsv": _hsv_to_rgba,
    "rgb": lambda r, g, b: Vec(float(r), float(g), float(b), 1.0),
    "rgba": lambda r, g, b, a: Vec(float(r), float(g), float(b), float(a)),
    "float": lambda x: float(x.components[0]) if isinstance(x, Vec) else float(x),
    "int": lambda x: int(x.components[0]) if isinstance(x, Vec) else int(x),
    "cross": lambda a, b: Vec(
        a.components[1] * b.components[2] - a.components[2] * b.components[1],
        a.components[2] * b.components[0] - a.components[0] * b.components[2],
        a.components[0] * b.components[1] - a.components[1] * b.components[0],
    ),
    "reflect": lambda i, n: (lambda d: Vec(*(ic - 2.0 * d * nc for ic, nc in zip(i.components, n.components))))(sum(a * b for a, b in zip(i.components, n.components))),
}


# ---------------------------------------------------------------------------
# Compiler (tree-walk interpreter)
# ---------------------------------------------------------------------------

class Compiler:
    """Evaluates a shader AST and produces render operations."""

    def __init__(self) -> None:
        self.ops: list[RenderOp] = []
        self._env: dict[str, Any] = {}
        self._env_stack: list[dict[str, Any]] = []
        self._shape_counter = 0
        self._functions: dict[str, FunctionDecl] = {}

    def compile(self, program: Program, uniforms: dict[str, Any] | None = None) -> list[RenderOp]:
        """Compile the program and return render operations."""
        self.ops = [SlideConfig()]
        for shader in program.shaders:
            self._compile_shader(shader, uniforms or {})
        return self.ops

    def _compile_shader(self, shader: ShaderDecl, uniforms: dict[str, Any]) -> None:
        self._env = {
            "slide_width": 1.0,
            "slide_height": 1.0,
            "time": uniforms.get("time", 0.0),
            "frame": uniforms.get("frame", 0),
        }
        for u in shader.uniforms:
            self._env[u.name] = uniforms.get(u.name, 0.0)

        # Register functions
        self._functions = {}
        for fn in shader.functions:
            self._functions[fn.name] = fn

        if isinstance(shader.annotation, PixelAnnotation):
            self._compile_pixel_shader(shader)
        elif isinstance(shader.annotation, ShapeAnnotation):
            self._compile_shape_shader(shader)

    def _compile_pixel_shader(self, shader: ShaderDecl) -> None:
        ann = shader.annotation
        assert isinstance(ann, PixelAnnotation)
        main = self._functions.get("main")
        if not main:
            raise CompileError("pixel shader must define main()", shader.loc)

        for gy in range(ann.grid_h):
            for gx in range(ann.grid_w):
                u = (gx + 0.5) / ann.grid_w
                v = (gy + 0.5) / ann.grid_h
                uv = Vec(u, v)
                color = self._call_function(main, [uv])
                if isinstance(color, Vec) and len(color) >= 3:
                    r, g, b = color[0], color[1], color[2]
                    a = color[3] if len(color) > 3 else 1.0
                    self.ops.append(PlacePixel(gx=gx, gy=gy,
                                               r=max(0, min(1, r)),
                                               g=max(0, min(1, g)),
                                               b=max(0, min(1, b)),
                                               a=max(0, min(1, a))))

    def _compile_shape_shader(self, shader: ShaderDecl) -> None:
        main = self._functions.get("main")
        if not main:
            raise CompileError("shape shader must define main()", shader.loc)
        self._call_function(main, [])

    def _call_function(self, fn: FunctionDecl, args: list[Any]) -> Any:
        self._push_env()
        for param, arg in zip(fn.params, args):
            self._env[param.name] = arg
        try:
            self._exec_block(fn.body)
        except ReturnSignal as ret:
            self._pop_env()
            return ret.value
        self._pop_env()
        return None

    def _push_env(self) -> None:
        self._env_stack.append(dict(self._env))

    def _pop_env(self) -> None:
        self._env = self._env_stack.pop()

    # ----- statement execution -----

    def _exec_block(self, block: Block) -> None:
        for stmt in block.stmts:
            self._exec_stmt(stmt)

    def _exec_stmt(self, stmt) -> None:
        if isinstance(stmt, VarDecl):
            self._env[stmt.name] = self._eval(stmt.init)
        elif isinstance(stmt, AssignStmt):
            self._exec_assign(stmt)
        elif isinstance(stmt, ReturnStmt):
            raise ReturnSignal(self._eval(stmt.value) if stmt.value else None)
        elif isinstance(stmt, EmitStmt):
            self._exec_emit(stmt)
        elif isinstance(stmt, AnimateStmt):
            self._exec_animate(stmt)
        elif isinstance(stmt, ForStmt):
            self._exec_for(stmt)
        elif isinstance(stmt, IfStmt):
            self._exec_if(stmt)
        elif isinstance(stmt, ExprStmt):
            self._eval(stmt.expr)

    def _exec_assign(self, stmt: AssignStmt) -> None:
        value = self._eval(stmt.value)
        if isinstance(stmt.target, Identifier):
            self._env[stmt.target.name] = value
        elif isinstance(stmt.target, MemberExpr):
            obj = self._eval(stmt.target.obj)
            if isinstance(obj, Vec):
                idx_map = {"x": 0, "y": 1, "z": 2, "w": 3, "r": 0, "g": 1, "b": 2, "a": 3}
                if stmt.target.member in idx_map:
                    obj.components[idx_map[stmt.target.member]] = float(value)
            elif isinstance(obj, ShapeVal):
                obj.props[stmt.target.member] = value

    def _exec_emit(self, stmt: EmitStmt) -> None:
        val = self._eval(stmt.value)
        if isinstance(val, ShapeVal):
            self._shape_counter += 1
            val.props["_id"] = self._shape_counter
            self.ops.append(PlaceShape(
                shape_type=val.shape_type,
                props=dict(val.props),
                shape_id=self._shape_counter,
            ))

    def _exec_animate(self, stmt: AnimateStmt) -> None:
        target = self._eval(stmt.target)
        effect = self._eval(stmt.effect)
        delay = 0.0
        duration = 0.5
        for name, expr in stmt.named_args.items():
            val = self._eval(expr)
            if name == "delay":
                delay = float(val)
            elif name == "duration":
                duration = float(val)
        if isinstance(target, ShapeVal) and "_id" in target.props:
            self.ops.append(AddAnimation(
                shape_id=target.props["_id"],
                effect=str(effect),
                delay=delay,
                duration=duration,
            ))

    def _exec_for(self, stmt: ForStmt) -> None:
        if stmt.init:
            self._exec_stmt(stmt.init)
        while True:
            if stmt.cond:
                cond = self._eval(stmt.cond)
                if not cond:
                    break
            else:
                break
            self._exec_block(stmt.body)
            if stmt.update:
                self._exec_stmt(stmt.update)

    def _exec_if(self, stmt: IfStmt) -> None:
        if self._eval(stmt.cond):
            self._exec_block(stmt.then_branch)
        elif stmt.else_branch:
            if isinstance(stmt.else_branch, IfStmt):
                self._exec_if(stmt.else_branch)
            else:
                self._exec_block(stmt.else_branch)

    # ----- expression evaluation -----

    def _eval(self, expr) -> Any:
        if isinstance(expr, Literal):
            return expr.value
        if isinstance(expr, Identifier):
            return self._env.get(expr.name, 0.0)
        if isinstance(expr, BinaryExpr):
            return self._eval_binary(expr)
        if isinstance(expr, UnaryExpr):
            return self._eval_unary(expr)
        if isinstance(expr, CallExpr):
            return self._eval_call(expr)
        if isinstance(expr, ConstructorExpr):
            return self._eval_constructor(expr)
        if isinstance(expr, MemberExpr):
            return self._eval_member(expr)
        if isinstance(expr, IndexExpr):
            obj = self._eval(expr.obj)
            idx = self._eval(expr.index)
            if isinstance(obj, Vec):
                return obj[int(idx)]
            return 0.0
        raise CompileError(f"cannot evaluate {type(expr).__name__}", getattr(expr, "loc", None))

    def _eval_binary(self, expr: BinaryExpr) -> Any:
        left = self._eval(expr.left)
        right = self._eval(expr.right)

        if expr.op == "&&":
            return bool(left) and bool(right)
        if expr.op == "||":
            return bool(left) or bool(right)

        # Vector operations
        if isinstance(left, Vec) or isinstance(right, Vec):
            if isinstance(left, Vec):
                return left.binary_op(expr.op, right)
            else:
                # scalar op vec: convert scalar to matching vec
                vec_right = right
                vec_left = Vec(*(float(left) for _ in vec_right.components))
                return vec_left.binary_op(expr.op, vec_right)

        # Scalar operations
        l, r = float(left), float(right)
        if expr.op == "+": return l + r
        if expr.op == "-": return l - r
        if expr.op == "*": return l * r
        if expr.op == "/": return l / r if r != 0 else 0.0
        if expr.op == "%": return l % r if r != 0 else 0.0
        if expr.op == "==": return l == r
        if expr.op == "!=": return l != r
        if expr.op == "<": return l < r
        if expr.op == ">": return l > r
        if expr.op == "<=": return l <= r
        if expr.op == ">=": return l >= r
        return 0.0

    def _eval_unary(self, expr: UnaryExpr) -> Any:
        val = self._eval(expr.operand)
        if expr.op == "-":
            if isinstance(val, Vec):
                return Vec(*(-c for c in val.components))
            return -float(val)
        if expr.op == "!":
            return not bool(val)
        return val

    def _eval_call(self, expr: CallExpr) -> Any:
        if isinstance(expr.callee, Identifier):
            name = expr.callee.name
            args = [self._eval(a) for a in expr.args]
            # Check math builtins
            if name in MATH_BUILTINS:
                return MATH_BUILTINS[name](*args)
            # Check user-defined functions
            if name in self._functions:
                return self._call_function(self._functions[name], args)
        raise CompileError(f"unknown function call", getattr(expr, "loc", None))

    def _eval_constructor(self, expr: ConstructorExpr) -> Any:
        args = [self._eval(a) for a in expr.args]
        named = {k: self._eval(v) for k, v in expr.named_args.items()}

        if expr.type_name in ("vec2", "vec3", "vec4"):
            return Vec(*[float(a) for a in args])

        if expr.type_name in ("circle", "rect", "line", "text"):
            props = dict(named)
            for i, a in enumerate(args):
                props[f"_arg{i}"] = a
            return ShapeVal(shape_type=expr.type_name, props=props)

        return None

    def _eval_member(self, expr: MemberExpr) -> Any:
        obj = self._eval(expr.obj)
        if isinstance(obj, Vec):
            return obj.swizzle(expr.member)
        if isinstance(obj, ShapeVal):
            return obj.props.get(expr.member, 0.0)
        return 0.0
