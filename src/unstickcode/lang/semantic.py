"""Scope resolution and beginner-oriented static checks.

Runs after parsing and before code generation. It decides which names are
local to each function (Python rules), reports compile-time errors that would
certainly fail at run time (undefined names, wrong argument counts, misplaced
return/break) and produces helpful warnings.
"""

from __future__ import annotations

import difflib

from .constants import BUILTIN_FUNCTIONS, KEYWORDS, LIST_METHODS, STRING_METHODS
from .errors import Diagnostic
from .nodes import (
    Assign, Attribute, AugAssign, BinOp, BoolOp, Break, Call, Compare, Constant, Continue, Expr,
    ExprStmt, For, FunctionDef, Global, If, ListLit, Module, MultiAssign, Name, Pass, Return, Slice,
    Stmt, Subscript, UnaryOp, While, walk_expr, walk_statements,
)

BUILTIN_ARITY: dict[str, tuple[int, int | None]] = {
    "print": (0, None), "input": (0, 1), "len": (1, 1), "int": (0, 1), "float": (0, 1),
    "str": (0, 1), "bool": (0, 1), "abs": (1, 1), "round": (1, 2), "min": (1, None),
    "max": (1, None), "sum": (1, 1), "range": (1, 3), "list": (0, 1), "sorted": (1, 1),
    "type": (1, 1), "chr": (1, 1), "ord": (1, 1),
}

EXTRA_STRING_METHODS = ("lstrip", "rstrip", "isupper", "islower", "isspace")
ALL_METHODS = frozenset(LIST_METHODS) | frozenset(STRING_METHODS) | frozenset(EXTRA_STRING_METHODS)

_METHOD_ALIASES = {
    "push": "Lists use append() to add an item.",
    "add": "Lists use append() to add an item.",
    "length": "Use len(x) to get the length.",
    "len": "Use len(x) to get the length.",
    "size": "Use len(x) to get the size.",
    "lenght": "Use len(x) to get the length.",
    "contains": "Use the 'in' operator: if x in items:",
    "includes": "Use the 'in' operator: if x in items:",
    "toUpperCase": "Use .upper().",
    "toLowerCase": "Use .lower().",
    "trim": "Use .strip().",
    "substring": "Use slicing, e.g. text[2:5].",
    "charAt": "Use indexing, e.g. text[0].",
    "indexOf": "Use .index(x) for lists or .find(x) for text.",
    "delete": "Use .pop(index) or .remove(value).",
}


class Analysis:
    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.global_names: dict[str, int] = {}          # name -> first line it is assigned
        self.functions: dict[str, list[FunctionDef]] = {}
        self.variable_globals: set[str] = set()         # globals assigned by something other than def

    @property
    def has_errors(self) -> bool:
        return any(d.is_error for d in self.diagnostics)


def analyze(module: Module, known_globals: set[str] | None = None) -> Analysis:
    return _Analyzer(module, known_globals or set()).run()


