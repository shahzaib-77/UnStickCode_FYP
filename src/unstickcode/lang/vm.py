"""The UnStick virtual machine: a stack-based bytecode interpreter.

The VM never recurses in Python for UnStick function calls; all state lives
in explicit frames, so execution can pause at any statement (debugger), wait
for keyboard input, or yield to the GUI after a budget of instructions.
"""

from __future__ import annotations

import itertools
import math
from collections import deque
from typing import Any, Callable

from .builtins import BUILTINS, INPUT_BUILTIN, call_method, check_len
from .bytecode import (
    BINARY_ADD, BINARY_MUL, BINARY_OP, BINARY_SUB, BUILD_LIST, CALL, CALL_METHOD, COMPARE_OP, DUP_TOP,
    DUP_TOP_TWO, FOR_ITER, GET_ITER, HALT, JUMP, JUMP_IF_FALSE_OR_POP, JUMP_IF_TRUE_OR_POP, LOAD_CONST,
    LOAD_FAST, LOAD_GLOBAL, MAKE_FUNCTION, NOP, POP_JUMP_IF_FALSE, POP_JUMP_IF_TRUE, POP_TOP, RETURN_VALUE,
    REVERSE, ROT_THREE, ROT_TWO, SLICE, STORE_FAST, STORE_GLOBAL, STORE_SUBSCR, SUBSCR, UNARY_NEG,
    UNARY_NOT, UNARY_POS, CodeObject, Program,
)
from .errors import RuntimeErrorInfo, TraceEntry, UnStickRuntimeError
from .limits import Limits
from .snapshot import Access
from .values import (
    UNBOUND, BuiltinFunction, BuiltinType, FunctionValue, SeqIter, UList, describe, new_list, short_repr,
    to_str,
)

READY = "ready"
RUNNING = "running"
PAUSED = "paused"
WAITING_INPUT = "waiting_input"
FINISHED = "finished"
ERROR = "error"
STOPPED = "stopped"

_MISSING = object()


class Frame:
    __slots__ = ("code", "locals", "stack", "pc", "frame_id", "args_text", "cur_line", "fresh")

    def __init__(self, code: CodeObject, locals_: list | None, frame_id: int, args_text: str = ""):
        self.code = code
        self.locals = locals_
        self.stack: list = []
        self.pc = 0
        self.frame_id = frame_id
        self.args_text = args_text
        self.cur_line = code.first_line
        self.fresh = True

    @property
    def name(self) -> str:
        return self.code.name


