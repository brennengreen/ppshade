"""Type system definitions for pptxshader."""

from __future__ import annotations
from dataclasses import dataclass
from enum import Enum, auto


class TypeKind(Enum):
    VOID = auto()
    BOOL = auto()
    INT = auto()
    FLOAT = auto()
    VEC2 = auto()
    VEC3 = auto()
    VEC4 = auto()
    STRING = auto()
    # Shape types
    CIRCLE = auto()
    RECT = auto()
    LINE = auto()
    TEXT = auto()


@dataclass(frozen=True)
class PPType:
    """Represents a type in the pptxshader language."""
    kind: TypeKind

    def __str__(self) -> str:
        return self.kind.name.lower()

    @property
    def is_numeric(self) -> bool:
        return self.kind in (TypeKind.INT, TypeKind.FLOAT)

    @property
    def is_vector(self) -> bool:
        return self.kind in (TypeKind.VEC2, TypeKind.VEC3, TypeKind.VEC4)

    @property
    def is_shape(self) -> bool:
        return self.kind in (TypeKind.CIRCLE, TypeKind.RECT, TypeKind.LINE, TypeKind.TEXT)

    @property
    def vector_size(self) -> int:
        """Number of components for vector types."""
        return {TypeKind.VEC2: 2, TypeKind.VEC3: 3, TypeKind.VEC4: 4}.get(self.kind, 0)


# Singleton type instances
VOID = PPType(TypeKind.VOID)
BOOL = PPType(TypeKind.BOOL)
INT = PPType(TypeKind.INT)
FLOAT = PPType(TypeKind.FLOAT)
VEC2 = PPType(TypeKind.VEC2)
VEC3 = PPType(TypeKind.VEC3)
VEC4 = PPType(TypeKind.VEC4)
STRING = PPType(TypeKind.STRING)
CIRCLE = PPType(TypeKind.CIRCLE)
RECT = PPType(TypeKind.RECT)
LINE = PPType(TypeKind.LINE)
TEXT = PPType(TypeKind.TEXT)

# Map type name strings to PPType
TYPE_MAP: dict[str, PPType] = {
    "void": VOID, "bool": BOOL, "int": INT, "float": FLOAT,
    "vec2": VEC2, "vec3": VEC3, "vec4": VEC4, "string": STRING,
    "circle": CIRCLE, "rect": RECT, "line": LINE, "text": TEXT,
}

# Valid swizzle components and their indices
SWIZZLE_XYZW = {"x": 0, "y": 1, "z": 2, "w": 3}
SWIZZLE_RGBA = {"r": 0, "g": 1, "b": 2, "a": 3}
SWIZZLE_ALL = {**SWIZZLE_XYZW, **SWIZZLE_RGBA}

# Shape field names and their types
SHAPE_FIELDS: dict[TypeKind, dict[str, PPType]] = {
    TypeKind.CIRCLE: {"center": VEC2, "radius": FLOAT, "color": VEC4},
    TypeKind.RECT: {"pos": VEC2, "size": VEC2, "color": VEC4},
    TypeKind.LINE: {"start": VEC2, "end": VEC2, "color": VEC4, "width": FLOAT},
    TypeKind.TEXT: {"pos": VEC2, "content": STRING, "color": VEC4, "size": FLOAT},
}


def resolve_swizzle(base_type: PPType, swizzle: str) -> PPType | None:
    """Resolve a swizzle expression like .xy, .rgb, .x to its result type."""
    if not base_type.is_vector:
        return None
    max_components = base_type.vector_size
    # All characters must be valid swizzle chars
    if not all(c in SWIZZLE_ALL for c in swizzle):
        return None
    # All indices must be within range of the base type
    for c in swizzle:
        if SWIZZLE_ALL[c] >= max_components:
            return None
    # Result type depends on number of components
    size_map = {1: FLOAT, 2: VEC2, 3: VEC3, 4: VEC4}
    return size_map.get(len(swizzle))


def can_coerce(from_type: PPType, to_type: PPType) -> bool:
    """Check if from_type can be implicitly coerced to to_type."""
    if from_type == to_type:
        return True
    # int -> float promotion
    if from_type.kind == TypeKind.INT and to_type.kind == TypeKind.FLOAT:
        return True
    return False


def common_type(a: PPType, b: PPType) -> PPType | None:
    """Find the common type for a binary operation."""
    if a == b:
        return a
    if can_coerce(a, b):
        return b
    if can_coerce(b, a):
        return a
    return None
