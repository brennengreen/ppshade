"""Recursive-descent parser: token stream → AST."""

from __future__ import annotations

from .ast_nodes import (
    AnimateStmt, AssignStmt, BinaryExpr, Block, CallExpr, ConstructorExpr,
    EmitStmt, ExprStmt, ForStmt, FXAnnotation, FunctionDecl, Identifier,
    IfStmt, IndexExpr, Literal, MemberExpr, Node, Param, PixelAnnotation,
    Program, ReturnStmt,
    ShaderDecl, ShapeAnnotation, UnaryExpr, UniformDecl, VarDecl,
)
from .errors import ParseError
from .tokens import TYPE_TOKENS, Token, TokenKind


class Parser:
    """Parses a token stream into an AST."""

    def __init__(self, tokens: list[Token]) -> None:
        self._tokens = tokens
        self._pos = 0

    # ----- helpers -----

    def _cur(self) -> Token:
        return self._tokens[self._pos]

    def _peek(self) -> TokenKind:
        return self._cur().kind

    def _at(self, *kinds: TokenKind) -> bool:
        return self._peek() in kinds

    def _advance(self) -> Token:
        tok = self._cur()
        if self._pos < len(self._tokens) - 1:
            self._pos += 1
        return tok

    def _expect(self, kind: TokenKind, msg: str | None = None) -> Token:
        if not self._at(kind):
            tok = self._cur()
            message = msg or f"expected {kind.name}, got {tok.kind.name} ({tok.value!r})"
            raise ParseError(message, tok.loc)
        return self._advance()

    def _is_type_token(self) -> bool:
        return self._at(*TYPE_TOKENS)

    def _type_name(self) -> str:
        """Consume and return a type name token."""
        if not self._is_type_token():
            tok = self._cur()
            raise ParseError(f"expected type name, got {tok.value!r}", tok.loc)
        return self._advance().value

    # ----- top-level -----

    def parse(self) -> Program:
        """Parse the complete program."""
        loc = self._cur().loc
        shaders: list[ShaderDecl] = []
        while not self._at(TokenKind.EOF):
            shaders.append(self._shader_decl())
        return Program(loc=loc, shaders=shaders)

    def _shader_decl(self) -> ShaderDecl:
        """Parse @pixel(...)/@shape shader <name> { ... }"""
        annotation = self._annotation()
        self._expect(TokenKind.SHADER, "expected 'shader' keyword after annotation")
        name_tok = self._expect(TokenKind.IDENT, "expected shader name")
        self._expect(TokenKind.LBRACE)

        uniforms: list[UniformDecl] = []
        functions: list[FunctionDecl] = []

        while not self._at(TokenKind.RBRACE, TokenKind.EOF):
            if self._at(TokenKind.UNIFORM):
                uniforms.append(self._uniform_decl())
            else:
                functions.append(self._function_decl())

        self._expect(TokenKind.RBRACE)
        return ShaderDecl(
            loc=annotation.loc, annotation=annotation,
            name=name_tok.value, uniforms=uniforms, functions=functions,
        )

    def _annotation(self) -> PixelAnnotation | ShapeAnnotation:
        """Parse @pixel(grid: WxH) or @shape."""
        at_tok = self._expect(TokenKind.AT)

        if self._at(TokenKind.PIXEL):
            self._advance()
            self._expect(TokenKind.LPAREN)
            self._expect(TokenKind.IDENT, "expected 'grid'")  # 'grid'
            self._expect(TokenKind.COLON)
            w_tok = self._expect(TokenKind.INT_LIT, "expected grid width")
            # The lexer produces "x10" as a single IDENT when grid is "10x10"
            x_tok = self._expect(TokenKind.IDENT, "expected 'x<height>' in grid dimensions")
            if not x_tok.value.startswith("x"):
                raise ParseError(f"expected 'x<height>' separator, got {x_tok.value!r}", x_tok.loc)
            h_str = x_tok.value[1:]
            if not h_str.isdigit():
                raise ParseError(f"expected integer height after 'x', got {h_str!r}", x_tok.loc)
            self._expect(TokenKind.RPAREN)
            return PixelAnnotation(loc=at_tok.loc, grid_w=int(w_tok.value), grid_h=int(h_str))

        if self._at(TokenKind.SHAPE):
            self._advance()
            return ShapeAnnotation(loc=at_tok.loc)

        if self._at(TokenKind.FX):
            self._advance()
            return FXAnnotation(loc=at_tok.loc)

        tok = self._cur()
        raise ParseError(f"expected 'pixel', 'shape', or 'fx' after @, got {tok.value!r}", tok.loc)

    def _uniform_decl(self) -> UniformDecl:
        """Parse: uniform <type> <name>;"""
        loc = self._expect(TokenKind.UNIFORM).loc
        type_name = self._type_name()
        name = self._expect(TokenKind.IDENT).value
        self._expect(TokenKind.SEMICOLON)
        return UniformDecl(loc=loc, type_name=type_name, name=name)

    def _function_decl(self) -> FunctionDecl:
        """Parse: <type> <name>(<params>) { ... }"""
        loc = self._cur().loc
        ret_type = self._type_name()
        name = self._expect(TokenKind.IDENT).value
        self._expect(TokenKind.LPAREN)

        params: list[Param] = []
        if not self._at(TokenKind.RPAREN):
            params.append(self._param())
            while self._at(TokenKind.COMMA):
                self._advance()
                params.append(self._param())
        self._expect(TokenKind.RPAREN)

        body = self._block()
        return FunctionDecl(loc=loc, return_type=ret_type, name=name, params=params, body=body)

    def _param(self) -> Param:
        loc = self._cur().loc
        type_name = self._type_name()
        name = self._expect(TokenKind.IDENT).value
        return Param(loc=loc, type_name=type_name, name=name)

    # ----- statements -----

    def _block(self) -> Block:
        loc = self._expect(TokenKind.LBRACE).loc
        stmts = []
        while not self._at(TokenKind.RBRACE, TokenKind.EOF):
            stmts.append(self._statement())
        self._expect(TokenKind.RBRACE)
        return Block(loc=loc, stmts=stmts)

    def _statement(self):
        """Parse a single statement."""
        if self._at(TokenKind.RETURN):
            return self._return_stmt()
        if self._at(TokenKind.EMIT):
            return self._emit_stmt()
        if self._at(TokenKind.ANIMATE):
            return self._animate_stmt()
        if self._at(TokenKind.FOR):
            return self._for_stmt()
        if self._at(TokenKind.IF):
            return self._if_stmt()
        if self._is_type_token():
            return self._var_decl()
        # Expression statement (or assignment)
        return self._expr_or_assign_stmt()

    def _return_stmt(self) -> ReturnStmt:
        loc = self._advance().loc  # consume 'return'
        value = None
        if not self._at(TokenKind.SEMICOLON):
            value = self._expression()
        self._expect(TokenKind.SEMICOLON)
        return ReturnStmt(loc=loc, value=value)

    def _emit_stmt(self) -> EmitStmt:
        loc = self._advance().loc  # consume 'emit'
        self._expect(TokenKind.LPAREN)
        value = self._expression()
        self._expect(TokenKind.RPAREN)
        self._expect(TokenKind.SEMICOLON)
        return EmitStmt(loc=loc, value=value)

    def _animate_stmt(self) -> AnimateStmt:
        loc = self._advance().loc  # consume 'animate'
        self._expect(TokenKind.LPAREN)
        target = self._expression()
        self._expect(TokenKind.COMMA)
        effect = self._expression()
        named_args: dict[str, any] = {}
        while self._at(TokenKind.COMMA):
            self._advance()
            name_tok = self._expect(TokenKind.IDENT)
            self._expect(TokenKind.COLON)
            val = self._expression()
            named_args[name_tok.value] = val
        self._expect(TokenKind.RPAREN)
        self._expect(TokenKind.SEMICOLON)
        return AnimateStmt(loc=loc, target=target, effect=effect, named_args=named_args)

    def _for_stmt(self) -> ForStmt:
        loc = self._advance().loc  # consume 'for'
        self._expect(TokenKind.LPAREN)

        # Init
        init = None
        if not self._at(TokenKind.SEMICOLON):
            if self._is_type_token():
                init = self._var_decl_no_semi()
            else:
                init = self._expr_or_assign_no_semi()
        self._expect(TokenKind.SEMICOLON)

        # Condition
        cond = None
        if not self._at(TokenKind.SEMICOLON):
            cond = self._expression()
        self._expect(TokenKind.SEMICOLON)

        # Update
        update = None
        if not self._at(TokenKind.RPAREN):
            update = self._expr_or_assign_no_semi()
        self._expect(TokenKind.RPAREN)

        body = self._block()
        return ForStmt(loc=loc, init=init, cond=cond, update=update, body=body)

    def _if_stmt(self) -> IfStmt:
        loc = self._advance().loc  # consume 'if'
        self._expect(TokenKind.LPAREN)
        cond = self._expression()
        self._expect(TokenKind.RPAREN)
        then_branch = self._block()
        else_branch = None
        if self._at(TokenKind.ELSE):
            self._advance()
            if self._at(TokenKind.IF):
                else_branch = self._if_stmt()
            else:
                else_branch = self._block()
        return IfStmt(loc=loc, cond=cond, then_branch=then_branch, else_branch=else_branch)

    def _var_decl(self) -> VarDecl:
        node = self._var_decl_no_semi()
        self._expect(TokenKind.SEMICOLON)
        return node

    def _var_decl_no_semi(self) -> VarDecl:
        loc = self._cur().loc
        type_name = self._type_name()
        name = self._expect(TokenKind.IDENT).value
        self._expect(TokenKind.EQ)
        init = self._expression()
        return VarDecl(loc=loc, type_name=type_name, name=name, init=init)

    def _expr_or_assign_stmt(self):
        node = self._expr_or_assign_no_semi()
        self._expect(TokenKind.SEMICOLON)
        return node

    def _expr_or_assign_no_semi(self):
        loc = self._cur().loc
        expr = self._expression()
        if self._at(TokenKind.EQ):
            self._advance()
            value = self._expression()
            return AssignStmt(loc=loc, target=expr, value=value)
        return ExprStmt(loc=loc, expr=expr) if not isinstance(expr, AssignStmt) else expr

    # ----- expressions (precedence climbing) -----

    def _expression(self):
        return self._or_expr()

    def _or_expr(self):
        left = self._and_expr()
        while self._at(TokenKind.OR):
            op = self._advance().value
            right = self._and_expr()
            left = BinaryExpr(loc=left.loc, op=op, left=left, right=right)
        return left

    def _and_expr(self):
        left = self._equality()
        while self._at(TokenKind.AND):
            op = self._advance().value
            right = self._equality()
            left = BinaryExpr(loc=left.loc, op=op, left=left, right=right)
        return left

    def _equality(self):
        left = self._comparison()
        while self._at(TokenKind.EQEQ, TokenKind.NEQ):
            op = self._advance().value
            right = self._comparison()
            left = BinaryExpr(loc=left.loc, op=op, left=left, right=right)
        return left

    def _comparison(self):
        left = self._additive()
        while self._at(TokenKind.LT, TokenKind.GT, TokenKind.LTE, TokenKind.GTE):
            op = self._advance().value
            right = self._additive()
            left = BinaryExpr(loc=left.loc, op=op, left=left, right=right)
        return left

    def _additive(self):
        left = self._multiplicative()
        while self._at(TokenKind.PLUS, TokenKind.MINUS):
            op = self._advance().value
            right = self._multiplicative()
            left = BinaryExpr(loc=left.loc, op=op, left=left, right=right)
        return left

    def _multiplicative(self):
        left = self._unary()
        while self._at(TokenKind.STAR, TokenKind.SLASH, TokenKind.PERCENT):
            op = self._advance().value
            right = self._unary()
            left = BinaryExpr(loc=left.loc, op=op, left=left, right=right)
        return left

    def _unary(self):
        if self._at(TokenKind.MINUS, TokenKind.NOT):
            tok = self._advance()
            operand = self._unary()
            return UnaryExpr(loc=tok.loc, op=tok.value, operand=operand)
        return self._postfix()

    def _postfix(self):
        expr = self._primary()
        while True:
            if self._at(TokenKind.DOT):
                self._advance()
                member = self._expect(TokenKind.IDENT, "expected member name after '.'").value
                expr = MemberExpr(loc=expr.loc, obj=expr, member=member)
            elif self._at(TokenKind.LBRACKET):
                self._advance()
                index = self._expression()
                self._expect(TokenKind.RBRACKET)
                expr = IndexExpr(loc=expr.loc, obj=expr, index=index)
            elif self._at(TokenKind.LPAREN) and isinstance(expr, Identifier):
                # Function call on identifier
                expr = self._call_args(expr)
            else:
                break
        return expr

    def _call_args(self, callee) -> CallExpr:
        """Parse (args, named: val, ...) after callee."""
        self._advance()  # consume (
        args = []
        named_args: dict[str, any] = {}
        if not self._at(TokenKind.RPAREN):
            self._parse_arg_list(args, named_args)
        self._expect(TokenKind.RPAREN)

        # If callee is an Identifier matching a type name, treat as constructor
        if isinstance(callee, Identifier) and callee.name in (
            "vec2", "vec3", "vec4", "circle", "rect", "line", "text",
        ):
            return ConstructorExpr(
                loc=callee.loc, type_name=callee.name,
                args=args, named_args=named_args,
            )
        return CallExpr(loc=callee.loc, callee=callee, args=args, named_args=named_args)

    def _parse_arg_list(self, args: list, named_args: dict) -> None:
        """Parse comma-separated positional and named arguments."""
        self._parse_one_arg(args, named_args)
        while self._at(TokenKind.COMMA):
            self._advance()
            if self._at(TokenKind.RPAREN):
                break  # trailing comma
            self._parse_one_arg(args, named_args)

    def _parse_one_arg(self, args: list, named_args: dict) -> None:
        """Parse a single argument — positional or named (name: expr)."""
        # Look ahead for name: pattern
        if self._at(TokenKind.IDENT) and self._pos + 1 < len(self._tokens):
            next_tok = self._tokens[self._pos + 1]
            if next_tok.kind == TokenKind.COLON:
                name = self._advance().value
                self._advance()  # consume :
                named_args[name] = self._expression()
                return
        args.append(self._expression())

    def _primary(self):
        tok = self._cur()

        if self._at(TokenKind.INT_LIT):
            self._advance()
            return Literal(loc=tok.loc, value=int(tok.value), kind="int")

        if self._at(TokenKind.FLOAT_LIT):
            self._advance()
            return Literal(loc=tok.loc, value=float(tok.value), kind="float")

        if self._at(TokenKind.STRING_LIT):
            self._advance()
            return Literal(loc=tok.loc, value=tok.value, kind="string")

        if self._at(TokenKind.BOOL_LIT):
            self._advance()
            return Literal(loc=tok.loc, value=tok.value == "true", kind="bool")

        if self._at(TokenKind.IDENT):
            self._advance()
            return Identifier(loc=tok.loc, name=tok.value)

        # Type names used as identifiers (constructors like vec2(...))
        if self._is_type_token():
            self._advance()
            return Identifier(loc=tok.loc, name=tok.value)

        if self._at(TokenKind.LPAREN):
            self._advance()
            expr = self._expression()
            self._expect(TokenKind.RPAREN)
            return expr

        raise ParseError(f"unexpected token {tok.value!r}", tok.loc)