class VM:
    def __init__(self, program: Program | None, limits: Limits | None = None, inputs=None,
                 interactive: bool = False, globals_dict: dict | None = None):
        self.program = program
        self.limits = limits or Limits()
        self.globals: dict[str, Any] = {} if globals_dict is None else globals_dict
        self.builtins = BUILTINS
        self.frames: list[Frame] = []
        self.inputs: deque[str] = deque(str(x) for x in (inputs or []))
        self.interactive = interactive
        self.state = READY
        self.error: RuntimeErrorInfo | None = None
        self.result_value: Any = None
        self.steps = 0
        self.statements = 0
        self.max_depth_seen = 0
        self.line_counts: dict[int, int] = {}
        self.inputs_consumed = 0
        self.cur_line = 0
        self.prev_line: int | None = None
        self._out: list[str] = []
        self._printed: list[str] = []
        self.out_len = 0
        self._prompt_shown = False
        self.waiting_prompt: str | None = None
        self._frame_ids = itertools.count(1)
        # debugger integration
        self.check_statements = False
        self.check_returns = False
        self.track_access = False
        self.accesses: list[Access] = []
        self.skip_hooks_once = False
        self.stmt_hook: Callable[[Frame, int], bool] | None = None
        self.return_hook: Callable[[Frame, Any], bool] | None = None

    # ------------------------------------------------------------ setup
    def start(self) -> None:
        assert self.program is not None
        frame = Frame(self.program.module, None, next(self._frame_ids))
        self.frames = [frame]
        self.cur_line = 0

    def start_code(self, code: CodeObject) -> None:
        self.frames = [Frame(code, None, next(self._frame_ids))]

    def start_call(self, func: FunctionValue, args: list) -> None:
        code = func.code
        if len(args) != len(code.params):
            raise ValueError(f"{func.name}() takes {len(code.params)} arguments, got {len(args)}")
        locals_ = list(args) + [UNBOUND] * (len(code.varnames) - len(args))
        self.frames = [Frame(code, locals_, next(self._frame_ids), _args_text(code, args))]

    # ----------------------------------------------------------- output
    @property
    def stdout(self) -> str:
        return "".join(self._out)

    @property
    def printed(self) -> str:
        return "".join(self._printed)

    def write(self, text: str, printed: bool = True) -> None:
        if not text:
            return
        limit = self.limits.max_output_chars
        if self.out_len + len(text) > limit:
            room = max(0, limit - self.out_len)
            if room:
                self._out.append(text[:room])
                if printed:
                    self._printed.append(text[:room])
                self.out_len += room
            raise UnStickRuntimeError(
                "OutputLimitError",
                f"The program printed more than {limit:,} characters, so it was stopped.",
                "max_output", "Check for a loop that prints without stopping.",
            )
        self._out.append(text)
        if printed:
            self._printed.append(text)
        self.out_len += len(text)

    def provide_input(self, text: str) -> None:
        self.inputs.append(text)
        if self.state == WAITING_INPUT:
            self.state = READY
            self.waiting_prompt = None

    def stop(self) -> None:
        if self.state not in (FINISHED, ERROR):
            self.state = STOPPED
            line = self.frames[-1].cur_line if self.frames else self.cur_line
            self.error = RuntimeErrorInfo("StoppedError", "The program was stopped.", line, detail="stopped",
                                          traceback=self._traceback(line))

    @property
    def depth(self) -> int:
        return len(self.frames) - 1

    # ------------------------------------------------------------- errors
    def _traceback(self, error_line: int) -> list[TraceEntry]:
        entries = [TraceEntry(f.code.name, f.cur_line) for f in self.frames]
        if entries:
            entries[-1] = TraceEntry(entries[-1].function, error_line)
        if len(entries) > 12:
            hidden = len(entries) - 10
            entries = entries[:5] + [TraceEntry(f"... {hidden} more calls ...", 0)] + entries[-5:]
        return entries

    def _fail(self, exc: BaseException, frame: Frame, index: int) -> None:
        if isinstance(exc, UnStickRuntimeError):
            kind, message, detail, hint = exc.kind, exc.message, exc.detail, exc.hint
        else:
            kind, message, detail, hint = _translate_python_error(exc)
        code = frame.code
        if 0 <= index < len(code.spans):
            line, col, _end_line, end_col = code.spans[index]
            if line == 0:
                line, col, end_col = frame.cur_line, 0, 0
        else:
            line, col, end_col = frame.cur_line, 0, 0
        if kind in ("StepLimitError",):
            line, col, end_col = frame.cur_line, 0, 0
        self.error = RuntimeErrorInfo(
            kind=kind, message=message, line=line, col=col,
            end_col=end_col if end_col and end_col > col else None,
            detail=detail, hint=hint, traceback=self._traceback(line),
        )
        self.state = ERROR

    def _name_error(self, name: str) -> UnStickRuntimeError:
        first = self.program.first_assignment.get(name) if self.program else None
        if first is not None:
            return UnStickRuntimeError(
                "NameError", f"'{name}' doesn't have a value yet.", "undefined_name",
                f"It first gets a value on line {first}, which hasn't run at this point.",
            )
        return UnStickRuntimeError("NameError", f"The name '{name}' is not defined.", "undefined_name",
                                   f"Give '{name}' a value before using it.")

    def _unbound_error(self, frame: Frame, name: str) -> UnStickRuntimeError:
        func = frame.code.name
        if name in self.globals:
            hint = (f"Because {func}() assigns '{name}', Python rules make it a local variable of {func}(). "
                    f"Pass the value in as a parameter, or add 'global {name}' at the top of {func}().")
        else:
            hint = "Give it a value earlier in the function."
        return UnStickRuntimeError("UnboundLocalError",
                                   f"'{name}' is used before it gets a value inside {func}().",
                                   "unbound_local", hint)

    # ---------------------------------------------------------- the loop
    def run(self, budget: int = 1 << 60) -> str:
        if self.state in (FINISHED, ERROR, STOPPED):
            return self.state
        if self.state == WAITING_INPUT and not self.inputs:
            return WAITING_INPUT
        if not self.frames:
            self.state = FINISHED
            return FINISHED
        self.state = RUNNING
        self.waiting_prompt = None

        _LOAD_FAST, _LOAD_CONST, _LOAD_GLOBAL, _STORE_FAST, _STORE_GLOBAL = (
            LOAD_FAST, LOAD_CONST, LOAD_GLOBAL, STORE_FAST, STORE_GLOBAL)
        _BINARY_ADD, _BINARY_SUB, _BINARY_MUL, _BINARY_OP, _COMPARE_OP = (
            BINARY_ADD, BINARY_SUB, BINARY_MUL, BINARY_OP, COMPARE_OP)
        _POP_JUMP_IF_FALSE, _POP_JUMP_IF_TRUE, _JUMP, _FOR_ITER, _CALL = (
            POP_JUMP_IF_FALSE, POP_JUMP_IF_TRUE, JUMP, FOR_ITER, CALL)
        _SUBSCR, _POP_TOP, _RETURN_VALUE, _CALL_METHOD, _STORE_SUBSCR = (
            SUBSCR, POP_TOP, RETURN_VALUE, CALL_METHOD, STORE_SUBSCR)
        _BUILD_LIST, _JUMP_IF_FALSE_OR_POP, _JUMP_IF_TRUE_OR_POP, _GET_ITER = (
            BUILD_LIST, JUMP_IF_FALSE_OR_POP, JUMP_IF_TRUE_OR_POP, GET_ITER)
        _UNARY_NEG, _UNARY_NOT, _UNARY_POS, _DUP_TOP, _DUP_TOP_TWO = (
            UNARY_NEG, UNARY_NOT, UNARY_POS, DUP_TOP, DUP_TOP_TWO)
        _ROT_TWO, _ROT_THREE, _REVERSE, _SLICE, _MAKE_FUNCTION, _HALT, _NOP = (
            ROT_TWO, ROT_THREE, REVERSE, SLICE, MAKE_FUNCTION, HALT, NOP)

        frames = self.frames
        frame = frames[-1]
        code = frame.code
        ops, args, flags, lines = code.ops, code.args, code.stmt_start, code.lines
        stack = frame.stack
        locs = frame.locals
        pc = frame.pc
        glob = self.globals
        builtins = self.builtins
        steps = self.steps
        max_steps = self.limits.max_steps
        limit = steps + budget
        if limit > max_steps:
            limit = max_steps
        max_depth = self.limits.max_depth
        max_int = self.limits.max_int
        check = self.check_statements
        check_ret = self.check_returns
        skip = self.skip_hooks_once
        self.skip_hooks_once = False
        track = self.track_access
        accesses = self.accesses
        line_counts = self.line_counts
        missing = _MISSING
        unbound = UNBOUND

        try:
            while True:
                if steps >= limit:
                    frame.pc = pc
                    self.steps = steps
                    if steps >= max_steps:
                        raise UnStickRuntimeError(
                            "StepLimitError",
                            f"The program ran {max_steps:,} steps without finishing, so it was stopped.",
                            "max_steps",
                            "This usually means a loop never ends. Check that the loop condition eventually "
                            "becomes False (for example, that the counter changes inside the loop).",
                        )
                    return RUNNING
                if flags[pc]:
                    line = lines[pc]
                    if check:
                        if skip:
                            skip = False
                        else:
                            frame.pc = pc
                            self.steps = steps
                            if self.stmt_hook(frame, line):  # type: ignore[misc]
                                self.state = PAUSED
                                return PAUSED
                    self.statements += 1
                    line_counts[line] = line_counts.get(line, 0) + 1
                    frame.cur_line = line
                    frame.fresh = False
                    self.prev_line = self.cur_line
                    self.cur_line = line
                    if track:
                        accesses.clear()
                op = ops[pc]
                arg = args[pc]
                pc += 1
                steps += 1

                if op == _LOAD_FAST:
                    value = locs[arg]
                    if value is unbound:
                        raise self._unbound_error(frame, code.varnames[arg])
                    stack.append(value)
                elif op == _LOAD_CONST:
                    stack.append(arg)
                elif op == _LOAD_GLOBAL:
                    value = glob.get(arg, missing)
                    if value is missing:
                        value = builtins.get(arg, missing)
                        if value is missing:
                            raise self._name_error(arg)
                    stack.append(value)
                elif op == _STORE_FAST:
                    locs[arg] = stack.pop()
                elif op == _STORE_GLOBAL:
                    glob[arg] = stack.pop()
                elif op == _BINARY_ADD:
                    b = stack.pop()
                    a = stack[-1]
                    if type(a) is int and type(b) is int:
                        stack[-1] = a + b
                    else:
                        stack[-1] = binary_op(self, "+", a, b, False)
                elif op == _COMPARE_OP:
                    b = stack.pop()
                    a = stack[-1]
                    fn = arg[1]
                    if fn is not None and type(a) is int and type(b) is int:
                        stack[-1] = fn(a, b)
                    else:
                        stack[-1] = compare_op(arg[0], fn, a, b)
                elif op == _POP_JUMP_IF_FALSE:
                    if not stack.pop():
                        pc = arg
                elif op == _JUMP:
                    pc = arg
                elif op == _FOR_ITER:
                    it = stack[-1]
                    seq = it.seq
                    i = it.i + 1
                    if i < len(seq):
                        it.i = i
                        stack.append(seq[i])
                        if track and type(seq) is UList:
                            accesses.append(Access(seq.oid, i, "iter", arg[1]))
                    else:
                        stack.pop()
                        pc = arg[0]
                elif op == _CALL:
                    nargs, kwnames = arg
                    kwargs = None
                    if kwnames is not None:
                        nkw = len(kwnames)
                        kwvals = stack[-nkw:]
                        del stack[-nkw:]
                        kwargs = dict(zip(kwnames, kwvals))
                    if nargs:
                        cargs = stack[-nargs:]
                        del stack[-nargs:]
                    else:
                        cargs = []
                    func = stack.pop()
                    tf = type(func)
                    if tf is FunctionValue:
                        fcode = func.code
                        if nargs != len(fcode.params) or kwargs:
                            raise _call_arity_error(func, nargs, bool(kwargs))
                        if len(frames) > max_depth:
                            raise UnStickRuntimeError(
                                "RecursionError",
                                f"Too many calls inside calls (more than {max_depth:,}). "
                                f"{func.name}() probably keeps calling itself without stopping.",
                                "max_depth",
                                f"Check the base case of {func.name}(): there must be an 'if' that returns without "
                                f"calling {func.name}() again, and every call must move closer to it.",
                            )
                        frame.pc = pc
                        nvars = len(fcode.varnames)
                        new_locals = cargs if nvars == nargs else cargs + [unbound] * (nvars - nargs)
                        new_frame = Frame(fcode, new_locals, next(self._frame_ids), _args_text(fcode, cargs))
                        frames.append(new_frame)
                        if len(frames) - 1 > self.max_depth_seen:
                            self.max_depth_seen = len(frames) - 1
                        frame = new_frame
                        code = fcode
                        ops, args, flags, lines = code.ops, code.args, code.stmt_start, code.lines
                        stack = frame.stack
                        locs = frame.locals
                        pc = 0
                    elif func is INPUT_BUILTIN:
                        if len(cargs) > 1 or kwargs:
                            raise UnStickRuntimeError("TypeError", "input() takes at most one value (the prompt).",
                                                      "arg_count")
                        prompt = to_str(cargs[0]) if cargs else ""
                        if self.inputs:
                            if not self._prompt_shown:
                                self.write(prompt, printed=False)
                            self._prompt_shown = False
                            self.inputs_consumed += 1
                            stack.append(self.inputs.popleft())
                        elif self.interactive:
                            if not self._prompt_shown:
                                self.write(prompt, printed=False)
                                self._prompt_shown = True
                            stack.append(func)
                            stack.extend(cargs)
                            pc -= 1
                            steps -= 1
                            frame.pc = pc
                            self.steps = steps
                            self.waiting_prompt = prompt
                            self.state = WAITING_INPUT
                            return WAITING_INPUT
                        else:
                            if not self._prompt_shown and prompt:
                                self.write(prompt, printed=False)
                            raise UnStickRuntimeError(
                                "InputError",
                                "The program asked for input, but there was no more input to give it.",
                                "no_more_input",
                                "Check how many times input() is called. Tests give a fixed number of input lines.",
                            )
                    elif tf is BuiltinFunction or tf is BuiltinType:
                        stack.append(func.impl(self, cargs, kwargs))
                    else:
                        raise _not_callable(func)
                elif op == _SUBSCR:
                    idx = stack.pop()
                    obj = stack[-1]
                    if type(idx) is int and type(obj) is UList:
                        n = len(obj)
                        if -n <= idx < n:
                            stack[-1] = obj[idx]
                            if track:
                                accesses.append(Access(obj.oid, idx if idx >= 0 else idx + n, "read", arg))
                            continue
                    stack[-1] = subscript_get(self, obj, idx, arg)
                elif op == _BINARY_SUB:
                    b = stack.pop()
                    a = stack[-1]
                    if type(a) is int and type(b) is int:
                        stack[-1] = a - b
                    else:
                        stack[-1] = binary_op(self, "-", a, b, False)
                elif op == _BINARY_MUL:
                    b = stack.pop()
                    a = stack[-1]
                    if type(a) is int and type(b) is int:
                        result = a * b
                        if result > max_int or result < -max_int:
                            raise _too_large()
                        stack[-1] = result
                    else:
                        stack[-1] = binary_op(self, "*", a, b, False)
                elif op == _BINARY_OP:
                    b = stack.pop()
                    stack[-1] = binary_op(self, arg[0], stack[-1], b, arg[1])
                elif op == _POP_TOP:
                    stack.pop()
                elif op == _RETURN_VALUE:
                    if check_ret:
                        if skip:
                            skip = False
                        else:
                            frame.pc = pc - 1
                            self.steps = steps - 1
                            if self.return_hook(frame, stack[-1] if stack else None):  # type: ignore[misc]
                                self.state = PAUSED
                                return PAUSED
                    value = stack.pop() if stack else None
                    frames.pop()
                    if not frames:
                        self.result_value = value
                        self.steps = steps
                        frames.append(frame)  # keep the finished frame for the final snapshot
                        frame.pc = pc - 1
                        self.state = FINISHED
                        return FINISHED
                    frame = frames[-1]
                    code = frame.code
                    ops, args, flags, lines = code.ops, code.args, code.stmt_start, code.lines
                    stack = frame.stack
                    locs = frame.locals
                    pc = frame.pc
                    stack.append(value)
                elif op == _POP_JUMP_IF_TRUE:
                    if stack.pop():
                        pc = arg
                elif op == _CALL_METHOD:
                    name, n = arg
                    if n:
                        margs = stack[-n:]
                        del stack[-n:]
                    else:
                        margs = []
                    stack[-1] = call_method(self, stack[-1], name, margs)
                elif op == _STORE_SUBSCR:
                    idx = stack.pop()
                    obj = stack.pop()
                    value = stack.pop()
                    subscript_set(self, obj, idx, value, arg)
                elif op == _BUILD_LIST:
                    if arg:
                        items = stack[-arg:]
                        del stack[-arg:]
                    else:
                        items = ()
                    stack.append(new_list(items))
                elif op == _JUMP_IF_FALSE_OR_POP:
                    if not stack[-1]:
                        pc = arg
                    else:
                        stack.pop()
                elif op == _JUMP_IF_TRUE_OR_POP:
                    if stack[-1]:
                        pc = arg
                    else:
                        stack.pop()
                elif op == _GET_ITER:
                    stack[-1] = get_iter(stack[-1])
                elif op == _UNARY_NOT:
                    stack[-1] = not stack[-1]
                elif op == _UNARY_NEG:
                    v = stack[-1]
                    tv = type(v)
                    if tv is int or tv is float:
                        stack[-1] = -v
                    elif tv is bool:
                        stack[-1] = -int(v)
                    else:
                        raise _unary_error("-", v)
                elif op == _UNARY_POS:
                    v = stack[-1]
                    tv = type(v)
                    if tv is bool:
                        stack[-1] = int(v)
                    elif tv is not int and tv is not float:
                        raise _unary_error("+", v)
                elif op == _DUP_TOP:
                    stack.append(stack[-1])
                elif op == _DUP_TOP_TWO:
                    stack.extend(stack[-2:])
                elif op == _ROT_TWO:
                    stack[-1], stack[-2] = stack[-2], stack[-1]
                elif op == _ROT_THREE:
                    v = stack.pop()
                    stack.insert(-2, v)
                elif op == _REVERSE:
                    stack[-arg:] = stack[-arg:][::-1]
                elif op == _SLICE:
                    has_lower, has_upper, has_step = arg
                    step_v = stack.pop() if has_step else None
                    upper_v = stack.pop() if has_upper else None
                    lower_v = stack.pop() if has_lower else None
                    stack[-1] = slice_get(stack[-1], lower_v, upper_v, step_v)
                elif op == _MAKE_FUNCTION:
                    stack.append(FunctionValue(arg.name, arg))
                elif op == _HALT:
                    frame.pc = pc - 1
                    self.steps = steps
                    self.state = FINISHED
                    return FINISHED
                elif op == _NOP:
                    pass
                else:  # pragma: no cover
                    raise RuntimeError(f"unknown opcode {op}")
        except Exception as exc:  # noqa: BLE001 - every failure becomes a student-facing error
            if isinstance(exc, UnStickRuntimeError) and exc.kind == "StepLimitError":
                index = pc
            else:
                index = pc - 1
            frame.pc = pc
            self.steps = steps
            self._fail(exc, frame, index)
            return ERROR


