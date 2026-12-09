"""Tokenizer for UnStick source code.

Produces NAME/NUMBER/STRING/OP/KEYWORD tokens plus NEWLINE, INDENT and DEDENT
tokens that describe the block structure (like Python's tokenizer). Errors are
raised as :class:`CompileError` with beginner-friendly messages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .constants import KEYWORDS, UNSUPPORTED_KEYWORDS
from .errors import CompileError

NAME = "NAME"
NUMBER = "NUMBER"
STRING = "STRING"
OP = "OP"
KEYWORD = "KEYWORD"
NEWLINE = "NEWLINE"
INDENT = "INDENT"
DEDENT = "DEDENT"
EOF = "EOF"


@dataclass(slots=True)
class Token:
    type: str
    value: Any
    line: int
    col: int
    end_col: int

    def is_op(self, value: str) -> bool:
        return self.type == OP and self.value == value

    def is_kw(self, value: str) -> bool:
        return self.type == KEYWORD and self.value == value

    def describe(self) -> str:
        if self.type == NEWLINE:
            return "the end of the line"
        if self.type == EOF:
            return "the end of the program"
        if self.type == INDENT:
            return "an indented line"
        if self.type == DEDENT:
            return "the end of the block"
        if self.type == STRING:
            return "a piece of text"
        if self.type == NUMBER:
            return f"the number {self.value!r}"
        if self.type == NAME:
            return f"the name '{self.value}'"
        return f"'{self.value}'"


_KEYWORDS = frozenset(KEYWORDS)
_OPERATORS = (
    "**=", "//=", "**", "//", "==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "%=",
    "+", "-", "*", "/", "%", "<", ">", "=", "(", ")", "[", "]", ",", ":", ".", ";",
)
_OPEN = {"(": ")", "[": "]"}
_CLOSE = {")": "(", "]": "["}
_NUMBER_RE = re.compile(r"(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?")
_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", "'": "'", '"': '"', "r": "\r", "0": "\0"}
_SMART_DOUBLE = "\u201c\u201d\u201e\u201f\u00ab\u00bb"
_SMART_SINGLE = "\u2018\u2019\u201a\u201b"
_SPACE = " \t\f\u00a0"


def tokenize(source: str) -> list[Token]:
    return _Lexer(source).run()


class _Lexer:
    def __init__(self, source: str):
        text = source.replace("\r\n", "\n").replace("\r", "\n")
        if text.startswith("\ufeff"):
            text = text[1:]
        self.lines = text.split("\n")
        self.tokens: list[Token] = []
        self.indents = [0]
        self.brackets: list[tuple[str, int, int]] = []
        self.continuation = False

    # ------------------------------------------------------------------ driver
    def run(self) -> list[Token]:
        for lineno, line in enumerate(self.lines, start=1):
            self._scan_line(lineno, line)
        last = len(self.lines)
        if self.brackets:
            ch, line, col = self.brackets[-1]
            raise CompileError(
                "syntax.unclosed_bracket",
                f"This '{ch}' was never closed.",
                line, col, col + 1,
                hint=f"Add the matching '{_OPEN[ch]}'.",
            )
        if self.tokens and self.tokens[-1].type not in (NEWLINE,):
            self.tokens.append(Token(NEWLINE, None, last, len(self.lines[-1]), len(self.lines[-1])))
        while len(self.indents) > 1:
            self.indents.pop()
            self.tokens.append(Token(DEDENT, None, last + 1, 0, 0))
        self.tokens.append(Token(EOF, None, last + 1, 0, 0))
        return self.tokens

    def _scan_line(self, lineno: int, line: str) -> None:
        pos = 0
        n = len(line)
        if not self.brackets and not self.continuation:
            width = 0
            while pos < n and line[pos] in _SPACE:
                width = (width // 4 + 1) * 4 if line[pos] == "\t" else width + 1
                pos += 1
            if pos == n or line[pos] == "#":
                return
            self._indent(lineno, width, pos)
        self.continuation = False
        had_tokens = False
        while pos < n:
            ch = line[pos]
            if ch in _SPACE:
                pos += 1
                continue
            if ch == "#":
                break
            had_tokens = True
            if ch == "\\":
                if line[pos + 1:].strip() == "":
                    self.continuation = True
                    break
                raise CompileError(
                    "syntax.invalid_character",
                    "A backslash '\\' is only allowed at the very end of a line.",
                    lineno, pos, pos + 1,
                    hint="To continue a long line, wrap the expression in parentheses instead.",
                )
            if ch.isdigit() or (ch == "." and pos + 1 < n and line[pos + 1].isdigit()):
                pos = self._number(lineno, line, pos)
            elif ch.isalpha() or ch == "_":
                pos = self._name(lineno, line, pos)
            elif ch in "\"'":
                pos = self._string(lineno, line, pos)
            else:
                pos = self._operator(lineno, line, pos)
        if had_tokens and not self.brackets and not self.continuation:
            self.tokens.append(Token(NEWLINE, None, lineno, n, n))

    def _indent(self, lineno: int, width: int, pos: int) -> None:
        current = self.indents[-1]
        if width > current:
            self.indents.append(width)
            self.tokens.append(Token(INDENT, width, lineno, 0, pos))
        elif width < current:
            while self.indents[-1] > width:
                self.indents.pop()
                self.tokens.append(Token(DEDENT, None, lineno, 0, pos))
            if self.indents[-1] != width:
                raise CompileError(
                    "indent.mismatch",
                    "This line's indentation doesn't line up with any block above it.",
                    lineno, 0, pos,
                    hint="Line it up exactly with the statements of the block it belongs to (use multiples of 4 spaces).",
                )

    # ------------------------------------------------------------- token kinds
    def _number(self, lineno: int, line: str, pos: int) -> int:
        match = _NUMBER_RE.match(line, pos)
        assert match is not None
        text = match.group()
        end = match.end()
        n = len(line)
        if end < n and (line[end].isalnum() or line[end] == "_"):
            bad = end
            while bad < n and (line[bad].isalnum() or line[bad] == "_"):
                bad += 1
            word = line[pos:bad]
            hint = None
            if line[end].isalpha() and "." not in text and "e" not in text.lower():
                hint = f"If you meant multiplication, write {text} * {line[end:bad]}. Names can't start with a digit."
            raise CompileError("syntax.unexpected_token", f"'{word}' is not a valid number or name.",
                               lineno, pos, bad, hint=hint)
        if match.group(2) is None and "." not in text:
            if len(text) > 1 and text[0] == "0" and text.strip("0") != "":
                raise CompileError("syntax.unexpected_token", f"Whole numbers can't start with 0 (write {int(text)}, not {text}).",
                                   lineno, pos, end)
            value: Any = int(text)
        else:
            value = float(text)
        self.tokens.append(Token(NUMBER, value, lineno, pos, end))
        return end

    def _name(self, lineno: int, line: str, pos: int) -> int:
        n = len(line)
        end = pos + 1
        while end < n and (line[end].isalnum() or line[end] == "_"):
            end += 1
        word = line[pos:end]
        if end < n and line[end] in "\"'" and word.lower() in {"f", "r", "b", "u", "rb", "br", "fr", "rf"}:
            if "f" in word.lower():
                raise CompileError(
                    "syntax.unsupported_feature", "f-strings are not supported in UnStick.",
                    lineno, pos, end + 1,
                    hint='Join text with + and str(), e.g. "Total: " + str(total), or give print() several values: print("Total:", total).',
                )
            raise CompileError("syntax.unsupported_feature",
                               f"String prefixes like {word}'...' are not supported in UnStick.",
                               lineno, pos, end + 1, hint="Remove the letter before the quote.")
        if word in _KEYWORDS:
            self.tokens.append(Token(KEYWORD, word, lineno, pos, end))
        elif word in UNSUPPORTED_KEYWORDS:
            raise CompileError("syntax.unsupported_feature", f"'{word}' is not supported in UnStick.",
                               lineno, pos, end, hint=UNSUPPORTED_KEYWORDS[word])
        else:
            self.tokens.append(Token(NAME, word, lineno, pos, end))
        return end

    def _string(self, lineno: int, line: str, pos: int) -> int:
        quote = line[pos]
        if line.startswith(quote * 3, pos):
            raise CompileError(
                "syntax.unsupported_feature", "Triple-quoted strings are not supported in UnStick.",
                lineno, pos, pos + 3,
                hint="Use a normal string with \\n for new lines, or several print() calls. Use # for comments.",
            )
        n = len(line)
        i = pos + 1
        buf: list[str] = []
        while i < n:
            c = line[i]
            if c == "\\":
                if i + 1 >= n:
                    break
                esc = line[i + 1]
                buf.append(_ESCAPES.get(esc, "\\" + esc))
                i += 2
                continue
            if c == quote:
                self.tokens.append(Token(STRING, "".join(buf), lineno, pos, i + 1))
                return i + 1
            buf.append(c)
            i += 1
        hint = f"Add {quote} at the end of the text."
        if any(ch in line[pos:] for ch in _SMART_DOUBLE + _SMART_SINGLE):
            hint = "The closing quote looks like a curly quote. Replace it with a straight " + quote + "."
        raise CompileError("syntax.unterminated_string", "This text is missing its closing quote.",
                           lineno, pos, n, hint=hint)

    def _operator(self, lineno: int, line: str, pos: int) -> int:
        ch = line[pos]
        two = line[pos:pos + 2]
        if ch in _SMART_DOUBLE or ch in _SMART_SINGLE:
            straight = '"' if ch in _SMART_DOUBLE else "'"
            raise CompileError("syntax.invalid_character",
                               f"'{ch}' is a curly quote, which programs can't use.",
                               lineno, pos, pos + 1,
                               hint=f"Type a straight quote {straight} instead (this often happens when copying code from a document).")
        if two in ("++", "--") and self._prev_is_operand():
            rest = line[pos + 2:].split("#", 1)[0].strip()
            if rest == "":
                fix = "+= 1" if two == "++" else "-= 1"
                raise CompileError("syntax.increment_operator", f"UnStick has no '{two}' operator.",
                                   lineno, pos, pos + 2, hint=f"Write  x {fix}  instead.")
        if two == "&&":
            raise CompileError("syntax.unexpected_token", "Use the word 'and' instead of '&&'.", lineno, pos, pos + 2)
        if two == "||":
            raise CompileError("syntax.unexpected_token", "Use the word 'or' instead of '||'.", lineno, pos, pos + 2)
        if ch == "!" and two != "!=":
            raise CompileError("syntax.unexpected_token", "Use the word 'not' instead of '!'.", lineno, pos, pos + 1)
        if two == "=>":
            raise CompileError("syntax.unexpected_token", "'=>' is not an operator. Did you mean '>='?", lineno, pos, pos + 2)
        if two == "=<":
            raise CompileError("syntax.unexpected_token", "'=<' is not an operator. Did you mean '<='?", lineno, pos, pos + 2)
        if two == "->":
            raise CompileError("syntax.unsupported_feature", "Type hints like '->' are not supported in UnStick.",
                               lineno, pos, pos + 2, hint="Remove the '-> type' part of the function header.")
        if ch in "{}":
            raise CompileError("syntax.unsupported_feature",
                               "Curly braces { } are not used in UnStick (there are no dictionaries or sets).",
                               lineno, pos, pos + 1,
                               hint="Use a list [ ] to store several values. Blocks are made with ':' and indentation.")
        for op in _OPERATORS:
            if line.startswith(op, pos):
                end = pos + len(op)
                if op in _OPEN:
                    self.brackets.append((op, lineno, pos))
                elif op in _CLOSE:
                    self._close_bracket(op, lineno, pos)
                self.tokens.append(Token(OP, op, lineno, pos, end))
                return end
        raise CompileError("syntax.invalid_character", f"The character '{ch}' can't be used here.",
                           lineno, pos, pos + 1, hint=_char_hint(ch))

    def _close_bracket(self, ch: str, lineno: int, pos: int) -> None:
        if not self.brackets:
            raise CompileError("syntax.unmatched_bracket", f"There is no opening '{_CLOSE[ch]}' for this '{ch}'.",
                               lineno, pos, pos + 1, hint=f"Remove it, or add the missing '{_CLOSE[ch]}' earlier.")
        open_ch, oline, ocol = self.brackets[-1]
        if _OPEN[open_ch] != ch:
            where = "on this line" if oline == lineno else f"on line {oline}"
            raise CompileError("syntax.unmatched_bracket",
                               f"This '{ch}' doesn't match the '{open_ch}' opened {where}.",
                               lineno, pos, pos + 1, hint=f"Close the '{open_ch}' with '{_OPEN[open_ch]}' first.")
        self.brackets.pop()

    def _prev_is_operand(self) -> bool:
        if not self.tokens:
            return False
        prev = self.tokens[-1]
        return prev.type in (NAME, NUMBER) or (prev.type == OP and prev.value in (")", "]"))


def _char_hint(ch: str) -> str | None:
    if ch == "$":
        return "Variable names in UnStick don't need a '$'."
    if ch == "?":
        return "UnStick has no '?' operator. Use an if statement."
    if ch == "@":
        return "Decorators are not supported in UnStick."
    if ch == "`":
        return "Use ' or \" for text."
    if ch == "&":
        return "Use the word 'and'."
    if ch == "|":
        return "Use the word 'or'."
    if ch == "^":
        return "To raise to a power, use '**' (for example 2 ** 3)."
    return None
