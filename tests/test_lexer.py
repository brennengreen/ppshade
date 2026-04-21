"""Tests for the pptxshader lexer."""

import pytest
from pptxshader.lexer import Lexer
from pptxshader.tokens import TokenKind
from pptxshader.errors import LexError


def lex(src: str) -> list:
    return Lexer(src).tokenize()


def kinds(src: str) -> list[TokenKind]:
    return [t.kind for t in lex(src)]


class TestBasicTokens:
    def test_empty(self):
        assert kinds("") == [TokenKind.EOF]

    def test_integer(self):
        tokens = lex("42")
        assert tokens[0].kind == TokenKind.INT_LIT
        assert tokens[0].value == "42"

    def test_float(self):
        tokens = lex("3.14")
        assert tokens[0].kind == TokenKind.FLOAT_LIT
        assert tokens[0].value == "3.14"

    def test_string(self):
        tokens = lex('"hello"')
        assert tokens[0].kind == TokenKind.STRING_LIT
        assert tokens[0].value == "hello"

    def test_keywords(self):
        kw = kinds("shader uniform for if else return emit animate")
        assert kw[:8] == [
            TokenKind.SHADER, TokenKind.UNIFORM, TokenKind.FOR,
            TokenKind.IF, TokenKind.ELSE, TokenKind.RETURN,
            TokenKind.EMIT, TokenKind.ANIMATE,
        ]

    def test_type_keywords(self):
        kw = kinds("float int vec2 vec3 vec4 bool void")
        assert kw[:7] == [
            TokenKind.FLOAT, TokenKind.INT, TokenKind.VEC2,
            TokenKind.VEC3, TokenKind.VEC4, TokenKind.BOOL, TokenKind.VOID,
        ]

    def test_operators(self):
        kw = kinds("+ - * / = == != < > <= >= && || !")
        assert kw[:14] == [
            TokenKind.PLUS, TokenKind.MINUS, TokenKind.STAR, TokenKind.SLASH,
            TokenKind.EQ, TokenKind.EQEQ, TokenKind.NEQ,
            TokenKind.LT, TokenKind.GT, TokenKind.LTE, TokenKind.GTE,
            TokenKind.AND, TokenKind.OR, TokenKind.NOT,
        ]

    def test_punctuation(self):
        kw = kinds("( ) { } [ ] , ; : @ .")
        assert kw[:11] == [
            TokenKind.LPAREN, TokenKind.RPAREN, TokenKind.LBRACE, TokenKind.RBRACE,
            TokenKind.LBRACKET, TokenKind.RBRACKET, TokenKind.COMMA,
            TokenKind.SEMICOLON, TokenKind.COLON, TokenKind.AT, TokenKind.DOT,
        ]

    def test_bool_literals(self):
        tokens = lex("true false")
        assert tokens[0].kind == TokenKind.BOOL_LIT
        assert tokens[0].value == "true"
        assert tokens[1].kind == TokenKind.BOOL_LIT
        assert tokens[1].value == "false"


class TestComments:
    def test_line_comment(self):
        assert kinds("42 // comment\n7") == [TokenKind.INT_LIT, TokenKind.INT_LIT, TokenKind.EOF]

    def test_block_comment(self):
        assert kinds("42 /* block */ 7") == [TokenKind.INT_LIT, TokenKind.INT_LIT, TokenKind.EOF]

    def test_unterminated_block_comment(self):
        with pytest.raises(LexError, match="unterminated"):
            lex("/* never closed")


class TestLocations:
    def test_line_tracking(self):
        tokens = lex("a\nb\nc")
        assert tokens[0].loc.line == 1
        assert tokens[1].loc.line == 2
        assert tokens[2].loc.line == 3

    def test_col_tracking(self):
        tokens = lex("abc def")
        assert tokens[0].loc.col == 1
        assert tokens[1].loc.col == 5


class TestEdgeCases:
    def test_string_escape(self):
        tokens = lex(r'"hello\nworld"')
        assert tokens[0].value == "hello\nworld"

    def test_unterminated_string(self):
        with pytest.raises(LexError, match="unterminated"):
            lex('"no end')

    def test_unexpected_char(self):
        with pytest.raises(LexError, match="unexpected"):
            lex("~")

    def test_dot_vs_float(self):
        # member access should not be confused with float
        tokens = lex("a.x")
        assert tokens[0].kind == TokenKind.IDENT
        assert tokens[1].kind == TokenKind.DOT
        assert tokens[2].kind == TokenKind.IDENT