# ------------------------------------------------------------ operations
_OP_VERBS = {"+": "add", "-": "subtract", "*": "multiply", "/": "divide", "//": "divide",
             "%": "take the remainder of", "**": "raise"}


def _too_large() -> UnStickRuntimeError:
    return UnStickRuntimeError("MemoryLimitError", "This number became too large (thousands of digits).",
                               "too_large", "Check for a calculation that grows without limit.")


def _check_int(vm: VM, value):
    if type(value) is int:
        max_int = vm.limits.max_int
        if value > max_int or value < -max_int:
            raise _too_large()
    return value


def binary_op(vm: VM, sym: str, a, b, inplace: bool):
    ta = type(a)
    tb = type(b)
    num_a = ta is int or ta is float or ta is bool
    num_b = tb is int or tb is float or tb is bool
    if num_a and num_b:
        if sym == "+":
            return a + b
        if sym == "-":
            return a - b
        if sym == "*":
            return _check_int(vm, a * b)
        if sym in ("/", "//", "%"):
            if b == 0:
                what = {"/": "Division", "//": "Division", "%": "Taking the remainder (%)"}[sym]
                raise UnStickRuntimeError("ZeroDivisionError", f"{what} by zero is not possible.", "division_by_zero",
                                          "Check that the value on the right side is not 0 before dividing.")
            try:
                if sym == "/":
                    return a / b
                if sym == "//":
                    return a // b
                return a % b
            except OverflowError:
                raise _too_large() from None
        if sym == "**":
            return _power(vm, a, b)
    if sym == "+":
        if ta is str and tb is str:
            check_len(vm, len(a) + len(b))
            return a + b
        if ta is UList and tb is UList:
            check_len(vm, len(a) + len(b))
            if inplace:
                a.extend(b)
                return a
            return new_list(list.__add__(a, b))
        if ta is str and num_b:
            raise UnStickRuntimeError(
                "TypeError", f"Can't add text and a number: {short_repr(a, 30)} + {short_repr(b, 30)}.",
                "concat_str_int",
                "Turn the number into text with str(), for example  \"Total: \" + str(total).",
            )
        if num_a and tb is str:
            raise UnStickRuntimeError(
                "TypeError", f"Can't add a number and text: {short_repr(a, 30)} + {short_repr(b, 30)}.",
                "concat_str_int",
                "If the text holds a number (values from input() are always text), convert it first with "
                "int(...) or float(...). To build a message, use str(number) instead.",
            )
        if ta is UList:
            raise UnStickRuntimeError("TypeError", f"Can't add {describe(b)} to a list with +.", "unsupported_operand",
                                      "To add one item to a list, use items.append(x). To join two lists, both must be lists.")
    if sym == "*":
        if (ta is str or ta is UList) and (tb is int or tb is bool):
            check_len(vm, len(a) * max(0, int(b)))
            result = a * b
            return new_list(result) if ta is UList else result
        if (ta is int or ta is bool) and (tb is str or tb is UList):
            check_len(vm, len(b) * max(0, int(a)))
            result = a * b
            return new_list(result) if tb is UList else result
        if ta is str and tb is str:
            raise UnStickRuntimeError("TypeError", "Can't multiply text by text.", "unsupported_operand",
                                      "Values from input() are text. Convert them with int(...) before multiplying.")
        if (ta is str or ta is UList) and tb is float:
            raise UnStickRuntimeError("TypeError", "Text and lists can only be repeated a whole number of times.",
                                      "unsupported_operand", "Use int(...) to turn the number into a whole number.")
    if sym == "%" and ta is str:
        raise UnStickRuntimeError("TypeError", "UnStick doesn't support % for formatting text.", "unsupported_operand",
                                  "Build the text with + and str(), e.g. \"Score: \" + str(score).")
    hint = None
    if a is None or b is None:
        hint = "One of the values is None. Did a function forget to return its result?"
    elif (ta is str and num_b) or (num_a and tb is str):
        hint = "One value is text. Values from input() are text; convert them with int(...) or float(...) first."
    elif ta is str and tb is str and sym == "-":
        hint = "To remove part of a text, use text.replace(part, '')."
    elif ta is UList and tb is not UList and sym == "-":
        hint = "To remove an item from a list, use items.remove(x)."
    verb = _OP_VERBS.get(sym, "combine")
    raise UnStickRuntimeError(
        "TypeError", f"Can't use '{sym}' with {describe(a)} and {describe(b)} (can't {verb} them).",
        "unsupported_operand", hint,
    )


