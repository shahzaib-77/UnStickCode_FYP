"""Built-in functions and methods of the UnStick language.

Every function receives ``(vm, args, kwargs)`` and raises
:class:`UnStickRuntimeError` with a beginner-friendly message on misuse.
"""

from __future__ import annotations

import difflib
from typing import Any

from .errors import UnStickRuntimeError
from .snapshot import Access
from .values import (
    BuiltinFunction, BuiltinType, FunctionValue, TypeValue, UList, describe, is_number, new_list,
    to_repr, to_str, type_name,
)


def _err(kind: str, message: str, detail: str = "", hint: str | None = None) -> UnStickRuntimeError:
    return UnStickRuntimeError(kind, message, detail, hint)


def _arity(name: str, args: list, low: int, high: int | None) -> None:
    n = len(args)
    if n < low or (high is not None and n > high):
        if high is None:
            need = f"at least {low} value{'s' if low != 1 else ''}"
        elif low == high:
            need = f"exactly {low} value{'s' if low != 1 else ''}" if low else "no values"
        else:
            need = f"{low} to {high} values"
        raise _err("TypeError", f"{name}() takes {need}, but {n} {'was' if n == 1 else 'were'} given.", "arg_count")


def check_len(vm, length: int) -> None:
    if length > vm.limits.max_collection_len:
        raise _err("MemoryLimitError",
                   f"This would create something with {length:,} items, more than the limit of "
                   f"{vm.limits.max_collection_len:,}.", "too_large",
                   "Check loops that keep adding items without stopping.")


# ------------------------------------------------------------------ functions
def b_print(vm, args, kwargs):
    sep, end = " ", "\n"
    if kwargs:
        if "sep" in kwargs:
            sep = kwargs["sep"]
            if sep is None:
                sep = " "
            elif type(sep) is not str:
                raise _err("TypeError", f"print(sep=...) needs text, not {describe(sep)}.", "bad_arg_type")
        if "end" in kwargs:
            end = kwargs["end"]
            if end is None:
                end = "\n"
            elif type(end) is not str:
                raise _err("TypeError", f"print(end=...) needs text, not {describe(end)}.", "bad_arg_type")
    vm.write(sep.join(to_str(a) for a in args) + end, printed=True)
    return None


def b_input(vm, args, kwargs):  # pragma: no cover - handled directly by the VM
    raise _err("TypeError", "input() must be called directly.", "not_callable")


def b_len(vm, args, kwargs):
    _arity("len", args, 1, 1)
    x = args[0]
    t = type(x)
    if t is str or t is UList or t is range:
        return len(x)
    hint = None
    if t is int:
        hint = "To count the digits of a number, use len(str(n))."
    elif x is None:
        hint = "This value is None. Did a function forget to return its result?"
    raise _err("TypeError", f"len() needs a list, text or range, but got {describe(x)}.", "bad_arg_type", hint)


def _parse_int_text(text: str):
    cleaned = text.strip()
    if cleaned and (cleaned.isdigit() or (cleaned[0] in "+-" and cleaned[1:].isdigit())):
        try:
            return int(cleaned)
        except ValueError as exc:  # too many digits
            raise _err("MemoryLimitError", "That number has too many digits.", "too_large") from exc
    return None


def b_int(vm, args, kwargs):
    _arity("int", args, 0, 1)
    if not args:
        return 0
    x = args[0]
    t = type(x)
    if t is int:
        return x
    if t is bool:
        return int(x)
    if t is float:
        if x != x or x in (float("inf"), float("-inf")):
            raise _err("ValueError", f"int() can't convert {to_repr(x)} to a whole number.", "bad_conversion")
        return int(x)
    if t is str:
        value = _parse_int_text(x)
        if value is not None:
            return value
        stripped = x.strip()
        if stripped == "":
            raise _err("ValueError", "int() got empty text, so there is no number to convert.", "bad_conversion",
                       "Did the input line stay empty? Check what was typed.")
        try:
            float(stripped)
            raise _err("ValueError", f"int() can't convert {to_repr(x)} directly because it has a decimal point.",
                       "bad_conversion", "Use float() for decimal numbers, or int(float(text)) to drop the decimals.")
        except ValueError:
            pass
        raise _err("ValueError", f"{to_repr(x)} is not a whole number, so int() can't convert it.", "bad_conversion",
                   "Make sure the text contains only digits, like '42'.")
    if x is None:
        raise _err("TypeError", "int() can't convert None.", "bad_conversion",
                   "Did a function forget to return its result?")
    raise _err("TypeError", f"int() can't convert {describe(x)}.", "bad_conversion")


