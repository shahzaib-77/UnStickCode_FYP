"""Recursive-descent parser that turns tokens into an AST (see nodes.py).

The parser stops at the first error and reports it with a targeted,
beginner-friendly message (missing colons, '=' in conditions, 'else if',
unclosed brackets, ...).
"""

from __future__ import annotations

from .errors import CompileError
from .lexer import DEDENT, EOF, INDENT, KEYWORD, NAME, NEWLINE, NUMBER, OP, STRING, Token, tokenize
from .nodes import (
    Assign, Attribute, AugAssign, BinOp, BoolOp, Break, Call, Compare, Constant, Continue, Expr,
    ExprStmt, For, FunctionDef, Global, If, Keyword, ListLit, Module, MultiAssign, Name, Pass,
    Return, Slice, Stmt, Subscript, UnaryOp, While,
)

_COMPARE_OPS = frozenset({"<", ">", "==", ">=", "<=", "!="})
_AUG_OPS = {"+=": "+", "-=": "-", "*=": "*", "/=": "/", "//=": "//", "%=": "%", "**=": "**"}
_HEADER_WHAT = {
    "if": "condition", "elif": "condition", "while": "condition", "else": "'else'",
    "for": "loop header", "def": "function header",
}


def parse(source: str) -> Module:
    tokens = tokenize(source)
    return Parser(tokens, source).parse_module()


def parse_expression(source: str) -> Expr:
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
    return expr