def _power(vm: VM, a, b):
    try:
        if (type(a) is int or type(a) is bool) and (type(b) is int or type(b) is bool):
            if b >= 0 and abs(a) > 1 and b * math.log10(abs(a)) > vm.limits.max_int_digits:
                raise _too_large()
            if b < 0 and a == 0:
                raise UnStickRuntimeError("ZeroDivisionError", "0 can't be raised to a negative power.",
                                          "division_by_zero")
            return a ** b
        result = a ** b
    except OverflowError:
        raise _too_large() from None
    except ZeroDivisionError:
        raise UnStickRuntimeError("ZeroDivisionError", "0 can't be raised to a negative power.",
                                  "division_by_zero") from None
    if type(result) is complex:
        raise UnStickRuntimeError("ValueError", "The result is not a real number "
                                  "(a negative number raised to a fractional power).", "bad_argument")
    return result


def compare_op(sym: str, fn, a, b):
    if sym == "==":
        return a == b
    if sym == "!=":
        return a != b
    if sym == "in" or sym == "not in":
        tb = type(b)
        if tb is UList or tb is range:
            result = a in b
        elif tb is str:
            if type(a) is not str:
                raise UnStickRuntimeError(
                    "TypeError", f"'in' with text needs text on the left, but got {describe(a)}.",
                    "compare_mismatch", "For example: 'a' in word. Convert numbers with str(...).",
                )
            result = a in b
        else:
            raise UnStickRuntimeError(
                "TypeError", f"'in' needs a list, text or range on the right, but got {describe(b)}.",
                "not_iterable", "Did you mean to compare with == ?",
            )
        return result if sym == "in" else not result
    try:
        return fn(a, b)
    except TypeError:
        hint = None
        ta, tb = type(a), type(b)
        if (ta is str and tb in (int, float)) or (tb is str and ta in (int, float)):
            hint = "One value is text and the other is a number. Values from input() are text; use int(...) first."
        elif a is None or b is None:
            hint = "One value is None. Did a function forget to return its result?"
        raise UnStickRuntimeError(
            "TypeError", f"Can't compare {describe(a)} with {describe(b)} using '{sym}'.", "compare_mismatch", hint,
        ) from None


