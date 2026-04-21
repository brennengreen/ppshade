"""Custom error types with source location tracking and rich diagnostics."""

from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class SourceLocation:
    """A position in source code."""
    line: int
    col: int
    filename: str = "<stdin>"

    def __str__(self) -> str:
        return f"{self.filename}:{self.line}:{self.col}"


class PPShaderError(Exception):
    """Base error for all pptxshader errors."""

    def __init__(self, message: str, loc: SourceLocation | None = None,
                 hint: str | None = None) -> None:
        self.loc = loc
        self.hint = hint
        parts = []
        if loc:
            parts.append(f"{loc}")
        parts.append(f"error: {message}")
        if hint:
            parts.append(f"  hint: {hint}")
        super().__init__("\n".join(parts))


class LexError(PPShaderError):
    """Error during lexical analysis."""
    pass


class ParseError(PPShaderError):
    """Error during parsing."""
    pass


class AnalysisError(PPShaderError):
    """Error during semantic analysis / type checking."""
    pass


class CompileError(PPShaderError):
    """Error during compilation to render operations."""
    pass


class RenderError(PPShaderError):
    """Error during PPTX rendering."""
    pass