class _Analyzer:
    def __init__(self, module: Module, known_globals: set[str]):
        self.module = module
        self.known = known_globals
        self.result = Analysis()
        self.called_builtins: dict[str, int] = {}
        self.builtin_assignments: list[tuple[str, int, int, int]] = []  # name, line, col, end_col

    # ------------------------------------------------------------------ api
    def run(self) -> Analysis:
        self.collect_module()
        for defs in self.result.functions.values():
            for fdef in defs:
                self.collect_function(fdef)
        self.check_block(self.module.body, None, 0)
        self.warn_shadowed_builtins()
        self.result.diagnostics.sort(key=lambda d: (0 if d.is_error else 1, d.line, d.col))
        return self.result

    def error(self, code: str, message: str, node, hint: str | None = None, end_col: int | None = None) -> None:
        self.result.diagnostics.append(Diagnostic(
            "error", code, message, node.line, node.col,
            node.end_line if node.end_line == node.line else node.line,
            end_col if end_col is not None else (node.end_col if node.end_line == node.line else node.col + 1),
            hint,
        ))

    def warning(self, code: str, message: str, node, hint: str | None = None, end_col: int | None = None) -> None:
        self.result.diagnostics.append(Diagnostic(
            "warning", code, message, node.line, node.col, node.line,
            end_col if end_col is not None else (node.end_col if node.end_line == node.line else node.col + 1),
            hint,
        ))

    # ------------------------------------------------------------ collection
    def record_global(self, name: str, line: int, is_def: bool = False) -> None:
        if name not in self.result.global_names:
            self.result.global_names[name] = line
        if not is_def:
            self.result.variable_globals.add(name)

    def collect_module(self) -> None:
        for stmt in walk_statements(self.module.body, into_functions=False):
            if isinstance(stmt, FunctionDef):
                self.record_global(stmt.name, stmt.line, is_def=True)
                self.result.functions.setdefault(stmt.name, []).append(stmt)
                for inner in walk_statements(stmt.body, into_functions=True):
                    if isinstance(inner, FunctionDef):
                        self.error("syntax.unsupported_feature",
                                   "Functions must be defined at the top level of the program, not inside another function.",
                                   inner, hint="Move this 'def' block out of the function it is in.",
                                   end_col=inner.end_col)
                continue
            for name, node in _assigned_names(stmt):
                self.record_global(name, node.line)
        # names assigned inside functions through 'global'
        for defs in self.result.functions.values():
            for fdef in defs:
                declared = {n for s in walk_statements(fdef.body) if isinstance(s, Global) for n in s.names}
                for stmt in walk_statements(fdef.body):
                    for name, node in _assigned_names(stmt):
                        if name in declared:
                            self.record_global(name, node.line)

    def collect_function(self, fdef: FunctionDef) -> None:
        seen: set[str] = set()
        for param in fdef.params:
            if param in seen:
                self.error("semantic.duplicate_parameter", f"The parameter '{param}' is listed twice.", fdef,
                           hint="Give each parameter a different name.")
            seen.add(param)
        declared: set[str] = set()
        for stmt in walk_statements(fdef.body):
            if isinstance(stmt, Global):
                for name in stmt.names:
                    if name in fdef.params:
                        self.error("semantic.global_misuse",
                                   f"'{name}' is a parameter of {fdef.name}(), so it can't also be declared global.",
                                   stmt)
                    declared.add(name)
        local_names = list(fdef.params)
        for stmt in walk_statements(fdef.body):
            for name, _node in _assigned_names(stmt):
                if name not in declared and name not in local_names:
                    local_names.append(name)
        fdef.locals = local_names
        fdef.global_names = declared
        fdef.has_value_return = any(
            isinstance(s, Return) and s.value is not None
            and not (isinstance(s.value, Constant) and s.value.value is None)
            for s in walk_statements(fdef.body)
        )

    # ------------------------------------------------------------- checking
    def check_block(self, body: list[Stmt], func: FunctionDef | None, loop_depth: int) -> None:
        ended_by: Stmt | None = None
        reported = False
        for stmt in body:
            if ended_by is not None and not reported:
                keyword = {Return: "return", Break: "break", Continue: "continue"}[type(ended_by)]
                self.warning("warn.unreachable_code",
                             f"This line never runs because it comes after '{keyword}' on line {ended_by.line}.",
                             stmt, end_col=stmt.end_col if stmt.end_line == stmt.line else None)
                reported = True
            self.check_stmt(stmt, func, loop_depth)
            if isinstance(stmt, (Return, Break, Continue)) and ended_by is None:
                ended_by = stmt

    def check_stmt(self, stmt: Stmt, func: FunctionDef | None, loop_depth: int) -> None:
        if isinstance(stmt, FunctionDef):
            if func is None:
                self.check_block(stmt.body, stmt, 0)
            return
        if isinstance(stmt, Return):
            if func is None:
                self.error("semantic.return_outside_function", "'return' can only be used inside a function.", stmt,
                           hint="To stop the whole program early, restructure it with if/else.",
                           end_col=stmt.col + 6)
            if stmt.value is not None:
                self.check_expr(stmt.value, func)
            return
        if isinstance(stmt, Break):
            if loop_depth == 0:
                self.error("semantic.break_outside_loop", "'break' can only be used inside a loop.", stmt)
            return
        if isinstance(stmt, Continue):
            if loop_depth == 0:
                self.error("semantic.continue_outside_loop", "'continue' can only be used inside a loop.", stmt)
            return
        if isinstance(stmt, (Pass, Global)):
            return
        if isinstance(stmt, ExprStmt):
            self.check_expr(stmt.value, func, used=False)
            self.check_expression_statement(stmt, func)
            return
        if isinstance(stmt, Assign):
            self.check_expr(stmt.value, func)
            for target in stmt.targets:
                self.check_target(target, func)
            return
        if isinstance(stmt, MultiAssign):
            for value in stmt.values:
                self.check_expr(value, func)
            for target in stmt.targets:
                self.check_target(target, func)
            return
        if isinstance(stmt, AugAssign):
            self.check_expr(stmt.target, func)
            self.check_expr(stmt.value, func)
            self.check_target(stmt.target, func)
            return
        if isinstance(stmt, If):
            self.check_expr(stmt.test, func)
            self.check_block(stmt.body, func, loop_depth)
            self.check_block(stmt.orelse, func, loop_depth)
            return
        if isinstance(stmt, While):
            self.check_expr(stmt.test, func)
            self.check_block(stmt.body, func, loop_depth + 1)
            self.check_infinite_loop(stmt, func)
            return
        if isinstance(stmt, For):
            self.check_expr(stmt.iter, func)
            self.check_target(stmt.target, func)
            self.check_block(stmt.body, func, loop_depth + 1)
            return

    def check_target(self, target: Expr, func: FunctionDef | None) -> None:
        if isinstance(target, Name):
            if target.id in BUILTIN_ARITY:
                self.builtin_assignments.append((target.id, target.line, target.col, target.end_col))
        elif isinstance(target, Subscript):
            self.check_expr(target.value, func)
            self.check_expr(target.index, func)

    def check_expr(self, expr: Expr, func: FunctionDef | None, used: bool = True) -> None:
        self._check(expr, func, used, as_call_func=False)

    def _check(self, expr: Expr, func: FunctionDef | None, used: bool, as_call_func: bool) -> None:
        if isinstance(expr, Name):
            self.check_name(expr, func, as_call_func)
        elif isinstance(expr, Call):
            self.check_call(expr, func, used)
        elif isinstance(expr, Attribute):
            if not as_call_func:
                self.error("syntax.unsupported_feature",
                           f"'.{expr.attr}' without parentheses doesn't do anything in UnStick.", expr,
                           hint=f"Methods are called with parentheses, e.g. .{expr.attr}().")
            self._check(expr.value, func, True, False)
        elif isinstance(expr, BinOp):
            self._check(expr.left, func, True, False)
            self._check(expr.right, func, True, False)
        elif isinstance(expr, UnaryOp):
            self._check(expr.operand, func, True, False)
        elif isinstance(expr, BoolOp):
            for value in expr.values:
                self._check(value, func, True, False)
        elif isinstance(expr, Compare):
            self._check(expr.left, func, True, False)
            for comp in expr.comparators:
                self._check(comp, func, True, False)
        elif isinstance(expr, Subscript):
            self._check(expr.value, func, True, False)
            self._check(expr.index, func, True, False)
        elif isinstance(expr, Slice):
            self._check(expr.value, func, True, False)
            for part in (expr.lower, expr.upper, expr.step):
                if part is not None:
                    self._check(part, func, True, False)
        elif isinstance(expr, ListLit):
            for element in expr.elements:
                self._check(element, func, True, False)

    def is_defined(self, name: str, func: FunctionDef | None) -> bool:
        if func is not None and name in func.locals and name not in func.global_names:
            return True
        return (name in self.result.global_names or name in BUILTIN_ARITY or name in self.known)

    def check_name(self, node: Name, func: FunctionDef | None, as_call_func: bool) -> None:
        name = node.id
        if self.is_defined(name, func):
            return
        candidates = set(self.result.global_names) | set(BUILTIN_FUNCTIONS) | set(self.known)
        if func is not None:
            candidates |= set(func.locals)
        what = "function" if as_call_func else "name"
        hint = _suggest_name(name, candidates, as_call_func)
        self.error("semantic.undefined_name", f"The {what} '{name}' is not defined.", node, hint=hint)

    def check_call(self, call: Call, func: FunctionDef | None, used: bool) -> None:
        target = call.func
        if isinstance(target, Attribute):
            self._check(target.value, func, True, False)
            if target.attr not in ALL_METHODS:
                hint = _METHOD_ALIASES.get(target.attr)
                if hint is None:
                    close = difflib.get_close_matches(target.attr, sorted(ALL_METHODS), n=1, cutoff=0.7)
                    hint = f"Did you mean '{close[0]}'?" if close else None
                self.error("semantic.unknown_method", f"There is no method called '{target.attr}'.",
                           target, hint=hint, end_col=target.end_col)
            if call.keywords:
                kw = call.keywords[0]
                self.error("syntax.unsupported_feature",
                           "Named arguments like key=value are only supported for print() (sep= and end=).",
                           kw.value, hint="Pass the values in order instead.")
        else:
            self._check(target, func, True, True)
        for arg in call.args:
            self._check(arg, func, True, False)
        for kw in call.keywords:
            self._check(kw.value, func, True, False)
        if not isinstance(target, Name):
            return
        name = target.id
        is_local = func is not None and name in func.locals and name not in func.global_names
        if is_local:
            return
        defs = self.result.functions.get(name)
        nargs = len(call.args)
        if defs:
            if len(defs) == 1 and name not in self.result.variable_globals:
                fdef = defs[0]
                if call.keywords:
                    kw = call.keywords[0]
                    self.error("syntax.unsupported_feature",
                               "Named arguments like key=value are only supported for print() in UnStick.",
                               kw.value, hint=f"Call it with values in order: {name}({', '.join(fdef.params)}).")
                elif nargs != len(fdef.params):
                    expected = len(fdef.params)
                    params = ", ".join(fdef.params)
                    self.error(
                        "semantic.wrong_arg_count",
                        f"{name}() takes {_count(expected, 'argument')}"
                        f"{' (' + params + ')' if params else ''}, but {nargs} {'was' if nargs == 1 else 'were'} given.",
                        call, end_col=call.end_col if call.end_line == call.line else None,
                    )
                elif used and not fdef.has_value_return:
                    self.warning(
                        "warn.no_return_value",
                        f"{name}() doesn't return a value, so the result here will be None.",
                        call, end_col=call.end_col if call.end_line == call.line else None,
                        hint="Use 'return' inside the function to send a value back (print only shows it).",
                    )
            return
        if name in BUILTIN_ARITY and name not in self.result.global_names and name not in self.known:
            self.called_builtins.setdefault(name, call.line)
            low, high = BUILTIN_ARITY[name]
            if nargs < low or (high is not None and nargs > high):
                self.error("semantic.wrong_arg_count", _builtin_arity_message(name, low, high, nargs), call,
                           end_col=call.end_col if call.end_line == call.line else None)
            if call.keywords:
                if name != "print":
                    kw = call.keywords[0]
                    self.error("syntax.unsupported_feature",
                               f"{name}() doesn't take named arguments in UnStick.", kw.value)
                else:
                    for kw in call.keywords:
                        if kw.name not in ("sep", "end"):
                            self.error("syntax.unsupported_feature",
                                       f"print() only understands sep= and end=, not {kw.name}=.", kw.value)
        elif name in BUILTIN_ARITY:
            self.called_builtins.setdefault(name, call.line)

    def check_expression_statement(self, stmt: ExprStmt, func: FunctionDef | None) -> None:
        value = stmt.value
        if isinstance(value, Call):
            return
        if isinstance(value, Compare) and value.ops == ["=="]:
            self.warning("warn.useless_comparison",
                         "This compares two values but doesn't use the result.", value,
                         hint="To store a value use a single '='. To check something, put it in an if.")
            return
        if isinstance(value, Name):
            if value.id in self.result.functions or (value.id in BUILTIN_ARITY and value.id not in self.result.global_names):
                self.warning("warn.function_not_called",
                             f"This line names the function '{value.id}' but doesn't call it.", value,
                             hint=f"Add parentheses to call it: {value.id}()")
            else:
                self.warning("warn.unused_value", f"This line just names '{value.id}' and does nothing with it.", value,
                             hint=f"To show its value write print({value.id}).")
            return
        if isinstance(value, Attribute):
            return
        self.warning("warn.unused_value", "This calculates a value but doesn't store or show it.", value,
                     hint="Store it with = (e.g. x = ...) or show it with print(...).")

    def check_infinite_loop(self, loop: While, func: FunctionDef | None) -> None:
        body_stmts = list(_walk_loop_body(loop.body))
        has_exit = any(isinstance(s, (Break, Return)) for s in body_stmts)
        if has_exit:
            return
        test = loop.test
        if isinstance(test, Constant):
            if test.value:
                self.warning("warn.infinite_loop", "This loop has no 'break' or 'return', so it never stops.", loop,
                             end_col=loop.col + 5,
                             hint="Add a condition that becomes False, or a 'break' inside an if.")
            return
        test_nodes = list(walk_expr(test))
        if any(isinstance(n, Call) for n in test_nodes):
            return
        names = {n.id for n in test_nodes if isinstance(n, Name)}
        if not names:
            return
        all_body = list(walk_statements(loop.body))
        modified: set[str] = set()
        calls_user_function = False
        for stmt in all_body:
            for name, _node in _assigned_names(stmt):
                modified.add(name)
            if isinstance(stmt, (Assign, MultiAssign, AugAssign)):
                targets = stmt.targets if isinstance(stmt, (Assign, MultiAssign)) else [stmt.target]
                for target in targets:
                    if isinstance(target, Subscript):
                        root = _root_name(target.value)
                        if root:
                            modified.add(root)
            for expr in _stmt_exprs(stmt):
                for node in walk_expr(expr):
                    if isinstance(node, Call):
                        if isinstance(node.func, Attribute):
                            root = _root_name(node.func.value)
                            if root:
                                modified.add(root)
                        elif isinstance(node.func, Name) and node.func.id in self.result.functions:
                            calls_user_function = True
        if names & modified:
            return
        if calls_user_function and any(n in self.result.global_names for n in names):
            return
        listed = ", ".join(f"'{n}'" for n in sorted(names))
        cond = _expr_text(test)
        self.warning(
            "warn.infinite_loop",
            f"Nothing inside this loop changes {listed}, so the condition '{cond}' never changes and the loop may never stop.",
            loop, end_col=loop.end_col,
            hint="Update the loop variable inside the loop, for example  i += 1.",
        )

    def warn_shadowed_builtins(self) -> None:
        for name, line, col, end_col in self.builtin_assignments:
            called = self.called_builtins.get(name)
            if called is None:
                continue
            self.result.diagnostics.append(Diagnostic(
                "warning", "warn.shadow_builtin",
                f"'{name}' is the name of a built-in function. Using it as a variable hides {name}(), "
                f"which is also called on line {called}.",
                line, col, line, end_col,
                hint=f"Rename the variable, e.g. 'total' or 'my_{name}'.",
            ))