def _index_error(obj, idx: int, storing: bool = False) -> UnStickRuntimeError:
    n = len(obj)
    t = type(obj)
    kind = "list" if t is UList else ("text" if t is str else "range")
    unit = "character" if t is str else "item"
    if n == 0:
        message = f"Position {idx} doesn't exist because the {kind} is empty."
        hint = "Check that it has items first, e.g. if len(items) > 0:"
        if storing:
            hint = "Use append(x) to add items to an empty list."
    else:
        plural = "s" if n != 1 else ""
        action = "store at" if storing else "use"
        message = (f"Can't {action} position {idx}: the {kind} has {n} {unit}{plural}, "
                   f"so the positions are 0 to {n - 1}.")
        if storing:
            hint = "Use append(x) to add a new item at the end of a list."
        elif idx == n:
            hint = f"Positions start at 0, so the last {unit} is at position {n - 1} (len - 1). Check loop limits like range(len(x))."
        elif idx < 0:
            hint = f"Negative positions count from the end; the smallest allowed is {-n}."
        else:
            hint = "Check the value of the index and the length of the list."
    return UnStickRuntimeError("IndexError", message, "index_out_of_range", hint)


def _index_type_error(idx) -> UnStickRuntimeError:
    hint = None
    if type(idx) is float:
        hint = "Use // for whole-number division, or int(...) to convert."
    elif type(idx) is str:
        hint = "This is text. Did you forget int() around input()?"
    elif idx is None:
        hint = "The index is None. Did a function forget to return its result?"
    return UnStickRuntimeError("TypeError", f"Positions (indexes) must be whole numbers, not {describe(idx)}.",
                               "index_not_int", hint)