class Parser:
    def __init__(self, tokens: list[Token], source: str):
        self.tokens = tokens
        self.pos = 0
        self.lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    # --------------------------------------------------------------- helpers
    def peek(self, offset: int = 0) -> Token:
        index = self.pos + offset
        if index >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[index]

    def advance(self) -> Token:
        tok = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    @property
    def prev(self) -> Token | None:
        return self.tokens[self.pos - 1] if self.pos > 0 else None

    def text_of(self, node) -> str:
        if node.line == node.end_line and 0 < node.line <= len(self.lines):
            return self.lines[node.line - 1][node.col:node.end_col]
        return "..."

    def error(self, code: str, message: str, tok: Token, hint: str | None = None) -> CompileError:
        end = tok.end_col if tok.end_col > tok.col else tok.col + 1
        return CompileError(code, message, tok.line, tok.col, end, hint=hint)

    # ------------------------------------------------------------ statements
    def parse_module(self) -> Module:
        body: list[Stmt] = []
        while self.peek().type != EOF:
            if self.peek().type in (NEWLINE, DEDENT):
                self.advance()
                continue
            body.extend(self.statement())
        return Module(body)

    def statement(self) -> list[Stmt]:
        tok = self.peek()
        if tok.type == INDENT:
            raise CompileError(
                "indent.unexpected", "This line is indented, but it isn't inside a block.",
                tok.line, 0, max(tok.end_col, 1),
                hint="Remove the extra spaces at the start of the line, or check the line above it "
                     "(a block starts after a line ending with ':').",
            )
        if tok.type == KEYWORD:
            nxt = self.peek(1)
            if nxt.type == OP and (nxt.value == "=" or nxt.value in _AUG_OPS):
                raise self.error("syntax.keyword_as_name",
                                 f"'{tok.value}' is a keyword, so it can't be used as a variable name.", tok,
                                 hint=f"Choose another name, e.g. '{tok.value.lower()}_value'.")
            if tok.value == "if":
                return [self.if_stmt()]
            if tok.value == "while":
                return [self.while_stmt()]
            if tok.value == "for":
                return [self.for_stmt()]
            if tok.value == "def":
                return [self.def_stmt()]
            if tok.value in ("elif", "else"):
                raise self.error(
                    "syntax.unexpected_token",
                    f"'{tok.value}' must come right after an 'if' block, lined up with the 'if'.",
                    tok, hint="Check the indentation of this line and of the 'if' above it.",
                )
        return self.simple_line()

    def simple_line(self) -> list[Stmt]:
        stmts = [self.simple_stmt()]
        while self.peek().is_op(";"):
            self.advance()
            if self.peek().type in (NEWLINE, EOF):
                break
            stmts.append(self.simple_stmt())
        self.end_of_statement()
        return stmts

    def end_of_statement(self) -> None:
        tok = self.peek()
        if tok.type == NEWLINE:
            self.advance()
            return
        if tok.type in (EOF, DEDENT):
            return
        prev = self.prev
        if tok.is_op(":"):
            raise self.error("syntax.unexpected_token",
                             "Unexpected ':' here.", tok,
                             hint="A ':' ends the first line of if/elif/else/while/for/def. "
                                  "Is the keyword at the start of the line missing or misspelled?")
        if tok.is_op("="):
            raise self.error("syntax.invalid_target", "You can't assign to this.", tok)
        if prev is not None and prev.type == NAME and tok.type in (NAME, NUMBER, STRING):
            hint = "Is an operator (like + or *) or a comma missing between them?"
            if prev.value in ("If", "IF", "While", "For", "Def", "Else", "Elif", "Print", "Return"):
                hint = f"Keywords are written in lower case: '{prev.value.lower()}'."
            raise self.error("syntax.unexpected_token",
                             f"Unexpected {tok.describe()} after '{prev.value}'.", tok, hint=hint)
        raise self.error("syntax.unexpected_token", f"Unexpected {tok.describe()}.", tok,
                         hint="Each line should contain one complete statement.")

    def simple_stmt(self) -> Stmt:
        tok = self.peek()
        if tok.type == KEYWORD:
            if tok.value == "pass":
                self.advance()
                return Pass(tok.line, tok.col, tok.line, tok.end_col)
            if tok.value == "break":
                self.advance()
                return Break(tok.line, tok.col, tok.line, tok.end_col)
            if tok.value == "continue":
                self.advance()
                return Continue(tok.line, tok.col, tok.line, tok.end_col)
            if tok.value == "return":
                self.advance()
                if self.peek().type in (NEWLINE, EOF) or self.peek().is_op(";"):
                    return Return(tok.line, tok.col, tok.line, tok.end_col, None)
                value = self.expression()
                if self.peek().is_op(","):
                    raise self.error("syntax.unsupported_feature",
                                     "A function can return only one value in UnStick.", self.peek(),
                                     hint="Return a list instead, e.g. return [a, b].")
                return Return(tok.line, tok.col, value.end_line, value.end_col, value)
            if tok.value == "global":
                self.advance()
                names = [self.expect_name("after 'global'")]
                while self.peek().is_op(","):
                    self.advance()
                    names.append(self.expect_name("after ','"))
                prev = self.prev
                return Global(tok.line, tok.col, prev.line, prev.end_col, [n.value for n in names])
            if tok.value in ("and", "or", "in", "elif", "else"):
                raise self.error("syntax.unexpected_token", f"A line can't start with '{tok.value}'.", tok)
        if tok.type == NAME and tok.value == "print" and self.peek(1).type in (STRING, NUMBER, NAME):
            nxt = self.peek(1)
            raise CompileError("syntax.print_statement", "print needs parentheses around what it shows.",
                               tok.line, tok.col, nxt.end_col, hint='Write print("Hello") instead of print "Hello".')

        exprs = self.expression_list()
        nxt = self.peek()
        if nxt.is_op("="):
            groups = [exprs]
            while self.peek().is_op("="):
                eq = self.advance()
                if self.peek().type in (NEWLINE, EOF):
                    raise self.error("syntax.missing_expression", "Expected a value after '='.", eq,
                                     hint="Write the value to store, e.g. x = 5.")
                groups.append(self.expression_list())
            value_group = groups[-1]
            target_groups = groups[:-1]
            for group in target_groups:
                for target in group:
                    self.check_target(target)
            first = target_groups[0][0]
            if len(target_groups) == 1 and len(target_groups[0]) > 1:
                targets = target_groups[0]
                if len(value_group) != len(targets):
                    raise CompileError(
                        "syntax.invalid_target",
                        f"There are {len(targets)} names on the left of '=' but {len(value_group)} "
                        f"value{'s' if len(value_group) != 1 else ''} on the right.",
                        first.line, first.col, value_group[-1].end_col,
                        hint="Give one value for each name, e.g. a, b = 1, 2.",
                    )
                last = value_group[-1]
                return MultiAssign(first.line, first.col, last.end_line, last.end_col, targets, value_group)
            if any(len(g) > 1 for g in groups):
                raise CompileError("syntax.unsupported_feature",
                                   "Values separated by commas would make a tuple, which UnStick doesn't have.",
                                   first.line, first.col, value_group[-1].end_col,
                                   hint="Use a list [a, b] to keep several values together.")
            value = value_group[0]
            return Assign(first.line, first.col, value.end_line, value.end_col,
                          [g[0] for g in target_groups], value)
        if nxt.type == OP and nxt.value in _AUG_OPS:
            target = exprs[0]
            if len(exprs) > 1:
                raise self.error("syntax.invalid_target", f"'{nxt.value}' works on one variable at a time.", nxt)
            self.check_target(target, augmented=nxt.value)
            op_tok = self.advance()
            if self.peek().type in (NEWLINE, EOF):
                raise self.error("syntax.missing_expression", f"Expected a value after '{op_tok.value}'.", op_tok)
            value = self.expression()
            return AugAssign(target.line, target.col, value.end_line, value.end_col,
                             target, _AUG_OPS[op_tok.value], value)
        if len(exprs) > 1:
            raise CompileError("syntax.unsupported_feature",
                               "Values separated by commas would make a tuple, which UnStick doesn't have.",
                               exprs[0].line, exprs[0].col, exprs[-1].end_col,
                               hint="To show several values, use print(a, b). To keep them, use a list [a, b].")
        value = exprs[0]
        return ExprStmt(value.line, value.col, value.end_line, value.end_col, value)

    def expression_list(self) -> list[Expr]:
        exprs = [self.expression()]
        while self.peek().is_op(","):
            comma = self.advance()
            if self.peek().type in (NEWLINE, EOF) or self.peek().is_op("="):
                raise self.error("syntax.unsupported_feature",
                                 "A trailing ',' here would make a tuple, which UnStick doesn't have.",
                                 comma, hint="Remove the comma.")
            exprs.append(self.expression())
        return exprs

    def check_target(self, target: Expr, augmented: str | None = None) -> None:
        if isinstance(target, (Name, Subscript)):
            return
        what = "'='" if augmented is None else f"'{augmented}'"
        if isinstance(target, Slice):
            message = "Assigning to a slice (like a[1:3] = ...) is not supported in UnStick."
            hint = "Assign the items one by one, or build a new list."
        elif isinstance(target, Call):
            message = f"You can't assign to a function call with {what}."
            hint = "Put the variable on the left and the call on the right: result = f(x)."
        elif isinstance(target, Constant):
            message = f"The left side of {what} must be a variable name, not a value."
            hint = "Variables go on the left: x = 5 (not 5 = x)."
        elif isinstance(target, Attribute):
            message = "Values don't have attributes you can assign to in UnStick."
            hint = None
        elif isinstance(target, Compare):
            message = f"The left side of {what} is a comparison."
            hint = "Use '==' to compare and '=' to store a value."
        else:
            message = f"The left side of {what} must be a single variable name (or a list item like a[i])."
            hint = "Do the calculation on the right side, e.g. total = x + 1."
        raise CompileError("syntax.invalid_target", message, target.line, target.col, target.end_col, hint=hint)

    def expect_name(self, where: str) -> Token:
        tok = self.peek()
        if tok.type == NAME:
            return self.advance()
        if tok.type == KEYWORD:
            raise self.error("syntax.keyword_as_name",
                             f"'{tok.value}' is a keyword, so it can't be used as a name.", tok)
        raise self.error("syntax.unexpected_token", f"Expected a name {where}, but found {tok.describe()}.", tok)

    # ---------------------------------------------------------- compound
    def condition(self, kw: Token) -> Expr:
        tok = self.peek()
        if tok.type in (NEWLINE, EOF) or tok.is_op(":"):
            raise self.error("syntax.missing_expression", f"'{kw.value}' needs a condition before the ':'.", kw,
                             hint=f"For example:  {kw.value} x > 0:")
        test = self.expression()
        tok = self.peek()
        if tok.is_op("="):
            raise self.error("syntax.assign_in_condition",
                             "Use '==' to compare values. A single '=' stores a value in a variable.", tok,
                             hint=f"Write  {self.text_of(test)} == ...")
        return test

    def block(self, header: Token) -> list[Stmt]:
        tok = self.peek()
        if not tok.is_op(":"):
            what = _HEADER_WHAT.get(header.value, "line")
            prev = self.prev or header
            if tok.type in (NEWLINE, EOF):
                raise CompileError("syntax.missing_colon", f"Add a ':' at the end of this '{header.value}' line.",
                                   prev.line, prev.end_col, prev.end_col + 1,
                                   hint=f"Lines starting with {header.value} end with a colon, e.g. "
                                        + _example_header(header.value))
            raise self.error("syntax.missing_colon",
                             f"Expected ':' after the {what}, but found {tok.describe()}.", tok,
                             hint="Is an operator missing, or does the line need a ':'?")
        self.advance()
        if self.peek().type == NEWLINE:
            self.advance()
            nxt = self.peek()
            if nxt.type != INDENT:
                line = nxt.line if nxt.type != EOF else header.line + 1
                raise CompileError(
                    "indent.expected",
                    f"Expected an indented block after the '{header.value}' on line {header.line}.",
                    line, 0, max(nxt.col, 1) if nxt.type != EOF else 1,
                    hint=f"Indent the lines that belong to the '{header.value}' by 4 spaces.",
                )
            self.advance()
            body: list[Stmt] = []
            while self.peek().type not in (DEDENT, EOF):
                body.extend(self.statement())
            if self.peek().type == DEDENT:
                self.advance()
            return body
        if self.peek().type == EOF:
            raise CompileError("indent.expected", f"Expected a block after the '{header.value}' on line {header.line}.",
                               header.line, header.col, header.end_col)
        return self.simple_line()

    def if_stmt(self, is_elif: bool = False) -> If:
        kw = self.advance()
        test = self.condition(kw)
        body = self.block(kw)
        orelse: list[Stmt] = []
        tok = self.peek()
        if tok.is_kw("elif"):
            orelse = [self.if_stmt(is_elif=True)]
        elif tok.is_kw("else"):
            else_tok = self.advance()
            if self.peek().is_kw("if"):
                nxt = self.peek()
                raise CompileError("syntax.elseif", "Use 'elif' instead of 'else if'.",
                                   else_tok.line, else_tok.col, nxt.end_col,
                                   hint="Write  elif condition:  ('elif' is short for 'else if').")
            orelse = self.block(else_tok)
        return If(kw.line, kw.col, test.end_line, test.end_col, test, body, orelse, is_elif)

    def while_stmt(self) -> While:
        kw = self.advance()
        test = self.condition(kw)
        body = self.block(kw)
        return While(kw.line, kw.col, test.end_line, test.end_col, test, body)

    def for_stmt(self) -> For:
        kw = self.advance()
        tok = self.peek()
        if tok.type != NAME:
            if tok.type == KEYWORD:
                raise self.error("syntax.keyword_as_name",
                                 f"'{tok.value}' is a keyword, so it can't be the loop variable.", tok)
            raise self.error("syntax.unexpected_token", "After 'for' write the name of the loop variable.", tok,
                             hint="For example:  for i in range(5):")
        self.advance()
        target = Name(tok.line, tok.col, tok.line, tok.end_col, tok.value)
        if self.peek().is_op(","):
            raise self.error("syntax.unsupported_feature", "A for loop in UnStick uses one loop variable.",
                             self.peek(), hint="Loop over positions with range(len(items)) when you need the index too.")
        if not self.peek().is_kw("in"):
            bad = self.peek()
            if bad.is_op("="):
                raise self.error("syntax.unexpected_token", "Use 'in' instead of '=' in a for loop.", bad,
                                 hint="For example:  for i in range(10):")
            raise self.error("syntax.unexpected_token", f"Expected 'in' after the loop variable '{tok.value}'.", bad,
                             hint=f"For example:  for {tok.value} in range(5):")
        in_tok = self.advance()
        if self.peek().type in (NEWLINE, EOF) or self.peek().is_op(":"):
            raise self.error("syntax.missing_expression", "What should the loop go through?", in_tok,
                             hint="For example:  for i in range(5):  or  for item in items:")
        iterable = self.expression()
        body = self.block(kw)
        return For(kw.line, kw.col, iterable.end_line, iterable.end_col, target, iterable, body)

    def def_stmt(self) -> FunctionDef:
        kw = self.advance()
        tok = self.peek()
        if tok.type != NAME:
            if tok.type == KEYWORD:
                raise self.error("syntax.keyword_as_name",
                                 f"'{tok.value}' is a keyword, so it can't be a function name.", tok)
            raise self.error("syntax.unexpected_token", "Expected a function name after 'def'.", tok,
                             hint="For example:  def greet(name):")
        name_tok = self.advance()
        if not self.peek().is_op("("):
            bad = self.peek()
            raise self.error("syntax.unexpected_token",
                             "A function definition needs parentheses after its name, even with no parameters.",
                             bad, hint=f"Write  def {name_tok.value}():")
        open_tok = self.advance()
        params: list[str] = []
        while not self.peek().is_op(")"):
            p = self.peek()
            if p.type != NAME:
                if p.type == KEYWORD:
                    raise self.error("syntax.keyword_as_name",
                                     f"'{p.value}' is a keyword, so it can't be a parameter name.", p)
                if p.is_op("*") or p.is_op("**"):
                    raise self.error("syntax.unsupported_feature", "*args and **kwargs are not supported in UnStick.", p)
                if p.type in (NUMBER, STRING):
                    raise self.error("syntax.unexpected_token", "Parameters must be names, not values.", p,
                                     hint="Put the values in the call instead: def add(a, b): ...  then add(2, 3).")
                if p.type in (NEWLINE, EOF) or p.is_op(":"):
                    break
                raise self.error("syntax.unexpected_token", f"Unexpected {p.describe()} in the parameter list.", p)
            self.advance()
            params.append(p.value)
            if self.peek().is_op("="):
                raise self.error("syntax.unsupported_feature",
                                 "Default parameter values are not supported in UnStick.", self.peek(),
                                 hint="Remove '= value' and pass every argument when you call the function.")
            if self.peek().is_op(":") and self.peek(1).type == NAME:
                raise self.error("syntax.unsupported_feature", "Type hints are not supported in UnStick.",
                                 self.peek(), hint="Remove ': type' after the parameter name.")
            if self.peek().is_op(","):
                self.advance()
                continue
            break
        self.expect_close(open_tok, ")")
        body = self.block(kw)
        return FunctionDef(kw.line, kw.col, name_tok.line, name_tok.end_col, name_tok.value, params, body,
                           name_col=name_tok.col)

    def expect_close(self, open_tok: Token, closing: str) -> Token:
        tok = self.peek()
        if tok.is_op(closing):
            return self.advance()
        if tok.line > open_tok.line or tok.type in (NEWLINE, EOF):
            raise CompileError("syntax.unclosed_bracket", f"This '{open_tok.value}' was never closed.",
                               open_tok.line, open_tok.col, open_tok.col + 1,
                               hint=f"Add '{closing}' where the values end.")
        hint = "Did you forget a comma between two values?"
        if tok.is_op("="):
            hint = "Use '==' to compare values. Only print() accepts name=value (sep= and end=)."
        raise self.error("syntax.unexpected_token",
                         f"Expected ',' or '{closing}' here, but found {tok.describe()}.", tok, hint=hint)

    # ---------------------------------------------------------- expressions
    def expression(self) -> Expr:
        return self.or_expr()

    def or_expr(self) -> Expr:
        left = self.and_expr()
        if not self.peek().is_kw("or"):
            return left
        values = [left]
        while self.peek().is_kw("or"):
            self.advance()
            values.append(self.and_expr())
        return BoolOp(left.line, left.col, values[-1].end_line, values[-1].end_col, "or", values)

    def and_expr(self) -> Expr:
        left = self.not_expr()
        if not self.peek().is_kw("and"):
            return left
        values = [left]
        while self.peek().is_kw("and"):
            self.advance()
            values.append(self.not_expr())
        return BoolOp(left.line, left.col, values[-1].end_line, values[-1].end_col, "and", values)

    def not_expr(self) -> Expr:
        tok = self.peek()
        if tok.is_kw("not"):
            self.advance()
            operand = self.not_expr()
            return UnaryOp(tok.line, tok.col, operand.end_line, operand.end_col, "not", operand)
        return self.comparison()

    def comparison(self) -> Expr:
        left = self.sum_expr()
        ops: list[str] = []
        comparators: list[Expr] = []
        while True:
            tok = self.peek()
            if tok.type == OP and tok.value in _COMPARE_OPS:
                self.advance()
                op = tok.value
            elif tok.is_kw("in"):
                self.advance()
                op = "in"
            elif tok.is_kw("not") and self.peek(1).is_kw("in"):
                self.advance()
                self.advance()
                op = "not in"
            else:
                break
            ops.append(op)
            comparators.append(self.sum_expr())
        if not ops:
            return left
        last = comparators[-1]
        return Compare(left.line, left.col, last.end_line, last.end_col, left, ops, comparators)

    def sum_expr(self) -> Expr:
        left = self.term()
        while self.peek().type == OP and self.peek().value in ("+", "-"):
            op = self.advance().value
            right = self.term()
            left = BinOp(left.line, left.col, right.end_line, right.end_col, op, left, right)
        return left

    def term(self) -> Expr:
        left = self.factor()
        while self.peek().type == OP and self.peek().value in ("*", "/", "//", "%"):
            op = self.advance().value
            right = self.factor()
            left = BinOp(left.line, left.col, right.end_line, right.end_col, op, left, right)
        return left

    def factor(self) -> Expr:
        tok = self.peek()
        if tok.type == OP and tok.value in ("-", "+"):
            self.advance()
            operand = self.factor()
            if tok.value == "-" and isinstance(operand, Constant) and type(operand.value) in (int, float):
                return Constant(tok.line, tok.col, operand.end_line, operand.end_col, -operand.value)
            return UnaryOp(tok.line, tok.col, operand.end_line, operand.end_col, tok.value, operand)
        return self.power()

    def power(self) -> Expr:
        base = self.primary()
        if self.peek().is_op("**"):
            self.advance()
            exponent = self.factor()
            return BinOp(base.line, base.col, exponent.end_line, exponent.end_col, "**", base, exponent)
        return base

    def primary(self) -> Expr:
        expr = self.atom()
        while True:
            tok = self.peek()
            if tok.is_op("("):
                expr = self.call(expr)
            elif tok.is_op("["):
                expr = self.subscript(expr)
            elif tok.is_op("."):
                self.advance()
                name = self.peek()
                if name.type not in (NAME, KEYWORD):
                    raise self.error("syntax.unexpected_token", "Expected a method name after '.'.", name,
                                     hint="For example: items.append(5)")
                self.advance()
                expr = Attribute(expr.line, expr.col, name.line, name.end_col, expr, name.value)
            else:
                return expr

    def call(self, func: Expr) -> Call:
        open_tok = self.advance()
        args: list[Expr] = []
        keywords: list[Keyword] = []
        while not self.peek().is_op(")"):
            tok = self.peek()
            if tok.type in (NEWLINE, EOF):
                break
            if tok.type == NAME and self.peek(1).is_op("="):
                self.advance()
                self.advance()
                value = self.expression()
                keywords.append(Keyword(tok.value, value, tok.line, tok.col))
            else:
                if keywords:
                    raise self.error("syntax.unexpected_token",
                                     "Values without a name must come before named values like end=...", tok)
                args.append(self.expression())
            if self.peek().is_op(","):
                self.advance()
                continue
            break
        close = self.expect_close(open_tok, ")")
        return Call(func.line, func.col, close.line, close.end_col, func, args, keywords)

    def subscript(self, value: Expr) -> Expr:
        open_tok = self.advance()
        if self.peek().is_op("]"):
            raise self.error("syntax.missing_expression", "Put an index between the brackets.", self.peek(),
                             hint="For example: items[0] is the first item.")
        lower = upper = step = None
        is_slice = False
        if not self.peek().is_op(":"):
            lower = self.expression()
        if self.peek().is_op(":"):
            is_slice = True
            self.advance()
            if not self.peek().is_op("]") and not self.peek().is_op(":"):
                upper = self.expression()
            if self.peek().is_op(":"):
                self.advance()
                if not self.peek().is_op("]"):
                    step = self.expression()
        if self.peek().is_op(","):
            raise self.error("syntax.unsupported_feature", "Use one index per pair of brackets.", self.peek(),
                             hint="For a list of lists write grid[row][col], not grid[row, col].")
        close = self.expect_close(open_tok, "]")
        if is_slice:
            return Slice(value.line, value.col, close.line, close.end_col, value, lower, upper, step)
        assert lower is not None
        return Subscript(value.line, value.col, close.line, close.end_col, value, lower)

    def atom(self) -> Expr:
        tok = self.peek()
        if tok.type == NUMBER:
            self.advance()
            return Constant(tok.line, tok.col, tok.line, tok.end_col, tok.value)
        if tok.type == STRING:
            self.advance()
            if self.peek().type == STRING:
                raise self.error("syntax.unexpected_token", "Two pieces of text are next to each other.", self.peek(),
                                 hint="Join them with +, or separate them with a comma inside print().")
            return Constant(tok.line, tok.col, tok.line, tok.end_col, tok.value)
        if tok.type == NAME:
            self.advance()
            return Name(tok.line, tok.col, tok.line, tok.end_col, tok.value)
        if tok.type == KEYWORD:
            if tok.value in ("True", "False", "None"):
                self.advance()
                value = {"True": True, "False": False, "None": None}[tok.value]
                return Constant(tok.line, tok.col, tok.line, tok.end_col, value)
            raise self.error("syntax.keyword_as_name",
                             f"'{tok.value}' is a keyword and can't be used here.", tok,
                             hint="Keywords like if, for, while and def start statements; they can't be used as values or names.")
        if tok.is_op("("):
            open_tok = self.advance()
            if self.peek().is_op(")"):
                raise self.error("syntax.unsupported_feature", "Empty parentheses () would be a tuple, which UnStick doesn't have.",
                                 self.peek())
            inner = self.expression()
            if self.peek().is_op(","):
                raise self.error("syntax.unsupported_feature",
                                 "Values separated by commas inside ( ) would make a tuple, which UnStick doesn't have.",
                                 self.peek(), hint="Use a list [a, b] instead.")
            self.expect_close(open_tok, ")")
            return inner
        if tok.is_op("["):
            open_tok = self.advance()
            elements: list[Expr] = []
            while not self.peek().is_op("]"):
                if self.peek().type in (NEWLINE, EOF):
                    break
                elements.append(self.expression())
                if self.peek().is_op(","):
                    self.advance()
                    continue
                break
            close = self.expect_close(open_tok, "]")
            return ListLit(open_tok.line, open_tok.col, close.line, close.end_col, elements)
        raise self.missing_expression(tok)

    def missing_expression(self, tok: Token) -> CompileError:
        prev = self.prev
        if tok.type in (NEWLINE, EOF, DEDENT) or (tok.type == OP and tok.value in (")", "]", ",", ":", ";")):
            if prev is not None and (prev.type == OP and prev.value not in ("(", "[", ",")
                                     or prev.type == KEYWORD):
                message = f"Expected a value after '{prev.value}'."
            else:
                message = "Expected a value here."
            pos = tok if tok.type not in (NEWLINE, EOF, DEDENT) or prev is None else prev
            col = pos.col if pos is tok else pos.end_col
            return CompileError("syntax.missing_expression", message, pos.line, col, col + 1)
        if tok.is_op("="):
            return self.error("syntax.assign_in_condition", "Unexpected '='. Use '==' to compare values.", tok)
        if tok.type == OP and tok.value in ("*", "/", "//", "%", "**", "<", ">", "==", "<=", ">=", "!="):
            return self.error("syntax.missing_expression", f"Expected a value before '{tok.value}'.", tok)
        return self.error("syntax.unexpected_token", f"Unexpected {tok.describe()}.", tok)


def _example_header(keyword: str) -> str:
    return {
        "if": "if x > 0:",
        "elif": "elif x == 0:",
        "else": "else:",
        "while": "while count < 10:",
        "for": "for i in range(5):",
        "def": "def greet(name):",
    }.get(keyword, f"{keyword} ...:")
