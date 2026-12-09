"""Bytecode definitions: opcodes, code objects and compiled programs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import Diagnostic

OPNAMES = [
    "NOP", "LOAD_CONST", "LOAD_FAST", "STORE_FAST", "LOAD_GLOBAL", "STORE_GLOBAL",
    "POP_TOP", "DUP_TOP", "DUP_TOP_TWO", "ROT_TWO", "ROT_THREE", "REVERSE",
    "BINARY_ADD", "BINARY_SUB", "BINARY_MUL", "BINARY_OP",
    "UNARY_NEG", "UNARY_POS", "UNARY_NOT", "COMPARE_OP",
    "JUMP", "POP_JUMP_IF_FALSE", "POP_JUMP_IF_TRUE", "JUMP_IF_FALSE_OR_POP", "JUMP_IF_TRUE_OR_POP",
    "BUILD_LIST", "SUBSCR", "STORE_SUBSCR", "SLICE", "GET_ITER", "FOR_ITER",
    "CALL", "CALL_METHOD", "RETURN_VALUE", "MAKE_FUNCTION", "HALT",
]

(
    NOP, LOAD_CONST, LOAD_FAST, STORE_FAST, LOAD_GLOBAL, STORE_GLOBAL,
    POP_TOP, DUP_TOP, DUP_TOP_TWO, ROT_TWO, ROT_THREE, REVERSE,
    BINARY_ADD, BINARY_SUB, BINARY_MUL, BINARY_OP,
    UNARY_NEG, UNARY_POS, UNARY_NOT, COMPARE_OP,
    JUMP, POP_JUMP_IF_FALSE, POP_JUMP_IF_TRUE, JUMP_IF_FALSE_OR_POP, JUMP_IF_TRUE_OR_POP,
    BUILD_LIST, SUBSCR, STORE_SUBSCR, SLICE, GET_ITER, FOR_ITER,
    CALL, CALL_METHOD, RETURN_VALUE, MAKE_FUNCTION, HALT,
) = range(len(OPNAMES))

JUMP_OPS = frozenset({JUMP, POP_JUMP_IF_FALSE, POP_JUMP_IF_TRUE, JUMP_IF_FALSE_OR_POP, JUMP_IF_TRUE_OR_POP})


@dataclass(eq=False)
class CodeObject:
    """Instructions for the module body or one function.

    Parallel arrays (one entry per instruction):
      ops / args    – opcode and operand
      lines         – line of the *statement* the instruction belongs to
      spans         – (line, col, end_line, end_col) of the expression, for errors
      stmt_start    – True for the first instruction of a statement
    """

    name: str
    params: list[str]
    varnames: list[str]
    first_line: int
    is_module: bool = False
    ops: list[int] = field(default_factory=list)
    args: list[Any] = field(default_factory=list)
    lines: list[int] = field(default_factory=list)
    spans: list[tuple[int, int, int, int]] = field(default_factory=list)
    stmt_start: list[bool] = field(default_factory=list)

    def __repr__(self) -> str:
        return f"<code {self.name} ({len(self.ops)} instructions)>"

    def first_statement_line(self) -> int:
        for index, start in enumerate(self.stmt_start):
            if start:
                return self.lines[index]
        return self.first_line

    def disassemble(self) -> str:
        out = [f"code {self.name}({', '.join(self.params)})  locals={self.varnames}"]
        for index, op in enumerate(self.ops):
            arg = self.args[index]
            if isinstance(arg, CodeObject):
                shown = f"<code {arg.name}>"
            elif isinstance(arg, tuple) and arg and callable(arg[-1]) and not isinstance(arg[-1], bool):
                shown = repr(arg[0])
            elif op in (LOAD_FAST, STORE_FAST):
                shown = f"{arg} ({self.varnames[arg]})"
            elif arg is None:
                shown = ""
            else:
                shown = repr(arg)
            marker = ">>" if self.stmt_start[index] else "  "
            out.append(f"{marker} {self.lines[index]:>4} {index:>5} {OPNAMES[op]:<22}{shown}")
        return "\n".join(out)


@dataclass(eq=False)
class Program:
    source: str
    module: CodeObject
    codes: list[CodeObject]
    first_assignment: dict[str, int]
    function_names: set[str]
    warnings: list[Diagnostic] = field(default_factory=list)

    def disassemble(self) -> str:
        return "\n\n".join(code.disassemble() for code in [self.module, *self.codes])