def subscript_get(vm: VM, obj, idx, label: str):
    t = type(obj)
    if t is UList or t is str or t is range:
        ti = type(idx)
        if ti is int or ti is bool:
            idx = int(idx)
            n = len(obj)
            if -n <= idx < n:
                if vm.track_access and t is UList:
                    vm.accesses.append(Access(obj.oid, idx if idx >= 0 else idx + n, "read", label))
                return obj[idx]
            raise _index_error(obj, idx)
        raise _index_type_error(idx)
    if obj is None:
        raise UnStickRuntimeError("TypeError", "None can't be indexed with [ ].", "not_subscriptable",
                                  "This value is None. Did a function forget to return its result?")
    hint = "Only lists, text and ranges have positions."
    if t is int:
        hint = "Only lists, text and ranges have positions. To get a digit, use str(n)[i]."
    raise UnStickRuntimeError("TypeError", f"{describe(obj).capitalize()} can't be indexed with [ ].",
                              "not_subscriptable", hint)


def subscript_set(vm: VM, obj, idx, value, label: str) -> None:
    t = type(obj)
    if t is UList:
        ti = type(idx)
        if ti is int or ti is bool:
            idx = int(idx)
            n = len(obj)
            if -n <= idx < n:
                obj[idx] = value
                if vm.track_access:
                    vm.accesses.append(Access(obj.oid, idx if idx >= 0 else idx + n, "write", label))
                return
            raise _index_error(obj, idx, storing=True)
        raise _index_type_error(idx)
    if t is str:
        raise UnStickRuntimeError("TypeError", "Text can't be changed one character at a time.", "immutable_str",
                                  "Build a new text instead, e.g. word = word[:i] + 'x' + word[i + 1:].")
    raise UnStickRuntimeError("TypeError", f"Can't store items in {describe(obj)} with [ ].", "not_subscriptable",
                              "Only lists can have their items changed.")


