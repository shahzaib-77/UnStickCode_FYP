"""Names that are part of the UnStick language (used by the compiler and the IDE)."""

from __future__ import annotations

KEYWORDS: tuple[str, ...] = (
    "and", "break", "continue", "def", "elif", "else", "False", "for", "global",
    "if", "in", "None", "not", "or", "pass", "return", "True", "while",
)

CONSTANT_KEYWORDS: tuple[str, ...] = ("True", "False", "None")

# Python keywords that UnStick reserves so students get a clear message.
UNSUPPORTED_KEYWORDS: dict[str, str] = {
    "class": "Classes are not part of UnStick. Use functions and lists instead.",
    "import": "UnStick programs are a single file, so there is no 'import'. All built-in functions are always available.",
    "from": "UnStick programs are a single file, so there is no 'from ... import'.",
    "try": "UnStick has no try/except. Check values with 'if' before using them.",
    "except": "UnStick has no try/except. Check values with 'if' before using them.",
    "finally": "UnStick has no try/finally.",
    "with": "UnStick has no 'with' statement.",
    "lambda": "UnStick has no lambda. Define a function with 'def' instead.",
    "yield": "UnStick has no generators. Build a list and return it instead.",
    "async": "UnStick has no async code.",
    "await": "UnStick has no async code.",
    "del": "UnStick has no 'del'. Use list.pop() or list.remove() to remove items.",
    "assert": "UnStick has no 'assert'. Use 'if' and print a message instead.",
    "raise": "UnStick has no exceptions to raise. Print a message or return a special value instead.",
    "is": "UnStick has no 'is' operator. Use '==' to compare values.",
    "nonlocal": "UnStick has no nested-function scopes. Pass values as parameters instead.",
    "as": "UnStick has no 'as' keyword.",
}

BUILTIN_FUNCTIONS: tuple[str, ...] = (
    "print", "input", "len", "int", "float", "str", "bool", "abs", "round",
    "min", "max", "sum", "range", "list", "sorted", "type", "chr", "ord",
)

LIST_METHODS: tuple[str, ...] = (
    "append", "extend", "insert", "pop", "remove", "index", "count",
    "reverse", "sort", "clear", "copy",
)

STRING_METHODS: tuple[str, ...] = (
    "upper", "lower", "strip", "lstrip", "rstrip", "split", "join", "replace", "find", "count",
    "startswith", "endswith", "isdigit", "isalpha", "isupper", "islower", "isspace",
    "capitalize", "title",
)

TYPE_NAMES: tuple[str, ...] = ("int", "float", "str", "bool", "list")