def b_float(vm, args, kwargs):
    _arity("float", args, 0, 1)
    if not args:
        return 0.0
    x = args[0]
    t = type(x)
    if t is float:
        return x
    if t is int or t is bool:
        try:
            return float(x)
        except OverflowError as exc:
            raise _err("MemoryLimitError", "That number is too large for a decimal number.", "too_large") from exc
    if t is str:
        try:
            return float(x.strip())
        except ValueError:
            if x.strip() == "":
                raise _err("ValueError", "float() got empty text, so there is no number to convert.", "bad_conversion")
            raise _err("ValueError", f"{to_repr(x)} is not a number, so float() can't convert it.", "bad_conversion",
                       "Use digits with an optional decimal point, like '3.5'.") from None
    if x is None:
        raise _err("TypeError", "float() can't convert None.", "bad_conversion",
                   "Did a function forget to return its result?")
    raise _err("TypeError", f"float() can't convert {describe(x)}.", "bad_conversion")


def b_str(vm, args, kwargs):
    _arity("str", args, 0, 1)
    if not args:
        return ""
    text = to_str(args[0])
    check_len(vm, len(text))
    return text


def b_bool(vm, args, kwargs):
    _arity("bool", args, 0, 1)
    return bool(args[0]) if args else False


def b_abs(vm, args, kwargs):
    _arity("abs", args, 1, 1)
    x = args[0]
    if is_number(x):
        return abs(x)
    raise _err("TypeError", f"abs() needs a number, but got {describe(x)}.", "bad_arg_type", _number_hint(x))


def b_round(vm, args, kwargs):
    _arity("round", args, 1, 2)
    x = args[0]
    if not is_number(x):
        raise _err("TypeError", f"round() needs a number, but got {describe(x)}.", "bad_arg_type", _number_hint(x))
    if len(args) == 2:
        digits = args[1]
        if type(digits) is not int:
            raise _err("TypeError", "round(x, digits) needs a whole number of digits.", "bad_arg_type")
        return round(x, digits)
    return round(x)


def _iterable_items(name: str, x) -> list:
    t = type(x)
    if t is UList or t is range or t is str:
        return list(x)
    hint = "Did you mean range(n)?" if t is int else None
    raise _err("TypeError", f"{name}() needs a list, text or range, but got {describe(x)}.", "bad_arg_type", hint)


def _min_max(name: str, args, pick):
    if len(args) == 1:
        items = _iterable_items(name, args[0])
        if not items:
            raise _err("ValueError", f"{name}() of an empty list has no answer.", "empty_sequence",
                       f"Check that the list has items before calling {name}().")
    else:
        items = list(args)
    try:
        return pick(items)
    except TypeError:
        raise _err("TypeError", f"{name}() can't compare these values because they have different types.",
                   "compare_mismatch", "Make sure all values are numbers (or all are text).") from None


def b_min(vm, args, kwargs):
    _arity("min", args, 1, None)
    return _min_max("min", args, min)


def b_max(vm, args, kwargs):
    _arity("max", args, 1, None)
    return _min_max("max", args, max)


def b_sum(vm, args, kwargs):
    _arity("sum", args, 1, 1)
    items = _iterable_items("sum", args[0])
    total: Any = 0
    for index, item in enumerate(items):
        if not is_number(item):
            hint = "To join text, use ''.join(items)." if type(item) is str else None
            raise _err("TypeError", f"sum() can only add numbers, but item {index} is {describe(item)}.",
                       "bad_arg_type", hint)
        total = total + item
    return total


def b_range(vm, args, kwargs):
    _arity("range", args, 1, 3)
    for value in args:
        if type(value) is not int and type(value) is not bool:
            hint = None
            if type(value) is float:
                hint = "range() needs whole numbers. Use int(...) or // to get one."
            elif type(value) is str:
                hint = "This is text. Did you forget int() around input()?"
            raise _err("TypeError", f"range() needs whole numbers, but got {describe(value)}.", "bad_arg_type", hint)
    if len(args) == 3 and args[2] == 0:
        raise _err("ValueError", "range() step can't be 0.", "bad_argument")
    return range(*args)


