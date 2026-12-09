"""Fast, error-tolerant single-line tokenizer used for syntax highlighting.

The real lexer stops at the first error; the editor needs colours for
half-typed code, so this module never raises.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .constants import BUILTIN_FUNCTIONS, CONSTANT_KEYWORDS, KEYWORDS, UNSUPPORTED_KEYWORDS


@dataclass(frozen=True)
class HighlightToken:
    start: int
    length: int
    kind: str  # keyword, builtin, function, string, number, constant, comment, operator, bracket, name, error


_TOKEN_RE = re.compile(
    r"""
    (?P<comment>\#.*$)
  | (?P<string>(?:[fFrRbB]{1,2})?(?:"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?))
  | (?P<number>(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<operator>\*\*=?|//=?|==|!=|<=|>=|[-+*/%]=?|[<>=.,:])
  | (?P<bracket>[()\[\]{}])
  | (?P<space>\s+)
  | (?P<error>\S)
    """,
    re.VERBOSE,
)

_KEYWORDS = frozenset(KEYWORDS) - frozenset(CONSTANT_KEYWORDS)
_CONSTANTS = frozenset(CONSTANT_KEYWORDS)
_BUILTINS = frozenset(BUILTIN_FUNCTIONS)
_RESERVED = frozenset(UNSUPPORTED_KEYWORDS)


def highlight_line(text: str) -> list[HighlightToken]:
    """Split one line of source into coloured tokens.

    Names directly after ``def`` and names followed by ``(`` are reported as
    ``function`` (unless they are built-ins).
    """
    tokens: list[HighlightToken] = []
    prev_name: str | None = None
    for match in _TOKEN_RE.finditer(text):
        kind = match.lastgroup or "error"
        start, end = match.span()
        if kind == "space":
            continue
        value = match.group()
        if kind == "string":
            # an f-string prefix is highlighted as an error so students notice it
            if value[0] in "fF" and len(value) > 1 and value[1] in "\"'":
                tokens.append(HighlightToken(start, 1, "error"))
                start += 1
            elif value[0] in "rRbB" and len(value) > 1 and value[1] in "\"'":
                tokens.append(HighlightToken(start, 1, "error"))
                start += 1
            tokens.append(HighlightToken(start, end - start, "string"))
            prev_name = None
            continue
        if kind == "name":
            if value in _CONSTANTS:
                kind = "constant"
            elif value in _KEYWORDS:
                kind = "keyword"
            elif value in _RESERVED:
                kind = "error"
            elif prev_name == "def":
                kind = "function"
            elif value in _BUILTINS and _followed_by_paren(text, end):
                kind = "builtin"
            elif _followed_by_paren(text, end):
                kind = "function"
            else:
                kind = "name"
            prev_name = value
        else:
            prev_name = None
        tokens.append(HighlightToken(start, end - start, kind))
    return tokens


def _followed_by_paren(text: str, pos: int) -> bool:
    n = len(text)
    while pos < n and text[pos] in " \t":
        pos += 1
    return pos < n and text[pos] == "("
