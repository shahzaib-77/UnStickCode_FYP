"""Code generation: AST -> bytecode, plus the public compile_source() entry point."""

from __future__ import annotations

import operator
from dataclasses import dataclass, field

from .bytecode import (
    BINARY_ADD, BINARY_MUL, BINARY_OP, BINARY_SUB, BUILD_LIST, CALL, CALL_METHOD, COMPARE_OP,
    DUP_TOP, DUP_TOP_TWO, FOR_ITER, GET_ITER, HALT, JUMP, JUMP_IF_FALSE_OR_POP, JUMP_IF_TRUE_OR_POP,
    LOAD_CONST, LOAD_FAST, LOAD_GLOBAL, MAKE_FUNCTION, NOP, POP_JUMP_IF_FALSE, POP_TOP, RETURN_VALUE,
    REVERSE, ROT_THREE, ROT_TWO, SLICE, STORE_FAST, STORE_GLOBAL, STORE_SUBSCR, SUBSCR, UNARY_NEG,
    UNARY_NOT, UNARY_POS, CodeObject, Program,
)
from .errors import CompileError, Diagnostic
from .nodes import (
    Assign, Attribute, AugAssign, BinOp, BoolOp, Break, Call, Compare, Constant, Continue, Expr,
    ExprStmt, For, FunctionDef, Global, If, ListLit, Module, MultiAssign, Name, Pass, Return, Slice,
    Stmt, Subscript, UnaryOp, While,
)
from .parser import Parser, parse
from .lexer import EOF, NEWLINE, tokenize
from .semantic import Analysis, analyze

_COMPARE_FUNCS = {
    "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
    "==": operator.eq, "!=": operator.ne, "in": None, "not in": None,
}


@dataclass
class CompileResult:
    program: Program | None
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.program is not None

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.is_error]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if not d.is_error]


def compile_source(source: str) -> CompileResult:
    """Compile a whole program. Never raises for bad input; errors become diagnostics."""
    try:
        module = parse(source)
    except CompileError as exc:
        return CompileResult(None, [exc.diagnostic])
    analysis = analyze(module)
    if analysis.has_errors:
        return CompileResult(None, analysis.diagnostics)
    lines = _split_lines(source)
    codegen = _CodeGen(lines, analysis)
    module_code = codegen.compile_module(module)
    program = Program(
        source=source,
        module=module_code,
        codes=codegen.codes,
        first_assignment=dict(analysis.global_names),
        function_names=set(analysis.functions),
        warnings=[d for d in analysis.diagnostics if not d.is_error],
    )
    return CompileResult(program, analysis.diagnostics)


def compile_expression(source: str, known_globals: set[str]) -> tuple[CodeObject | None, list[Diagnostic]]:
    """Compile a single expression that runs in an existing program's globals."""
    try:
        tokens = tokenize(source)
        parser = Parser(tokens, source)
        expr = parser.expression()
        tok = parser.peek()
        if tok.type == NEWLINE:
            parser.advance()
            tok = parser.peek()
        if tok.type != EOF:
            raise CompileError("syntax.unexpected_token", f"Unexpected {tok.describe()} after the expression.",
                               tok.line, tok.col, tok.end_col)
    except CompileError as exc:
        return None, [exc.diagnostic]
    stmt = ExprStmt(expr.line, expr.col, expr.end_line, expr.end_col, expr)
    analysis = analyze(Module([stmt]), known_globals=set(known_globals))
    if analysis.has_errors:
        return None, analysis.diagnostics
    codegen = _CodeGen(_split_lines(source), analysis)
    code = CodeObject("<expression>", [], [], expr.line, is_module=True)
    builder = _Builder(codegen, code, None, set())
    builder.begin_statement(expr.line)
    builder.expr(expr)
    builder.emit(RETURN_VALUE, None, expr)
    return code, analysis.diagnostics


def _split_lines(source: str) -> list[str]:
    return source.replace("\r\n", "\n").replace("\r", "\n").split("\n")