def slice_get(obj, lower, upper, step):
    for part in (lower, upper, step):
        if part is not None and type(part) is not int and type(part) is not bool:
            raise _index_type_error(part)
    if step == 0:
        raise UnStickRuntimeError("ValueError", "A slice step can't be 0.", "bad_argument")
    t = type(obj)
    if t is UList:
        return new_list(list.__getitem__(obj, slice(lower, upper, step)))
    if t is str or t is range:
        return obj[lower:upper:step]
    raise UnStickRuntimeError("TypeError", f"{describe(obj).capitalize()} can't be sliced with [ : ].",
                              "not_subscriptable", "Only lists, text and ranges can be sliced.")


def get_iter(obj) -> SeqIter:
    t = type(obj)
    if t is UList or t is str or t is range:
        return SeqIter(obj)
    hint = None
    if t is int:
        hint = f"To repeat something {obj} times, use range({obj})."
    elif obj is None:
        hint = "This value is None. Did a function forget to return its result?"
    elif t is float:
        hint = "Use range(int(x)) to loop a whole number of times."
    raise UnStickRuntimeError("TypeError", f"A for loop can't go through {describe(obj)}.", "not_iterable", hint)


def _unary_error(sym: str, value) -> UnStickRuntimeError:
    hint = "Values from input() are text; convert them with int(...) first." if type(value) is str else None
    return UnStickRuntimeError("TypeError", f"Can't use '{sym}' on {describe(value)}.", "unsupported_operand", hint)