# ---------------------------------------------------------------- helpers
def _assigned_names(stmt: Stmt):
    if isinstance(stmt, Assign):
        for target in stmt.targets:
            if isinstance(target, Name):
                yield target.id, target
    elif isinstance(stmt, MultiAssign):
        for target in stmt.targets:
            if isinstance(target, Name):
                yield target.id, target
    elif isinstance(stmt, AugAssign):
        if isinstance(stmt.target, Name):
            yield stmt.target.id, stmt.target
    elif isinstance(stmt, For):
        yield stmt.target.id, stmt.target


def _stmt_exprs(stmt: Stmt) -> list[Expr]:
    if isinstance(stmt, ExprStmt):
        return [stmt.value]
    if isinstance(stmt, Assign):
        return [stmt.value, *stmt.targets]
    if isinstance(stmt, MultiAssign):
        return [*stmt.values, *stmt.targets]
    if isinstance(stmt, AugAssign):
        return [stmt.value]
    if isinstance(stmt, (If, While)):
        return [stmt.test]
    if isinstance(stmt, For):
        return [stmt.iter]
    if isinstance(stmt, Return) and stmt.value is not None:
        return [stmt.value]
    return []


def _walk_loop_body(body: list[Stmt]):
    """Statements of a loop body, without descending into nested loops."""
    stack = list(reversed(body))
    while stack:
        stmt = stack.pop()
        yield stmt
        if isinstance(stmt, If):
            stack.extend(reversed(stmt.orelse))
            stack.extend(reversed(stmt.body))


