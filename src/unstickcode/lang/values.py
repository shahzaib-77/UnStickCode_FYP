"""Runtime value representations used by the virtual machine.

Numbers, strings, booleans and None are plain Python objects. Lists are a
``list`` subclass that carries a stable object id for the visualizer.
"""

from __future__ import annotations

import itertools
from typing import Any

_oids = itertools.count(1)


def next_oid() -> int:
    return next(_oids)


class UList(list):
    """An UnStick list: a Python list plus a stable id for visualization."""

    __slots__ = ("oid",)


def new_list(items=()) -> UList:
    lst = UList(items)
    lst.oid = next(_oids)
    return lst


class FunctionValue:
    __slots__ = ("name", "code", "oid")

    def __init__(self, name: str, code) -> None:
        self.name = name
        self.code = code
        self.oid = next(_oids)

    def __repr__(self) -> str:
        return f"<function {self.name}>"

    __str__ = __repr__


class BuiltinFunction:
    __slots__ = ("name", "impl")

    def __init__(self, name: str, impl) -> None:
        self.name = name
        self.impl = impl

    def __repr__(self) -> str:
        return f"<built-in function {self.name}>"

    __str__ = __repr__


class BuiltinType(BuiltinFunction):
    """A callable conversion that is also a type: int, float, str, bool, list."""

    __slots__ = ("type_name",)

    def __init__(self, name: str, impl) -> None:
        super().__init__(name, impl)
        self.type_name = name

    def __repr__(self) -> str:
        return f"<class '{self.type_name}'>"

    __str__ = __repr__


class TypeValue:
    """A non-callable type object returned by type(), e.g. NoneType or function."""

    __slots__ = ("type_name",)

    def __init__(self, type_name: str) -> None:
        self.type_name = type_name

    def __repr__(self) -> str:
        return f"<class '{self.type_name}'>"

    __str__ = __repr__


class SeqIter:
    """Iterator over a list, string or range that knows its position."""

    __slots__ = ("seq", "i")

    def __init__(self, seq) -> None:
        self.seq = seq
        self.i = -1


class _Unbound:
    __slots__ = ()

    def __repr__(self) -> str:
        return "<unbound>"


UNBOUND = _Unbound()

_TYPE_NAMES = {
    bool: "bool", int: "int", float: "float", str: "str", UList: "list", type(None): "NoneType",
    range: "range", FunctionValue: "function", BuiltinFunction: "builtin_function",
    BuiltinType: "type", TypeValue: "type",
}

_DESCRIPTIONS = {
    "int": "a whole number (int)",
    "float": "a decimal number (float)",
    "str": "text (str)",
    "bool": "a True/False value (bool)",
    "list": "a list",
    "NoneType": "None",
    "range": "a range",
    "function": "a function",
    "builtin_function": "a built-in function",
    "type": "a type",
}


def type_name(value: Any) -> str:
    return _TYPE_NAMES.get(type(value), type(value).__name__)


def describe(value: Any) -> str:
    """Beginner-friendly description of a value's type, e.g. 'text (str)'."""
    return _DESCRIPTIONS.get(type_name(value), type_name(value))


def is_number(value: Any) -> bool:
    t = type(value)
    return t is int or t is float or t is bool


def to_repr(value: Any) -> str:
    try:
        return repr(value)
    except ValueError:
        return "<a number too large to show>"


def to_str(value: Any) -> str:
    if type(value) is str:
        return value
    try:
        return str(value)
    except ValueError:
        return "<a number too large to show>"


def short_repr(value: Any, limit: int = 60) -> str:
    text = to_repr(value)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def to_python(value: Any, _seen: set[int] | None = None) -> Any:
    """Convert an UnStick value to plain Python data (lists become lists)."""
    t = type(value)
    if t is UList:
        if _seen is None:
            _seen = set()
        if id(value) in _seen:
            return "[...]"
        _seen.add(id(value))
        out = [to_python(v, _seen) for v in value]
        _seen.discard(id(value))
        return out
    if t in (FunctionValue, BuiltinFunction, BuiltinType, TypeValue):
        return repr(value)
    return value


def from_python(value: Any) -> Any:
    """Convert Python data (from tests or the grader) into UnStick values."""
    if isinstance(value, (list, tuple)) and not isinstance(value, UList):
        return new_list(from_python(v) for v in value)
    return value


def values_equal(a: Any, b: Any) -> bool:
    try:
        return bool(a == b)
    except Exception:  # pragma: no cover - defensive
        return False
