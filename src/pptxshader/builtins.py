"""Built-in function registry for pptxshader."""

from __future__ import annotations
from dataclasses import dataclass

from . import types as T


@dataclass(frozen=True)
class BuiltinSig:
    """Signature of a built-in function."""
    name: str
    params: list[tuple[str, T.PPType]]  # (param_name, type)
    return_type: T.PPType
    variadic: bool = False  # If True, last param repeats


def _math1(name: str) -> list[BuiltinSig]:
    """Create float→float and vecN→vecN overloads for a math function."""
    return [
        BuiltinSig(name, [("x", T.FLOAT)], T.FLOAT),
        BuiltinSig(name, [("x", T.VEC2)], T.VEC2),
        BuiltinSig(name, [("x", T.VEC3)], T.VEC3),
        BuiltinSig(name, [("x", T.VEC4)], T.VEC4),
    ]


def _math2(name: str) -> list[BuiltinSig]:
    """Create (float,float)→float and (vecN,vecN)→vecN overloads."""
    return [
        BuiltinSig(name, [("x", T.FLOAT), ("y", T.FLOAT)], T.FLOAT),
        BuiltinSig(name, [("x", T.VEC2), ("y", T.VEC2)], T.VEC2),
        BuiltinSig(name, [("x", T.VEC3), ("y", T.VEC3)], T.VEC3),
        BuiltinSig(name, [("x", T.VEC4), ("y", T.VEC4)], T.VEC4),
    ]


# All built-in function signatures (with overloads flattened)
BUILTINS: list[BuiltinSig] = [
    # Trig
    *_math1("sin"), *_math1("cos"), *_math1("tan"),
    *_math1("asin"), *_math1("acos"), *_math1("atan"),
    # Arithmetic
    *_math1("abs"), *_math1("floor"), *_math1("ceil"),
    *_math1("fract"), *_math1("sqrt"),
    *_math2("mod"), *_math2("pow"), *_math2("min"), *_math2("max"),
    # Interpolation
    BuiltinSig("clamp", [("x", T.FLOAT), ("lo", T.FLOAT), ("hi", T.FLOAT)], T.FLOAT),
    BuiltinSig("clamp", [("x", T.VEC2), ("lo", T.VEC2), ("hi", T.VEC2)], T.VEC2),
    BuiltinSig("clamp", [("x", T.VEC3), ("lo", T.VEC3), ("hi", T.VEC3)], T.VEC3),
    BuiltinSig("clamp", [("x", T.VEC4), ("lo", T.VEC4), ("hi", T.VEC4)], T.VEC4),
    BuiltinSig("step", [("edge", T.FLOAT), ("x", T.FLOAT)], T.FLOAT),
    BuiltinSig("smoothstep", [("e0", T.FLOAT), ("e1", T.FLOAT), ("x", T.FLOAT)], T.FLOAT),
    BuiltinSig("mix", [("a", T.FLOAT), ("b", T.FLOAT), ("t", T.FLOAT)], T.FLOAT),
    BuiltinSig("mix", [("a", T.VEC2), ("b", T.VEC2), ("t", T.FLOAT)], T.VEC2),
    BuiltinSig("mix", [("a", T.VEC3), ("b", T.VEC3), ("t", T.FLOAT)], T.VEC3),
    BuiltinSig("mix", [("a", T.VEC4), ("b", T.VEC4), ("t", T.FLOAT)], T.VEC4),
    # Vector operations
    BuiltinSig("length", [("v", T.VEC2)], T.FLOAT),
    BuiltinSig("length", [("v", T.VEC3)], T.FLOAT),
    BuiltinSig("length", [("v", T.VEC4)], T.FLOAT),
    BuiltinSig("normalize", [("v", T.VEC2)], T.VEC2),
    BuiltinSig("normalize", [("v", T.VEC3)], T.VEC3),
    BuiltinSig("normalize", [("v", T.VEC4)], T.VEC4),
    BuiltinSig("dot", [("a", T.VEC2), ("b", T.VEC2)], T.FLOAT),
    BuiltinSig("dot", [("a", T.VEC3), ("b", T.VEC3)], T.FLOAT),
    BuiltinSig("dot", [("a", T.VEC4), ("b", T.VEC4)], T.FLOAT),
    # Color constructors
    BuiltinSig("hsv", [("h", T.FLOAT), ("s", T.FLOAT), ("v", T.FLOAT)], T.VEC4),
    BuiltinSig("rgb", [("r", T.FLOAT), ("g", T.FLOAT), ("b", T.FLOAT)], T.VEC4),
    BuiltinSig("rgba", [("r", T.FLOAT), ("g", T.FLOAT), ("b", T.FLOAT), ("a", T.FLOAT)], T.VEC4),
    # Type cast functions
    BuiltinSig("float", [("x", T.INT)], T.FLOAT),
    BuiltinSig("float", [("x", T.FLOAT)], T.FLOAT),
    BuiltinSig("int", [("x", T.FLOAT)], T.INT),
    BuiltinSig("int", [("x", T.INT)], T.INT),
    # Vec3 cross product
    BuiltinSig("cross", [("a", T.VEC3), ("b", T.VEC3)], T.VEC3),
    # Reflect
    BuiltinSig("reflect", [("i", T.VEC3), ("n", T.VEC3)], T.VEC3),
]

# Index by name for lookup
BUILTIN_MAP: dict[str, list[BuiltinSig]] = {}
for _sig in BUILTINS:
    BUILTIN_MAP.setdefault(_sig.name, []).append(_sig)


def resolve_builtin(name: str, arg_types: list[T.PPType]) -> BuiltinSig | None:
    """Find a matching overload for the given argument types."""
    overloads = BUILTIN_MAP.get(name, [])
    for sig in overloads:
        if len(sig.params) != len(arg_types):
            continue
        match = True
        for (_, expected), actual in zip(sig.params, arg_types):
            if not T.can_coerce(actual, expected):
                match = False
                break
        if match:
            return sig
    return None