def _not_callable(value) -> UnStickRuntimeError:
    hint = None
    if type(value) in (int, float):
        hint = "Is a '*' missing? For example 2(x + 1) should be 2 * (x + 1)."
    elif value is None:
        hint = "This value is None, so it can't be called."
    elif type(value) is str:
        hint = "Is there a variable with the same name as a function? Rename one of them."
    elif type(value) is UList:
        hint = "Use square brackets to get an item: items[0], not items(0)."
    return UnStickRuntimeError("TypeError", f"{describe(value).capitalize()} can't be called like a function.",
                               "not_callable", hint)


def _call_arity_error(func: FunctionValue, given: int, has_kwargs: bool) -> UnStickRuntimeError:
    params = func.code.params
    if has_kwargs:
        return UnStickRuntimeError("TypeError", f"{func.name}() can't take named arguments in UnStick.", "arg_count",
                                   f"Call it with values in order: {func.name}({', '.join(params)}).")
    need = len(params)
    return UnStickRuntimeError(
        "TypeError",
        f"{func.name}() takes {need} argument{'s' if need != 1 else ''}"
        f"{' (' + ', '.join(params) + ')' if params else ''}, but {given} {'was' if given == 1 else 'were'} given.",
        "arg_count",
    )


def _args_text(code: CodeObject, values: list) -> str:
    parts = [f"{name}={short_repr(value, 24)}" for name, value in zip(code.params, values)]
    text = ", ".join(parts)
    return text if len(text) <= 80 else text[:79] + "…"


def _translate_python_error(exc: BaseException) -> tuple[str, str, str, str | None]:
    if isinstance(exc, ZeroDivisionError):
        return "ZeroDivisionError", "Division by zero is not possible.", "division_by_zero", None
    if isinstance(exc, OverflowError):
        return "MemoryLimitError", "A number became too large.", "too_large", None
    if isinstance(exc, MemoryError):
        return "MemoryLimitError", "The program used too much memory.", "too_large", None
    if isinstance(exc, RecursionError):
        return "MemoryLimitError", "A list is nested too deeply to work with.", "too_large", None
    if isinstance(exc, ValueError) and "digits" in str(exc):
        return "MemoryLimitError", "A number has too many digits to show.", "too_large", None
    return "InternalError", f"UnStick ran into an internal problem: {exc!r}", "internal", \
        "Please report this program to your teacher."
