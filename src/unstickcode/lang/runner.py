"""High-level helpers to run UnStick programs without a debugger."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from .compiler import compile_expression, compile_source
from .errors import Diagnostic, RuntimeErrorInfo
from .limits import Limits
from .values import FunctionValue, from_python, to_python, to_repr
from .vm import ERROR, FINISHED, STOPPED, VM

_LIMIT_KINDS = frozenset({"StepLimitError", "OutputLimitError", "MemoryLimitError"})


@dataclass
class RunResult:
    status: str
    stdout: str = ""
    printed: str = ""
    diagnostics: list[Diagnostic] = field(default_factory=list)
    error: RuntimeErrorInfo | None = None
    steps: int = 0
    statements: int = 0
    max_depth: int = 0
    line_counts: dict[int, int] = field(default_factory=dict)
    inputs_consumed: int = 0
    elapsed_ms: float = 0.0
    globals: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == "ok"


@dataclass
class CallResult:
    status: str
    value: Any = None
    value_repr: str = ""
    stdout: str = ""
    printed: str = ""
    error: RuntimeErrorInfo | None = None
    diagnostics: list[Diagnostic] = field(default_factory=list)
    steps: int = 0

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def status_for(vm: VM) -> str:
    if vm.state == FINISHED:
        return "ok"
    if vm.state == STOPPED:
        return "stopped"
    if vm.state == ERROR and vm.error is not None:
        if vm.error.kind in _LIMIT_KINDS:
            return "limit_exceeded"
        if vm.error.kind == "InputError":
            return "input_exhausted"
        return "runtime_error"
    return "stopped"


def result_from_vm(vm: VM, diagnostics: list[Diagnostic], started: float) -> RunResult:
    return RunResult(
        status=status_for(vm),
        stdout=vm.stdout,
        printed=vm.printed,
        diagnostics=list(diagnostics),
        error=vm.error,
        steps=vm.steps,
        statements=vm.statements,
        max_depth=vm.max_depth_seen,
        line_counts=dict(vm.line_counts),
        inputs_consumed=vm.inputs_consumed,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
        globals={k: to_python(v) for k, v in vm.globals.items()},
    )


def run_source(source: str, inputs: list[str] | None = None, limits: Limits | None = None) -> RunResult:
    """Compile and run a whole program; never raises for bad student code."""
    started = time.perf_counter()
    compiled = compile_source(source)
    if not compiled.ok:
        return RunResult(status="compile_error", diagnostics=compiled.diagnostics,
                         elapsed_ms=(time.perf_counter() - started) * 1000.0)
    vm = VM(compiled.program, limits or Limits(), inputs=inputs, interactive=False)
    vm.start()
    vm.run()
    return result_from_vm(vm, compiled.diagnostics, started)


class Interpreter:
    """Runs a program and then lets callers evaluate expressions in its globals."""

    def __init__(self, limits: Limits | None = None):
        self.limits = limits or Limits()
        self.globals: dict[str, Any] = {}
        self.program = None
        self.last_result: RunResult | None = None

    def run(self, source: str, inputs: list[str] | None = None) -> RunResult:
        started = time.perf_counter()
        compiled = compile_source(source)
        if not compiled.ok:
            self.last_result = RunResult(status="compile_error", diagnostics=compiled.diagnostics)
            return self.last_result
        self.program = compiled.program
        self.globals = {}
        vm = VM(compiled.program, self.limits, inputs=inputs, interactive=False, globals_dict=self.globals)
        vm.start()
        vm.run()
        self.last_result = result_from_vm(vm, compiled.diagnostics, started)
        return self.last_result

    def adopt_globals(self, globals_dict: dict[str, Any], program=None) -> None:
        """Continue from a finished debugger session (used by the console REPL)."""
        self.globals = globals_dict
        self.program = program

    def evaluate(self, expression: str, inputs: list[str] | None = None) -> CallResult:
        code, diagnostics = compile_expression(expression, set(self.globals))
        if code is None:
            return CallResult(status="compile_error", diagnostics=diagnostics)
        vm = VM(self.program, self.limits, inputs=inputs, interactive=False, globals_dict=self.globals)
        vm.start_code(code)
        vm.run()
        return self._call_result(vm, diagnostics)

    def call(self, function_name: str, args: list, inputs: list[str] | None = None) -> CallResult:
        func = self.globals.get(function_name)
        if not isinstance(func, FunctionValue):
            info = RuntimeErrorInfo("NameError", f"There is no function called '{function_name}'.", 0,
                                    detail="undefined_name",
                                    hint=f"Define it with  def {function_name}(...):")
            return CallResult(status="runtime_error", error=info)
        converted = [from_python(a) for a in args]
        if len(converted) != len(func.code.params):
            info = RuntimeErrorInfo("TypeError",
                                    f"{function_name}() takes {len(func.code.params)} arguments, "
                                    f"but {len(converted)} were given.", func.code.first_line, detail="arg_count")
            return CallResult(status="runtime_error", error=info)
        vm = VM(self.program, self.limits, inputs=inputs, interactive=False, globals_dict=self.globals)
        vm.start_call(func, converted)
        vm.run()
        return self._call_result(vm, [])

    @staticmethod
    def _call_result(vm: VM, diagnostics: list[Diagnostic]) -> CallResult:
        status = status_for(vm)
        value = vm.result_value if status == "ok" else None
        return CallResult(
            status=status,
            value=to_python(value),
            value_repr=to_repr(value) if status == "ok" else "",
            stdout=vm.stdout,
            printed=vm.printed,
            error=vm.error,
            diagnostics=list(diagnostics),
            steps=vm.steps,
        )