def b_list(vm, args, kwargs):
    _arity("list", args, 0, 1)
    if not args:
        return new_list()
    x = args[0]
    t = type(x)
    if t is UList or t is str or t is range:
        check_len(vm, len(x))
        return new_list(x)
    hint = "Did you mean list(range(n))?" if t is int else None
    raise _err("TypeError", f"list() needs a list, text or range, but got {describe(x)}.", "bad_arg_type", hint)


def b_sorted(vm, args, kwargs):
    _arity("sorted", args, 1, 1)
    items = _iterable_items("sorted", args[0])
    try:
        return new_list(sorted(items))
    except TypeError:
        raise _err("TypeError", "sorted() can't order values of different types (for example numbers and text).",
                   "compare_mismatch") from None


_TYPE_OBJECTS: dict[str, Any] = {}


def b_type(vm, args, kwargs):
    _arity("type", args, 1, 1)
    name = type_name(args[0])
    obj = _TYPE_OBJECTS.get(name)
    if obj is None:
        obj = vm.builtins.get(name) if name in ("int", "float", "str", "bool", "list") else None
        if obj is None:
            obj = TypeValue(name)
        _TYPE_OBJECTS[name] = obj
    return obj


def b_chr(vm, args, kwargs):
    _arity("chr", args, 1, 1)
    x = args[0]
    if type(x) is not int:
        raise _err("TypeError", f"chr() needs a whole number, but got {describe(x)}.", "bad_arg_type")
    if not 0 <= x <= 0x10FFFF:
        raise _err("ValueError", f"chr() needs a number between 0 and 1114111, not {x}.", "bad_argument")
    return chr(x)


def b_ord(vm, args, kwargs):
    _arity("ord", args, 1, 1)
    x = args[0]
    if type(x) is not str or len(x) != 1:
        raise _err("TypeError", f"ord() needs a single character, but got {to_repr(x)}.", "bad_arg_type")
    return ord(x)


def _number_hint(x) -> str | None:
    if type(x) is str:
        return "This is text. Convert it with int(...) or float(...) first."
    if x is None:
        return "This value is None. Did a function forget to return its result?"
    return None


_CONVERSIONS = {"int": b_int, "float": b_float, "str": b_str, "bool": b_bool, "list": b_list}
_FUNCTIONS = {
    "print": b_print, "input": b_input, "len": b_len, "abs": b_abs, "round": b_round,
    "min": b_min, "max": b_max, "sum": b_sum, "range": b_range, "sorted": b_sorted,
    "type": b_type, "chr": b_chr, "ord": b_ord,
}


def make_builtins() -> dict[str, BuiltinFunction]:
    table: dict[str, BuiltinFunction] = {}
    for name, impl in _FUNCTIONS.items():
        table[name] = BuiltinFunction(name, impl)
    for name, impl in _CONVERSIONS.items():
        table[name] = BuiltinType(name, impl)
    return table


BUILTINS = make_builtins()
INPUT_BUILTIN = BUILTINS["input"]


# -------------------------------------------------------------------- methods
def _record(vm, lst: UList, index: int, mode: str, label: str) -> None:
    if vm.track_access:
        vm.accesses.append(Access(lst.oid, index, mode, label))


def m_append(vm, lst, args):
    _arity("append", args, 1, 1)
    check_len(vm, len(lst) + 1)
    lst.append(args[0])
    _record(vm, lst, len(lst) - 1, "write", "append")
    return None


def m_extend(vm, lst, args):
    _arity("extend", args, 1, 1)
    other = args[0]
    if type(other) not in (UList, range, str):
        raise _err("TypeError", f"extend() needs a list, but got {describe(other)}.", "bad_arg_type",
                   "To add one item, use append(x).")
    check_len(vm, len(lst) + len(other))
    start = len(lst)
    lst.extend(other)
    for index in range(start, min(len(lst), start + 50)):
        _record(vm, lst, index, "write", "extend")
    return None


def _index_arg(name: str, value) -> int:
    if type(value) is int or type(value) is bool:
        return int(value)
    raise _err("TypeError", f"{name}() needs a whole-number position, but got {describe(value)}.", "index_not_int")


def m_insert(vm, lst, args):
    _arity("insert", args, 2, 2)
    index = _index_arg("insert", args[0])
    check_len(vm, len(lst) + 1)
    lst.insert(index, args[1])
    real = max(0, min(len(lst) - 1, index if index >= 0 else len(lst) - 1 + index))
    _record(vm, lst, real, "write", "insert")
    return None


