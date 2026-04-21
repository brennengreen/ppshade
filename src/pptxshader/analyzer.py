"""Semantic analysis: variable resolution, type checking, validation."""

from __future__ import annotations

from . import types as T
from .ast_nodes import (
    AnimateStmt, AssignStmt, BinaryExpr, Block, CallExpr, ConstructorExpr,
    EmitStmt, ExprStmt, ForStmt, FXAnnotation, FunctionDecl, Identifier,
    IfStmt, IndexExpr, Literal, MemberExpr, PixelAnnotation, Program,
    ReturnStmt, ShaderDecl, ShapeAnnotation, UnaryExpr, UniformDecl, VarDecl,
)
from .builtins import resolve_builtin
from .errors import AnalysisError


class Scope:
    """A lexical scope mapping names to types."""

    def __init__(self, parent: Scope | None = None) -> None:
        self.parent = parent
        self._bindings: dict[str, T.PPType] = {}

    def define(self, name: str, typ: T.PPType) -> None:
        self._bindings[name] = typ

    def lookup(self, name: str) -> T.PPType | None:
        if name in self._bindings:
            return self._bindings[name]
        if self.parent:
            return self.parent.lookup(name)
        return None


class Analyzer:
    """Walks the AST and performs semantic analysis."""

    def __init__(self) -> None:
        self._scope: Scope = Scope()
        self._in_shape_mode = False
        self._current_return_type: T.PPType = T.VOID
        # Maps AST expression nodes to their resolved types
        self.expr_types: dict[int, T.PPType] = {}

    def _error(self, msg: str, node) -> AnalysisError:
        return AnalysisError(msg, getattr(node, "loc", None))

    def _push_scope(self) -> None:
        self._scope = Scope(self._scope)

    def _pop_scope(self) -> None:
        assert self._scope.parent is not None
        self._scope = self._scope.parent

    def _define(self, name: str, typ: T.PPType, node) -> None:
        self._scope.define(name, typ)

    def _resolve_type_name(self, name: str, node) -> T.PPType:
        typ = T.TYPE_MAP.get(name)
        if typ is None:
            raise self._error(f"unknown type '{name}'", node)
        return typ

    def _set_type(self, node, typ: T.PPType) -> T.PPType:
        self.expr_types[id(node)] = typ
        return typ

    # ----- top level -----

    def analyze(self, program: Program) -> None:
        for shader in program.shaders:
            self._analyze_shader(shader)

    def _analyze_shader(self, shader: ShaderDecl) -> None:
        self._push_scope()
        self._in_shape_mode = isinstance(shader.annotation, ShapeAnnotation)

        # Define implicit uniforms
        self._scope.define("slide_width", T.FLOAT)
        self._scope.define("slide_height", T.FLOAT)
        self._scope.define("time", T.FLOAT)
        self._scope.define("frame", T.INT)

        for u in shader.uniforms:
            self._analyze_uniform(u)

        # First pass: register all function signatures so they can call each other
        self._user_functions: dict[str, tuple[list[tuple[str, T.PPType]], T.PPType]] = {}
        for fn in shader.functions:
            ret_type = self._resolve_type_name(fn.return_type, fn)
            param_types = [(p.name, self._resolve_type_name(p.type_name, p)) for p in fn.params]
            self._user_functions[fn.name] = (param_types, ret_type)

        # Second pass: analyze function bodies
        for fn in shader.functions:
            self._analyze_function(fn, shader.annotation)

        self._pop_scope()

    def _analyze_uniform(self, u: UniformDecl) -> None:
        typ = self._resolve_type_name(u.type_name, u)
        self._define(u.name, typ, u)

    def _analyze_function(self, fn: FunctionDecl, annotation) -> None:
        ret_type = self._resolve_type_name(fn.return_type, fn)
        self._current_return_type = ret_type

        self._push_scope()

        # Validate main() signature
        if fn.name == "main":
            if isinstance(annotation, PixelAnnotation):
                if len(fn.params) != 1:
                    raise self._error("pixel shader main() must take exactly one vec2 parameter", fn)
                if fn.params[0].type_name != "vec2":
                    raise self._error("pixel shader main() parameter must be vec2", fn.params[0])
                if ret_type != T.VEC4:
                    raise self._error("pixel shader main() must return vec4", fn)
            elif isinstance(annotation, ShapeAnnotation):
                if len(fn.params) != 0:
                    raise self._error("shape shader main() must take no parameters", fn)
                if ret_type != T.VOID:
                    raise self._error("shape shader main() must return void", fn)

        for p in fn.params:
            typ = self._resolve_type_name(p.type_name, p)
            self._define(p.name, typ, p)

        self._analyze_block(fn.body)
        self._pop_scope()

    # ----- statements -----

    def _analyze_block(self, block: Block) -> None:
        for stmt in block.stmts:
            self._analyze_stmt(stmt)

    def _analyze_stmt(self, stmt) -> None:
        if isinstance(stmt, VarDecl):
            self._analyze_var_decl(stmt)
        elif isinstance(stmt, AssignStmt):
            self._analyze_assign(stmt)
        elif isinstance(stmt, ReturnStmt):
            self._analyze_return(stmt)
        elif isinstance(stmt, EmitStmt):
            self._analyze_emit(stmt)
        elif isinstance(stmt, AnimateStmt):
            self._analyze_animate(stmt)
        elif isinstance(stmt, ForStmt):
            self._analyze_for(stmt)
        elif isinstance(stmt, IfStmt):
            self._analyze_if(stmt)
        elif isinstance(stmt, ExprStmt):
            self._analyze_expr(stmt.expr)
        else:
            raise self._error(f"unknown statement type: {type(stmt).__name__}", stmt)

    def _analyze_var_decl(self, stmt: VarDecl) -> None:
        declared = self._resolve_type_name(stmt.type_name, stmt)
        init_type = self._analyze_expr(stmt.init)
        if not T.can_coerce(init_type, declared):
            raise self._error(
                f"cannot assign {init_type} to variable of type {declared}", stmt
            )
        self._define(stmt.name, declared, stmt)

    def _analyze_assign(self, stmt: AssignStmt) -> None:
        target_type = self._analyze_expr(stmt.target)
        value_type = self._analyze_expr(stmt.value)
        if not T.can_coerce(value_type, target_type):
            raise self._error(
                f"cannot assign {value_type} to {target_type}", stmt
            )

    def _analyze_return(self, stmt: ReturnStmt) -> None:
        if stmt.value is None:
            if self._current_return_type != T.VOID:
                raise self._error("non-void function must return a value", stmt)
        else:
            val_type = self._analyze_expr(stmt.value)
            if not T.can_coerce(val_type, self._current_return_type):
                raise self._error(
                    f"return type {val_type} doesn't match expected {self._current_return_type}",
                    stmt,
                )

    def _analyze_emit(self, stmt: EmitStmt) -> None:
        if not self._in_shape_mode:
            raise self._error("emit() can only be used in @shape shaders", stmt)
        val_type = self._analyze_expr(stmt.value)
        if not val_type.is_shape:
            raise self._error(f"emit() requires a shape type, got {val_type}", stmt)

    def _analyze_animate(self, stmt: AnimateStmt) -> None:
        if not self._in_shape_mode:
            raise self._error("animate() can only be used in @shape shaders", stmt)
        target_type = self._analyze_expr(stmt.target)
        if not target_type.is_shape:
            raise self._error(f"animate() target must be a shape, got {target_type}", stmt)
        effect_type = self._analyze_expr(stmt.effect)
        if effect_type != T.STRING:
            raise self._error("animate() effect must be a string", stmt)
        for name, expr in stmt.named_args.items():
            arg_type = self._analyze_expr(expr)
            if name in ("delay", "duration"):
                if not T.can_coerce(arg_type, T.FLOAT):
                    raise self._error(f"animate() '{name}' must be numeric", expr)
            else:
                raise self._error(f"unknown animate() parameter '{name}'", expr)

    def _analyze_for(self, stmt: ForStmt) -> None:
        self._push_scope()
        if stmt.init:
            self._analyze_stmt(stmt.init)
        if stmt.cond:
            self._analyze_expr(stmt.cond)
        if stmt.update:
            self._analyze_stmt(stmt.update)
        self._analyze_block(stmt.body)
        self._pop_scope()

    def _analyze_if(self, stmt: IfStmt) -> None:
        cond_type = self._analyze_expr(stmt.cond)
        if cond_type != T.BOOL and not cond_type.is_numeric:
            raise self._error(f"if condition must be bool or numeric, got {cond_type}", stmt)
        self._push_scope()
        self._analyze_block(stmt.then_branch)
        self._pop_scope()
        if stmt.else_branch:
            if isinstance(stmt.else_branch, IfStmt):
                self._analyze_if(stmt.else_branch)
            else:
                self._push_scope()
                self._analyze_block(stmt.else_branch)
                self._pop_scope()

    # ----- expressions -----

    def _analyze_expr(self, expr) -> T.PPType:
        if isinstance(expr, Literal):
            return self._analyze_literal(expr)
        if isinstance(expr, Identifier):
            return self._analyze_identifier(expr)
        if isinstance(expr, BinaryExpr):
            return self._analyze_binary(expr)
        if isinstance(expr, UnaryExpr):
            return self._analyze_unary(expr)
        if isinstance(expr, CallExpr):
            return self._analyze_call(expr)
        if isinstance(expr, ConstructorExpr):
            return self._analyze_constructor(expr)
        if isinstance(expr, MemberExpr):
            return self._analyze_member(expr)
        if isinstance(expr, IndexExpr):
            return self._analyze_index(expr)
        raise self._error(f"unknown expression type: {type(expr).__name__}", expr)

    def _analyze_literal(self, lit: Literal) -> T.PPType:
        type_map = {"int": T.INT, "float": T.FLOAT, "string": T.STRING, "bool": T.BOOL}
        typ = type_map[lit.kind]
        return self._set_type(lit, typ)

    def _analyze_identifier(self, ident: Identifier) -> T.PPType:
        typ = self._scope.lookup(ident.name)
        if typ is None:
            raise self._error(f"undefined variable '{ident.name}'", ident)
        return self._set_type(ident, typ)

    def _analyze_binary(self, expr: BinaryExpr) -> T.PPType:
        left = self._analyze_expr(expr.left)
        right = self._analyze_expr(expr.right)

        if expr.op in ("&&", "||"):
            return self._set_type(expr, T.BOOL)

        if expr.op in ("==", "!=", "<", ">", "<=", ">="):
            return self._set_type(expr, T.BOOL)

        # Arithmetic: support scalar-vector ops
        if expr.op in ("+", "-", "*", "/", "%"):
            # vec op vec (same type)
            if left.is_vector and right.is_vector and left == right:
                return self._set_type(expr, left)
            # vec op scalar or scalar op vec
            if left.is_vector and right.is_numeric:
                return self._set_type(expr, left)
            if left.is_numeric and right.is_vector:
                return self._set_type(expr, right)
            # scalar op scalar
            common = T.common_type(left, right)
            if common and common.is_numeric:
                return self._set_type(expr, common)

        raise self._error(
            f"invalid operands to '{expr.op}': {left} and {right}", expr
        )

    def _analyze_unary(self, expr: UnaryExpr) -> T.PPType:
        operand = self._analyze_expr(expr.operand)
        if expr.op == "-":
            if operand.is_numeric or operand.is_vector:
                return self._set_type(expr, operand)
        if expr.op == "!":
            return self._set_type(expr, T.BOOL)
        raise self._error(f"invalid unary '{expr.op}' on {operand}", expr)

    def _analyze_call(self, expr: CallExpr) -> T.PPType:
        if isinstance(expr.callee, Identifier):
            name = expr.callee.name
            arg_types = [self._analyze_expr(a) for a in expr.args]
            # Check builtins first
            sig = resolve_builtin(name, arg_types)
            if sig:
                return self._set_type(expr, sig.return_type)
            # Check user-defined functions
            if hasattr(self, '_user_functions') and name in self._user_functions:
                param_types, ret_type = self._user_functions[name]
                if len(arg_types) != len(param_types):
                    raise self._error(
                        f"function '{name}' expects {len(param_types)} args, got {len(arg_types)}", expr
                    )
                for (pname, expected), actual in zip(param_types, arg_types):
                    if not T.can_coerce(actual, expected):
                        raise self._error(
                            f"argument '{pname}' of '{name}' expects {expected}, got {actual}", expr
                        )
                return self._set_type(expr, ret_type)
            raise self._error(
                f"no matching overload for '{name}' with args ({', '.join(str(t) for t in arg_types)})",
                expr,
            )
        raise self._error("only direct function calls are supported", expr)

    def _analyze_constructor(self, expr: ConstructorExpr) -> T.PPType:
        result_type = self._resolve_type_name(expr.type_name, expr)

        # Vector constructors: vec2(1,2), vec3(1,2,3), vec4(1,2,3,4)
        if result_type.is_vector:
            for arg in expr.args:
                arg_type = self._analyze_expr(arg)
                if not arg_type.is_numeric:
                    raise self._error(
                        f"vector constructor argument must be numeric, got {arg_type}", arg
                    )
            expected = result_type.vector_size
            if len(expr.args) != expected:
                raise self._error(
                    f"{expr.type_name} constructor takes {expected} arguments, got {len(expr.args)}",
                    expr,
                )
            return self._set_type(expr, result_type)

        # Shape constructors: circle(center: ..., radius: ..., color: ...)
        if result_type.is_shape:
            field_defs = T.SHAPE_FIELDS.get(result_type.kind, {})
            for arg in expr.args:
                self._analyze_expr(arg)
            for name, val_expr in expr.named_args.items():
                val_type = self._analyze_expr(val_expr)
                if name in field_defs:
                    expected_type = field_defs[name]
                    if not T.can_coerce(val_type, expected_type):
                        raise self._error(
                            f"shape field '{name}' expects {expected_type}, got {val_type}",
                            val_expr,
                        )
            return self._set_type(expr, result_type)

        raise self._error(f"cannot construct type '{expr.type_name}'", expr)

    def _analyze_member(self, expr: MemberExpr) -> T.PPType:
        obj_type = self._analyze_expr(expr.obj)

        # Vector swizzle
        if obj_type.is_vector:
            result = T.resolve_swizzle(obj_type, expr.member)
            if result is None:
                raise self._error(
                    f"invalid swizzle '.{expr.member}' on {obj_type}", expr
                )
            return self._set_type(expr, result)

        # Shape field access
        if obj_type.is_shape:
            fields = T.SHAPE_FIELDS.get(obj_type.kind, {})
            if expr.member in fields:
                return self._set_type(expr, fields[expr.member])
            raise self._error(
                f"shape type {obj_type} has no field '{expr.member}'", expr
            )

        raise self._error(f"cannot access member on type {obj_type}", expr)

    def _analyze_index(self, expr: IndexExpr) -> T.PPType:
        obj_type = self._analyze_expr(expr.obj)
        idx_type = self._analyze_expr(expr.index)
        if obj_type.is_vector and idx_type == T.INT:
            return self._set_type(expr, T.FLOAT)
        raise self._error(f"cannot index type {obj_type} with {idx_type}", expr)
