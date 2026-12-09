"""Abstract syntax tree for UnStick programs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(eq=False)
class Node:
    line: int
    col: int
    end_line: int
    end_col: int


# ----------------------------------------------------------------- expressions
@dataclass(eq=False)
class Expr(Node):
    pass


@dataclass(eq=False)
class Constant(Expr):
    value: Any  # int, float, str, bool or None


@dataclass(eq=False)
class Name(Expr):
    id: str


@dataclass(eq=False)
class ListLit(Expr):
    elements: list[Expr]


@dataclass(eq=False)
class BinOp(Expr):
    op: str
    left: Expr
    right: Expr


@dataclass(eq=False)
class UnaryOp(Expr):
    op: str  # "-", "+", "not"
    operand: Expr


@dataclass(eq=False)
class BoolOp(Expr):
    op: str  # "and" | "or"
    values: list[Expr]


@dataclass(eq=False)
class Compare(Expr):
    left: Expr
    ops: list[str]
    comparators: list[Expr]


@dataclass(eq=False)
class Keyword:
    name: str
    value: Expr
    line: int
    col: int


@dataclass(eq=False)
class Call(Expr):
    func: Expr
    args: list[Expr]
    keywords: list[Keyword] = field(default_factory=list)


@dataclass(eq=False)
class Attribute(Expr):
    value: Expr
    attr: str


@dataclass(eq=False)
class Subscript(Expr):
    value: Expr
    index: Expr


@dataclass(eq=False)
class Slice(Expr):
    value: Expr
    lower: Expr | None
    upper: Expr | None
    step: Expr | None


# ------------------------------------------------------------------ statements
@dataclass(eq=False)
class Stmt(Node):
    pass


@dataclass(eq=False)
class ExprStmt(Stmt):
    value: Expr


@dataclass(eq=False)
class Assign(Stmt):
    targets: list[Expr]  # chained:  a = b = value
    value: Expr


@dataclass(eq=False)
class MultiAssign(Stmt):
    targets: list[Expr]  # a, b = x, y
    values: list[Expr]


@dataclass(eq=False)
class AugAssign(Stmt):
    target: Expr
    op: str  # "+", "-", ...
    value: Expr


@dataclass(eq=False)
class If(Stmt):
    test: Expr
    body: list[Stmt]
    orelse: list[Stmt]
    is_elif: bool = False


@dataclass(eq=False)
class While(Stmt):
    test: Expr
    body: list[Stmt]


@dataclass(eq=False)
class For(Stmt):
    target: Name
    iter: Expr
    body: list[Stmt]


@dataclass(eq=False)
class FunctionDef(Stmt):
    name: str
    params: list[str]
    body: list[Stmt]
    name_col: int = 0
    # filled in by semantic analysis
    locals: list[str] = field(default_factory=list)
    global_names: set[str] = field(default_factory=set)
    has_value_return: bool = False


@dataclass(eq=False)
class Return(Stmt):
    value: Expr | None


@dataclass(eq=False)
class Break(Stmt):
    pass


@dataclass(eq=False)
class Continue(Stmt):
    pass


@dataclass(eq=False)
class Pass(Stmt):
    pass


@dataclass(eq=False)
class Global(Stmt):
    names: list[str]


@dataclass(eq=False)
class Module:
    body: list[Stmt]


def iter_child_statements(stmt: Stmt) -> list[list[Stmt]]:
    """Blocks nested directly inside a statement."""
    if isinstance(stmt, If):
        return [stmt.body, stmt.orelse]
    if isinstance(stmt, (While, For, FunctionDef)):
        return [stmt.body]
    return []


def walk_expr(expr: Expr | None):
    """Yield ``expr`` and every sub-expression (pre-order)."""
    if expr is None:
        return
    stack: list[Expr] = [expr]
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, BinOp):
            stack.extend((node.right, node.left))
        elif isinstance(node, UnaryOp):
            stack.append(node.operand)
        elif isinstance(node, BoolOp):
            stack.extend(reversed(node.values))
        elif isinstance(node, Compare):
            stack.extend(reversed(node.comparators))
            stack.append(node.left)
        elif isinstance(node, Call):
            stack.extend(kw.value for kw in reversed(node.keywords))
            stack.extend(reversed(node.args))
            stack.append(node.func)
        elif isinstance(node, Attribute):
            stack.append(node.value)
        elif isinstance(node, Subscript):
            stack.extend((node.index, node.value))
        elif isinstance(node, Slice):
            for part in (node.step, node.upper, node.lower):
                if part is not None:
                    stack.append(part)
            stack.append(node.value)
        elif isinstance(node, ListLit):
            stack.extend(reversed(node.elements))


def statement_expressions(stmt: Stmt) -> list[Expr]:
    """Expressions that belong directly to a statement (not to nested blocks)."""
    if isinstance(stmt, ExprStmt):
        return [stmt.value]
    if isinstance(stmt, Assign):
        return [*stmt.targets, stmt.value]
    if isinstance(stmt, MultiAssign):
        return [*stmt.targets, *stmt.values]
    if isinstance(stmt, AugAssign):
        return [stmt.target, stmt.value]
    if isinstance(stmt, (If, While)):
        return [stmt.test]
    if isinstance(stmt, For):
        return [stmt.target, stmt.iter]
    if isinstance(stmt, Return):
        return [stmt.value] if stmt.value is not None else []
    return []


def walk_statements(body: list[Stmt], into_functions: bool = True):
    """Yield every statement in ``body`` recursively (pre-order)."""
    stack = list(reversed(body))
    while stack:
        stmt = stack.pop()
        yield stmt
        if isinstance(stmt, FunctionDef) and not into_functions:
            continue
        for block in reversed(iter_child_statements(stmt)):
            stack.extend(reversed(block))
