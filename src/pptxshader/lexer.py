"""Lexer: converts .ppshader source text into a token stream."""

from __future__ import annotations

from .errors import LexError, SourceLocation
from .tokens import KEYWORDS, Token, TokenKind


class Lexer:
    """Tokenizes pptxshader source code."""

    def __init__(self, source: str, filename: str = "<stdin>") -> None:
        self._src = source
        self._filename = filename
        self._pos = 0
        self._line = 1
        self._col = 1
        self._tokens: list[Token] = []

    def _loc(self) -> SourceLocation:
        return SourceLocation(self._line, self._col, self._filename)

    def _peek(self) -> str:
        if self._pos >= len(self._src):
            return "\0"
        return self._src[self._pos]

    def _peek_next(self) -> str:
        if self._pos + 1 >= len(self._src):
            return "\0"
        return self._src[self._pos + 1]

    def _advance(self) -> str:
        ch = self._src[self._pos]
        self._pos += 1
        if ch == "\n":
            self._line += 1
            self._col = 1
        else:
            self._col += 1
        return ch

    def _skip_whitespace(self) -> None:
        while self._pos < len(self._src) and self._peek() in " \t\r\n":
            self._advance()

    def _skip_line_comment(self) -> None:
        while self._pos < len(self._src) and self._peek() != "\n":
            self._advance()

    def _skip_block_comment(self) -> None:
        loc = self._loc()
        self._advance()  # skip *
        while self._pos < len(self._src):
            if self._peek() == "*" and self._peek_next() == "/":
                self._advance()
                self._advance()
                return
            self._advance()
        raise LexError("unterminated block comment", loc)

    def _read_string(self) -> Token:
        loc = self._loc()
        quote = self._advance()  # opening "
        value: list[str] = []
        while self._pos < len(self._src) and self._peek() != quote:
            if self._peek() == "\n":
                raise LexError("unterminated string literal", loc)
            if self._peek() == "\\":
                self._advance()
                esc = self._advance()
                esc_map = {"n": "\n", "t": "\t", "\\": "\\", '"': '"'}
                value.append(esc_map.get(esc, esc))
            else:
                value.append(self._advance())
        if self._pos >= len(self._src):
            raise LexError("unterminated string literal", loc)
        self._advance()  # closing "
        return Token(TokenKind.STRING_LIT, "".join(value), loc)

    def _read_number(self) -> Token:
        loc = self._loc()
        start = self._pos
        has_dot = False
        while self._pos < len(self._src) and (self._peek().isdigit() or self._peek() == "."):
            if self._peek() == ".":
                if has_dot:
                    break
                if not self._peek_next().isdigit():
                    break  # dot is member access, not decimal
                has_dot = True
            self._advance()
        text = self._src[start:self._pos]
        kind = TokenKind.FLOAT_LIT if has_dot else TokenKind.INT_LIT
        return Token(kind, text, loc)

    def _read_ident_or_keyword(self) -> Token:
        loc = self._loc()
        start = self._pos
        while self._pos < len(self._src) and (self._peek().isalnum() or self._peek() == "_"):
            self._advance()
        text = self._src[start:self._pos]
        kind = KEYWORDS.get(text, TokenKind.IDENT)
        return Token(kind, text, loc)

    def _make(self, kind: TokenKind, value: str) -> Token:
        loc = self._loc()
        for _ in value:
            self._advance()
        return Token(kind, value, loc)

    def tokenize(self) -> list[Token]:
        """Tokenize the entire source and return a list of tokens."""
        self._tokens = []
        while self._pos < len(self._src):
            self._skip_whitespace()
            if self._pos >= len(self._src):
                break

            ch = self._peek()

            # Comments
            if ch == "/" and self._peek_next() == "/":
                self._advance()
                self._advance()
                self._skip_line_comment()
                continue
            if ch == "/" and self._peek_next() == "*":
                self._advance()
                self._skip_block_comment()
                continue

            # String literals
            if ch == '"':
                self._tokens.append(self._read_string())
                continue

            # Numbers
            if ch.isdigit():
                self._tokens.append(self._read_number())
                continue

            # Identifiers and keywords
            if ch.isalpha() or ch == "_":
                self._tokens.append(self._read_ident_or_keyword())
                continue

            # Two-character operators
            two = ch + self._peek_next()
            if two == "==":
                self._tokens.append(self._make(TokenKind.EQEQ, "=="))
                continue
            if two == "!=":
                self._tokens.append(self._make(TokenKind.NEQ, "!="))
                continue
            if two == "<=":
                self._tokens.append(self._make(TokenKind.LTE, "<="))
                continue
            if two == ">=":
                self._tokens.append(self._make(TokenKind.GTE, ">="))
                continue
            if two == "&&":
                self._tokens.append(self._make(TokenKind.AND, "&&"))
                continue
            if two == "||":
                self._tokens.append(self._make(TokenKind.OR, "||"))
                continue

            # Single-character tokens
            single_map: dict[str, TokenKind] = {
                "@": TokenKind.AT,
                "+": TokenKind.PLUS,
                "-": TokenKind.MINUS,
                "*": TokenKind.STAR,
                "/": TokenKind.SLASH,
                "%": TokenKind.PERCENT,
                "=": TokenKind.EQ,
                "<": TokenKind.LT,
                ">": TokenKind.GT,
                "!": TokenKind.NOT,
                ".": TokenKind.DOT,
                "(": TokenKind.LPAREN,
                ")": TokenKind.RPAREN,
                "{": TokenKind.LBRACE,
                "}": TokenKind.RBRACE,
                "[": TokenKind.LBRACKET,
                "]": TokenKind.RBRACKET,
                ",": TokenKind.COMMA,
                ";": TokenKind.SEMICOLON,
                ":": TokenKind.COLON,
            }
            if ch in single_map:
                self._tokens.append(self._make(single_map[ch], ch))
                continue

            raise LexError(
                f"unexpected character {ch!r}",
                self._loc(),
                hint="remove this character or check for encoding issues",
            )

        self._tokens.append(Token(TokenKind.EOF, "", self._loc()))
        return self._tokens