def _root_name(expr: Expr) -> str | None:
    while isinstance(expr, (Subscript, Slice)):
        expr = expr.value
    return expr.id if isinstance(expr, Name) else None


def _expr_text(expr: Expr) -> str:
    if isinstance(expr, Name):
        return expr.id
    if isinstance(expr, Constant):
        return repr(expr.value)
    if isinstance(expr, Compare):
        parts = [_expr_text(expr.left)]
        for op, comp in zip(expr.ops, expr.comparators):
            parts.extend([op, _expr_text(comp)])
        return " ".join(parts)
    if isinstance(expr, BinOp):
        return f"{_expr_text(expr.left)} {expr.op} {_expr_text(expr.right)}"
    if isinstance(expr, BoolOp):
        return f" {expr.op} ".join(_expr_text(v) for v in expr.values)
    if isinstance(expr, UnaryOp):
        return f"{expr.op} {_expr_text(expr.operand)}" if expr.op == "not" else f"{expr.op}{_expr_text(expr.operand)}"
    if isinstance(expr, Subscript):
        return f"{_expr_text(expr.value)}[{_expr_text(expr.index)}]"
    if isinstance(expr, Call):
        return f"{_expr_text(expr.func)}(...)"
    if isinstance(expr, Attribute):
        return f"{_expr_text(expr.value)}.{expr.attr}"
    return "..."


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _builtin_arity_message(name: str, low: int, high: int | None, given: int) -> str:
    if high is None:
        need = f"at least {_count(low, 'value')}"
    elif low == high:
        need = f"exactly {_count(low, 'value')}" if low else "no values"
    else:
        need = f"{low} to {high} values"
    return f"{name}() takes {need}, but {given} {'was' if given == 1 else 'were'} given."


def _suggest_name(name: str, candidates: set[str], as_call: bool) -> str | None:
    lower = name.lower()
    if lower in ("true", "false", "none"):
        return f"Write {lower.capitalize()} with a capital letter."
    if name in ("null", "nil", "undefined"):
        return "UnStick uses None for 'no value'."
    if name in ("echo", "printf", "println", "console", "cout", "puts", "log"):
        return "Use print(...) to show values."
    if name in ("length", "size", "count") and as_call:
        return "Use len(x) to get the length of a list or text."
    if name in ("append",) and as_call:
        return "append is a list method: items.append(x)."
    if name in ("elseif", "elsif", "elif_"):
        return "Use 'elif'."
    for cand in candidates:
        if cand.lower() == lower and cand != name:
            return f"Names are case-sensitive. Did you mean '{cand}'?"
    close = difflib.get_close_matches(name, sorted(candidates), n=1, cutoff=0.72)
    if close:
        return f"Did you mean '{close[0]}'?"
    if name in KEYWORDS:
        return None
    if as_call:
        return "Define it with 'def' before using it, or check the spelling."
    return (f"Give '{name}' a value before using it (e.g. {name} = 0). "
            f"If you meant the text {name}, put it in quotes: '{name}'.")
