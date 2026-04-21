"""Token type definitions for the pptxshader lexer."""

from __future__ import annotations
from dataclasses import dataclass
from enum import Enum, auto

from .errors import SourceLocation


class TokenKind(Enum):
    # Literals
    INT_LIT = auto()
    FLOAT_LIT = auto()
    STRING_LIT = auto()
    BOOL_LIT = auto()

    # Identifiers
    IDENT = auto()

    # Keywords
    SHADER = auto()
    UNIFORM = auto()
    FOR = auto()
    IF = auto()
    ELSE = auto()
    RETURN = auto()
    EMIT = auto()
    ANIMATE = auto()

    # Type keywords
    FLOAT = auto()
    INT = auto()
    VEC2 = auto()
    VEC3 = auto()
    VEC4 = auto()
    BOOL = auto()
    VOID = auto()
    CIRCLE = auto()
    RECT = auto()
    LINE = auto()
    TEXT = auto()

    # Annotations
    AT = auto()         # @
    PIXEL = auto()      # pixel (after @)
    SHAPE = auto()      # shape (after @)
    FX = auto()         # fx (after @)

    # Operators
    PLUS = auto()       # +
    MINUS = auto()      # -
    STAR = auto()       # *
    SLASH = auto()      # /
    PERCENT = auto()    # %
    EQ = auto()         # =
    EQEQ = auto()      # ==
    NEQ = auto()        # !=
    LT = auto()         # <
    GT = auto()         # >
    LTE = auto()        # <=
    GTE = auto()        # >=
    AND = auto()        # &&
    OR = auto()         # ||
    NOT = auto()        # !
    DOT = auto()        # .

    # Punctuation
    LPAREN = auto()     # (
    RPAREN = auto()     # )
    LBRACE = auto()     # {
    RBRACE = auto()     # }
    LBRACKET = auto()   # [
    RBRACKET = auto()   # ]
    COMMA = auto()      # ,
    SEMICOLON = auto()  # ;
    COLON = auto()      # :

    # Special
    EOF = auto()


# Maps keyword strings to their token kinds
KEYWORDS: dict[str, TokenKind] = {
    "shader": TokenKind.SHADER,
    "uniform": TokenKind.UNIFORM,
    "for": TokenKind.FOR,
    "if": TokenKind.IF,
    "else": TokenKind.ELSE,
    "return": TokenKind.RETURN,
    "emit": TokenKind.EMIT,
    "animate": TokenKind.ANIMATE,
    "float": TokenKind.FLOAT,
    "int": TokenKind.INT,
    "vec2": TokenKind.VEC2,
    "vec3": TokenKind.VEC3,
    "vec4": TokenKind.VEC4,
    "bool": TokenKind.BOOL,
    "void": TokenKind.VOID,
    "circle": TokenKind.CIRCLE,
    "rect": TokenKind.RECT,
    "line": TokenKind.LINE,
    "text": TokenKind.TEXT,
    "pixel": TokenKind.PIXEL,
    "shape": TokenKind.SHAPE,
    "fx": TokenKind.FX,
    "true": TokenKind.BOOL_LIT,
    "false": TokenKind.BOOL_LIT,
}

# Token kinds that represent type names
TYPE_TOKENS: set[TokenKind] = {
    TokenKind.FLOAT, TokenKind.INT, TokenKind.VEC2, TokenKind.VEC3,
    TokenKind.VEC4, TokenKind.BOOL, TokenKind.VOID,
    TokenKind.CIRCLE, TokenKind.RECT, TokenKind.LINE, TokenKind.TEXT,
}


@dataclass(frozen=True)
class Token:
    """A single lexical token."""
    kind: TokenKind
    value: str
    loc: SourceLocation

    def __repr__(self) -> str:
        return f"Token({self.kind.name}, {self.value!r}, {self.loc})"