def m_pop(vm, lst, args):
    _arity("pop", args, 0, 1)
    if not lst:
        raise _err("IndexError", "pop() can't remove an item from an empty list.", "empty_sequence",
                   "Check that the list is not empty first, e.g. if len(items) > 0:")
    if args:
        index = _index_arg("pop", args[0])
        n = len(lst)
        if not -n <= index < n:
            raise _err("IndexError", f"pop({index}) is outside the list, which has {n} item{'s' if n != 1 else ''} "
                                     f"(positions 0 to {n - 1}).", "index_out_of_range")
        real = index if index >= 0 else n + index
        value = lst.pop(index)
    else:
        real = len(lst) - 1
        value = lst.pop()
    _record(vm, lst, real, "read", "pop")
    return value


def m_remove(vm, lst, args):
    _arity("remove", args, 1, 1)
    try:
        lst.remove(args[0])
    except ValueError:
        raise _err("ValueError", f"remove() can't find {to_repr(args[0])} in the list.", "not_found",
                   "Check with 'if x in items:' before removing.") from None
    return None


def m_index(vm, lst, args):
    _arity("index", args, 1, 1)
    try:
        return lst.index(args[0])
    except ValueError:
        raise _err("ValueError", f"index() can't find {to_repr(args[0])} in the list.", "not_found",
                   "Check with 'if x in items:' first.") from None


def m_count(vm, lst, args):
    _arity("count", args, 1, 1)
    return lst.count(args[0])


def m_reverse(vm, lst, args):
    _arity("reverse", args, 0, 0)
    lst.reverse()
    return None


def m_sort(vm, lst, args):
    _arity("sort", args, 0, 0)
    try:
        lst.sort()
    except TypeError:
        raise _err("TypeError", "sort() can't order values of different types (for example numbers and text).",
                   "compare_mismatch") from None
    return None


def m_clear(vm, lst, args):
    _arity("clear", args, 0, 0)
    lst.clear()
    return None


def m_copy(vm, lst, args):
    _arity("copy", args, 0, 0)
    return new_list(lst)


LIST_METHOD_IMPLS = {
    "append": m_append, "extend": m_extend, "insert": m_insert, "pop": m_pop, "remove": m_remove,
    "index": m_index, "count": m_count, "reverse": m_reverse, "sort": m_sort, "clear": m_clear,
    "copy": m_copy,
}


def _str_arg(method: str, value, what: str = "text") -> str:
    if type(value) is str:
        return value
    hint = "Convert it with str(...) first." if is_number(value) else None
    raise _err("TypeError", f"{method}() needs {what}, but got {describe(value)}.", "bad_arg_type", hint)


def s_upper(vm, s, args):
    _arity("upper", args, 0, 0)
    return s.upper()


def s_lower(vm, s, args):
    _arity("lower", args, 0, 0)
    return s.lower()


def s_strip(vm, s, args):
    _arity("strip", args, 0, 1)
    return s.strip(_str_arg("strip", args[0]) if args else None)


def s_lstrip(vm, s, args):
    _arity("lstrip", args, 0, 1)
    return s.lstrip(_str_arg("lstrip", args[0]) if args else None)


def s_rstrip(vm, s, args):
    _arity("rstrip", args, 0, 1)
    return s.rstrip(_str_arg("rstrip", args[0]) if args else None)


def s_split(vm, s, args):
    _arity("split", args, 0, 1)
    sep = None
    if args and args[0] is not None:
        sep = _str_arg("split", args[0])
        if sep == "":
            raise _err("ValueError", "split() can't split on empty text.", "bad_argument",
                       "To get the characters, use list(text).")
    return new_list(s.split(sep))


def s_join(vm, s, args):
    _arity("join", args, 1, 1)
    items = args[0]
    if type(items) not in (UList, range, str):
        raise _err("TypeError", f"join() needs a list of text, but got {describe(items)}.", "bad_arg_type")
    for index, item in enumerate(items):
        if type(item) is not str:
            raise _err("TypeError", f"join() needs a list of text, but item {index} is {describe(item)}.",
                       "bad_arg_type", "Convert numbers with str(...) first.")
    result = s.join(items)
    check_len(vm, len(result))
    return result