class _CodeGen:
    def __init__(self, lines: list[str], analysis: Analysis):
        self.lines = lines
        self.analysis = analysis
        self.codes: list[CodeObject] = []

    def compile_module(self, module: Module) -> CodeObject:
        first = module.body[0].line if module.body else 1
        code = CodeObject("<module>", [], [], first, is_module=True)
        builder = _Builder(self, code, None, set())
        for stmt in module.body:
            builder.stmt(stmt)
        builder.emit(HALT, None, None)
        return code

    def compile_function(self, fdef: FunctionDef) -> CodeObject:
        code = CodeObject(fdef.name, list(fdef.params), list(fdef.locals), fdef.line)
        slots = {name: index for index, name in enumerate(fdef.locals)}
        builder = _Builder(self, code, slots, set(fdef.global_names))
        for stmt in fdef.body:
            builder.stmt(stmt)
        last = fdef.body[-1] if fdef.body else fdef
        builder.cur_line = last.line
        builder.emit(LOAD_CONST, None, None)
        builder.emit(RETURN_VALUE, None, None)
        self.codes.append(code)
        return code

    def source_text(self, node: Expr) -> str:
        if node.line == node.end_line and 0 < node.line <= len(self.lines):
            return self.lines[node.line - 1][node.col:node.end_col]
        return ""


@dataclass
class _Loop:
    continue_target: int
    is_for: bool
    breaks: list[int] = field(default_factory=list)