def s_replace(vm, s, args):
    _arity("replace", args, 2, 2)
    result = s.replace(_str_arg("replace", args[0]), _str_arg("replace", args[1]))
    check_len(vm, len(result))
    return result


def s_find(vm, s, args):
    _arity("find", args, 1, 1)
    return s.find(_str_arg("find", args[0]))


def s_count(vm, s, args):
    _arity("count", args, 1, 1)
    return s.count(_str_arg("count", args[0]))


def s_startswith(vm, s, args):
    _arity("startswith", args, 1, 1)
    return s.startswith(_str_arg("startswith", args[0]))


def s_endswith(vm, s, args):
    _arity("endswith", args, 1, 1)
    return s.endswith(_str_arg("endswith", args[0]))


def _no_arg(name, fn):
    def method(vm, s, args):
        _arity(name, args, 0, 0)
        return fn(s)
    return method


STRING_METHOD_IMPLS = {
    "upper": s_upper, "lower": s_lower, "strip": s_strip, "lstrip": s_lstrip, "rstrip": s_rstrip,
    "split": s_split, "join": s_join, "replace": s_replace, "find": s_find, "count": s_count,
    "startswith": s_startswith, "endswith": s_endswith,
    "isdigit": _no_arg("isdigit", str.isdigit), "isalpha": _no_arg("isalpha", str.isalpha),
    "isupper": _no_arg("isupper", str.isupper), "islower": _no_arg("islower", str.islower),
    "isspace": _no_arg("isspace", str.isspace), "capitalize": _no_arg("capitalize", str.capitalize),
    "title": _no_arg("title", str.title),
}

_LIST_HINTS = {
    "add": "Use append(x) to add an item to a list.",
    "push": "Use append(x) to add an item to a list.",
    "length": "Use len(items) to get the length.",
    "size": "Use len(items) to get the size.",
    "len": "Use len(items) to get the length.",
    "upper": "upper() works on text, not lists.",
    "lower": "lower() works on text, not lists.",
    "split": "split() works on text, not lists.",
    "join": "join() is called on the separator text: ', '.join(items).",
}
_STR_HINTS = {
    "append": "Text can't be changed. Build a new string with +, e.g. text = text + 'x'.",
    "reverse": "Text can't be reversed in place. Use slicing: text[::-1].",
    "sort": "Use sorted(text) to get a sorted list of characters.",
    "pop": "Text can't be changed. Use slicing, e.g. text[:-1] drops the last character.",
    "remove": "Text can't be changed. Use replace(old, '') to remove parts.",
    "length": "Use len(text) to get the length.",
    "len": "Use len(text) to get the length.",
    "size": "Use len(text) to get the length.",
    "index": "For text, use find(sub), which returns -1 when it is missing.",
}


def call_method(vm, obj, name: str, args: list):
    t = type(obj)
    if t is UList:
        impl = LIST_METHOD_IMPLS.get(name)
        if impl is not None:
            return impl(vm, obj, args)
        hint = _LIST_HINTS.get(name) or _suggest(name, LIST_METHOD_IMPLS)
        raise _err("AttributeError", f"Lists don't have a method called '{name}'.", "unknown_method", hint)
    if t is str:
        impl = STRING_METHOD_IMPLS.get(name)
        if impl is not None:
            return impl(vm, obj, args)
        hint = _STR_HINTS.get(name) or _suggest(name, STRING_METHOD_IMPLS)
        raise _err("AttributeError", f"Text (str) doesn't have a method called '{name}'.", "unknown_method", hint)
    if obj is None:
        raise _err("AttributeError", f"None has no method '{name}'.", "none_value",
                   "This value is None. Methods like sort() and append() change the list and return None, "
                   "so don't write items = items.sort(). Also check that your functions return a value.")
    if t is FunctionValue or isinstance(obj, BuiltinFunction):
        raise _err("AttributeError", f"A function has no method '{name}'.", "unknown_method",
                   "Did you forget the parentheses when calling the function?")
    raise _err("AttributeError", f"{describe(obj).capitalize()} has no method '{name}'.", "unknown_method",
               "Methods like this one work on lists or text." if name in LIST_METHOD_IMPLS or name in STRING_METHOD_IMPLS else None)


def _suggest(name: str, options) -> str | None:
    close = difflib.get_close_matches(name, sorted(options), n=1, cutoff=0.6)
    return f"Did you mean '{close[0]}'?" if close else None