class _Builder:
    def __init__(self, gen: _CodeGen, code: CodeObject, slots: dict[str, int] | None, global_decls: set[str]):
        self.gen = gen
        self.code = code
        self.slots = slots
        self.global_decls = global_decls
        self.pending_stmt = False
        self.cur_line = code.first_line
        self.loops: list[_Loop] = []

    # ------------------------------------------------------------ emitting
    def emit(self, op: int, arg, node) -> int:
        code = self.code
        index = len(code.ops)
        code.ops.append(op)
        code.args.append(arg)
        code.lines.append(self.cur_line)
        if node is not None:
            end_line = node.end_line
            end_col = node.end_col if end_line == node.line else node.col + 1
            code.spans.append((node.line, node.col, node.line, end_col))
        else:
            code.spans.append((self.cur_line, 0, self.cur_line, 0))
        code.stmt_start.append(self.pending_stmt)
        self.pending_stmt = False
        return index

    def here(self) -> int:
        return len(self.code.ops)

    def patch(self, index: int, target: int) -> None:
        self.code.args[index] = target

    def begin_statement(self, line: int) -> None:
        self.cur_line = line
        self.pending_stmt = True

    # ----------------------------------------------------------- statements
    def stmt(self, s: Stmt) -> None:
        if isinstance(s, For):
            self.for_stmt(s)
            return
        self.begin_statement(s.line)
        if isinstance(s, ExprStmt):
            self.expr(s.value)
            self.emit(POP_TOP, None, s.value)
        elif isinstance(s, Assign):
            self.expr(s.value)
            for index, target in enumerate(s.targets):
                if index < len(s.targets) - 1:
                    self.emit(DUP_TOP, None, s.value)
                self.store(target)
        elif isinstance(s, MultiAssign):
            for value in s.values:
                self.expr(value)
            self.emit(REVERSE, len(s.values), s)
            for target in s.targets:
                self.store(target)
        elif isinstance(s, AugAssign):
            self.aug_assign(s)
        elif isinstance(s, If):
            self.expr(s.test)
            jump_false = self.emit(POP_JUMP_IF_FALSE, None, s.test)
            for inner in s.body:
                self.stmt(inner)
            if s.orelse:
                jump_end = self.emit(JUMP, None, None)
                self.patch(jump_false, self.here())
                for inner in s.orelse:
                    self.stmt(inner)
                self.patch(jump_end, self.here())
            else:
                self.patch(jump_false, self.here())
        elif isinstance(s, While):
            top = self.here()
            self.expr(s.test)
            exit_jump = self.emit(POP_JUMP_IF_FALSE, None, s.test)
            loop = _Loop(top, is_for=False)
            self.loops.append(loop)
            for inner in s.body:
                self.stmt(inner)
            self.cur_line = s.line
            self.emit(JUMP, top, None)
            self.loops.pop()
            end = self.here()
            self.patch(exit_jump, end)
            for b in loop.breaks:
                self.patch(b, end)
        elif isinstance(s, FunctionDef):
            fcode = self.gen.compile_function(s)
            self.emit(MAKE_FUNCTION, fcode, s)
            self.store_name(s.name, s)
        elif isinstance(s, Return):
            if s.value is not None:
                self.expr(s.value)
            else:
                self.emit(LOAD_CONST, None, s)
            self.emit(RETURN_VALUE, None, s)
        elif isinstance(s, Break):
            loop = self.loops[-1]
            if loop.is_for:
                self.emit(POP_TOP, None, s)
            loop.breaks.append(self.emit(JUMP, None, s))
        elif isinstance(s, Continue):
            self.emit(JUMP, self.loops[-1].continue_target, s)
        elif isinstance(s, Pass):
            self.emit(NOP, None, s)
        elif isinstance(s, Global):
            self.pending_stmt = False
        else:  # pragma: no cover - parser never produces other nodes
            raise TypeError(f"unknown statement {type(s).__name__}")

    def for_stmt(self, s: For) -> None:
        # The statement boundary is FOR_ITER, so the debugger stops on the 'for'
        # line once per iteration (and once more when the loop ends).
        self.cur_line = s.line
        self.pending_stmt = False
        self.expr(s.iter)
        self.emit(GET_ITER, None, s.iter)
        top = self.here()
        self.pending_stmt = True
        iter_index = self.emit(FOR_ITER, None, s.iter)
        self.store(s.target)
        loop = _Loop(top, is_for=True)
        self.loops.append(loop)
        for inner in s.body:
            self.stmt(inner)
        self.cur_line = s.line
        self.emit(JUMP, top, None)
        self.loops.pop()
        end = self.here()
        self.code.args[iter_index] = (end, s.target.id)
        for b in loop.breaks:
            self.patch(b, end)

    def aug_assign(self, s: AugAssign) -> None:
        target = s.target
        if isinstance(target, Name):
            self.load_name(target.id, target)
            self.expr(s.value)
            self.emit(BINARY_OP, (s.op, True), s)
            self.store_name(target.id, target)
        else:
            assert isinstance(target, Subscript)
            label = self.gen.source_text(target.index)
            self.expr(target.value)
            self.expr(target.index)
            self.emit(DUP_TOP_TWO, None, target)
            self.emit(SUBSCR, label, target)
            self.expr(s.value)
            self.emit(BINARY_OP, (s.op, True), s)
            self.emit(ROT_THREE, None, target)
            self.emit(STORE_SUBSCR, label, target)

    # ------------------------------------------------------------- variables
    def is_local(self, name: str) -> bool:
        return self.slots is not None and name in self.slots and name not in self.global_decls

    def load_name(self, name: str, node) -> None:
        if self.is_local(name):
            self.emit(LOAD_FAST, self.slots[name], node)  # type: ignore[index]
        else:
            self.emit(LOAD_GLOBAL, name, node)

    def store_name(self, name: str, node) -> None:
        if self.is_local(name):
            self.emit(STORE_FAST, self.slots[name], node)  # type: ignore[index]
        else:
            self.emit(STORE_GLOBAL, name, node)

    def store(self, target: Expr) -> None:
        if isinstance(target, Name):
            self.store_name(target.id, target)
        elif isinstance(target, Subscript):
            self.expr(target.value)
            self.expr(target.index)
            self.emit(STORE_SUBSCR, self.gen.source_text(target.index), target)
        else:  # pragma: no cover - parser rejects other targets
            raise CompileError("syntax.invalid_target", "Can't assign to this.", target.line, target.col)

    # ----------------------------------------------------------- expressions
    def expr(self, e: Expr) -> None:
        if isinstance(e, Constant):
            self.emit(LOAD_CONST, e.value, e)
        elif isinstance(e, Name):
            self.load_name(e.id, e)
        elif isinstance(e, BinOp):
            self.expr(e.left)
            self.expr(e.right)
            if e.op == "+":
                self.emit(BINARY_ADD, None, e)
            elif e.op == "-":
                self.emit(BINARY_SUB, None, e)
            elif e.op == "*":
                self.emit(BINARY_MUL, None, e)
            else:
                self.emit(BINARY_OP, (e.op, False), e)
        elif isinstance(e, UnaryOp):
            self.expr(e.operand)
            op = {"-": UNARY_NEG, "+": UNARY_POS, "not": UNARY_NOT}[e.op]
            self.emit(op, None, e)
        elif isinstance(e, BoolOp):
            jump_op = JUMP_IF_FALSE_OR_POP if e.op == "and" else JUMP_IF_TRUE_OR_POP
            jumps = []
            for index, value in enumerate(e.values):
                self.expr(value)
                if index < len(e.values) - 1:
                    jumps.append(self.emit(jump_op, None, value))
            end = self.here()
            for j in jumps:
                self.patch(j, end)
        elif isinstance(e, Compare):
            self.compare(e)
        elif isinstance(e, ListLit):
            for element in e.elements:
                self.expr(element)
            self.emit(BUILD_LIST, len(e.elements), e)
        elif isinstance(e, Call):
            self.call(e)
        elif isinstance(e, Subscript):
            self.expr(e.value)
            self.expr(e.index)
            self.emit(SUBSCR, self.gen.source_text(e.index), e)
        elif isinstance(e, Slice):
            self.expr(e.value)
            flags = []
            for part in (e.lower, e.upper, e.step):
                flags.append(part is not None)
                if part is not None:
                    self.expr(part)
            self.emit(SLICE, tuple(flags), e)
        elif isinstance(e, Attribute):  # pragma: no cover - rejected by semantic analysis
            raise CompileError("syntax.unsupported_feature", "Attributes are not supported.", e.line, e.col)
        else:  # pragma: no cover
            raise TypeError(f"unknown expression {type(e).__name__}")

    def compare(self, e: Compare) -> None:
        self.expr(e.left)
        if len(e.ops) == 1:
            self.expr(e.comparators[0])
            self.emit(COMPARE_OP, (e.ops[0], _COMPARE_FUNCS[e.ops[0]]), e)
            return
        cleanup_jumps = []
        for index, (op, comp) in enumerate(zip(e.ops, e.comparators)):
            self.expr(comp)
            if index < len(e.ops) - 1:
                self.emit(DUP_TOP, None, comp)
                self.emit(ROT_THREE, None, comp)
                self.emit(COMPARE_OP, (op, _COMPARE_FUNCS[op]), e)
                cleanup_jumps.append(self.emit(JUMP_IF_FALSE_OR_POP, None, e))
            else:
                self.emit(COMPARE_OP, (op, _COMPARE_FUNCS[op]), e)
        end_jump = self.emit(JUMP, None, None)
        cleanup = self.here()
        self.emit(ROT_TWO, None, None)
        self.emit(POP_TOP, None, None)
        for j in cleanup_jumps:
            self.patch(j, cleanup)
        self.patch(end_jump, self.here())

    def call(self, e: Call) -> None:
        if isinstance(e.func, Attribute):
            self.expr(e.func.value)
            for arg in e.args:
                self.expr(arg)
            self.emit(CALL_METHOD, (e.func.attr, len(e.args)), e)
            return
        self.expr(e.func)
        for arg in e.args:
            self.expr(arg)
        kwnames = None
        if e.keywords:
            for kw in e.keywords:
                self.expr(kw.value)
            kwnames = tuple(kw.name for kw in e.keywords)
        self.emit(CALL, (len(e.args), kwnames), e)
