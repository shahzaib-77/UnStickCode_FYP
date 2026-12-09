"""Interactive debugging: stepping, breakpoints, input and time travel.

:class:`DebugSession` wraps a :class:`~unstickcode.lang.vm.VM`. The UI picks a
command (``step_over()``, ``run()``, ...) and then calls :meth:`advance`
repeatedly (for example from a timer) until the status is no longer
``"running"``. Every pause produces an immutable :class:`Snapshot`.
"""

from __future__ import annotations

import time
from typing import Any, Iterable

from .compiler import CompileResult, compile_source
from .errors import RuntimeErrorInfo
from .limits import Limits
from .runner import RunResult, result_from_vm
from .snapshot import Access, FrameView, HeapObject, Snapshot, ValueView, VarView
from .values import (
    UNBOUND, BuiltinFunction, BuiltinType, FunctionValue, TypeValue, UList, short_repr, to_repr,
)
from .vm import ERROR, FINISHED, PAUSED, RUNNING, STOPPED, VM, WAITING_INPUT, Frame

_MAX_HEAP_OBJECTS = 300
_MAX_ITEMS = 2000
_MAX_TEXT = 240


def value_view(value: Any, refs: list | None = None) -> ValueView:
    t = type(value)
    if t is bool:
        return ValueView("bool", "True" if value else "False")
    if t is int:
        return ValueView("int", to_repr(value))
    if t is float:
        return ValueView("float", repr(value))
    if t is str:
        text = repr(value)
        if len(text) > _MAX_TEXT:
            text = text[: _MAX_TEXT - 2] + "…" + text[-1]
        return ValueView("str", text)
    if value is None:
        return ValueView("none", "None")
    if t is UList:
        if refs is not None:
            refs.append(value)
        return ValueView("list", short_repr(value, 80), value.oid)
    if t is FunctionValue:
        return ValueView("function", f"function {value.name}({', '.join(value.code.params)})")
    if t is range:
        return ValueView("range", repr(value))
    if t is BuiltinType or t is TypeValue:
        return ValueView("type", repr(value))
    if isinstance(value, BuiltinFunction):
        return ValueView("builtin", f"built-in {value.name}()")
    return ValueView("other", short_repr(value, 80))


def build_snapshot(vm: VM, *, index: int, event: str, line: int, prev_line: int | None,
                   previous: Snapshot | None = None, return_value: Any = None,
                   has_return: bool = False, error: RuntimeErrorInfo | None = None) -> Snapshot:
    refs: list[UList] = []
    prev_vars: dict[int, dict[str, ValueView]] = {}
    if previous is not None:
        for fv in previous.frames:
            prev_vars[fv.frame_id] = {v.name: v.value for v in fv.variables}
    frames: list[FrameView] = []
    count = len(vm.frames)
    for depth, frame in enumerate(vm.frames):
        variables = []
        old = prev_vars.get(frame.frame_id)
        for name, value in _frame_items(vm, frame):
            view = value_view(value, refs)
            changed = old is not None and (name not in old or old[name] != view)
            variables.append(VarView(name, view, changed))
        is_top = depth == count - 1
        ret = None
        if is_top and has_return:
            ret = value_view(return_value, refs)
        frames.append(FrameView(
            frame_id=frame.frame_id,
            name=frame.code.name,
            line=line if is_top else frame.cur_line,
            depth=depth,
            variables=tuple(variables),
            return_value=ret,
            args_text=frame.args_text,
        ))
    heap = _collect_heap(refs)
    accesses = tuple(a for a in vm.accesses if a.oid in heap) if vm.accesses else ()
    return Snapshot(
        index=index, step=vm.steps, event=event, line=line, prev_line=prev_line,
        frames=tuple(frames), heap=heap, stdout_len=vm.out_len, accesses=accesses, error=error,
    )


def _frame_items(vm: VM, frame: Frame):
    if frame.locals is None:
        if frame.code.is_module:
            return list(vm.globals.items())
        return []
    return [(name, value) for name, value in zip(frame.code.varnames, frame.locals) if value is not UNBOUND]


def _collect_heap(roots: list[UList]) -> dict[int, HeapObject]:
    heap: dict[int, HeapObject] = {}
    queue = list(roots)
    while queue and len(heap) < _MAX_HEAP_OBJECTS:
        lst = queue.pop(0)
        if lst.oid in heap:
            continue
        nested: list[UList] = []
        items = tuple(value_view(item, nested) for item in lst[:_MAX_ITEMS])
        heap[lst.oid] = HeapObject(lst.oid, "list", items)
        queue.extend(nested)
    return heap


class DebugSession:
    def __init__(self, source: str, *, inputs: Iterable[str] | None = None, limits: Limits | None = None,
                 breakpoints: Iterable[int] = (), record_history: bool = True, max_history: int = 5000):
        self.source = source
        self.limits = limits or Limits()
        self.compile_result: CompileResult = compile_source(source)
        self.breakpoints: set[int] = set(breakpoints)
        self.record_history = record_history
        self.max_history = max(1, max_history)
        self.history: list[Snapshot] = []
        self._view_index = -1
        self._current: Snapshot | None = None
        self._seq = 0
        self.mode: str | None = None
        self._target_depth = 0
        self._target_line: int | None = None
        self._pause_requested = False
        self._stop_at_breakpoints = True
        self._drained = 0
        self._started = time.perf_counter()
        self._final_result: RunResult | None = None
        self.vm: VM | None = None
        if not self.compile_result.ok:
            self._status = "compile_error"
            return
        self.vm = VM(self.compile_result.program, self.limits, inputs=list(inputs or []), interactive=True)
        self.vm.stmt_hook = self._on_statement
        self.vm.return_hook = self._on_return
        self.vm.start()
        self._status = "ready"

    # --------------------------------------------------------------- state
    @property
    def status(self) -> str:
        return self._status

    @property
    def current(self) -> Snapshot | None:
        return self._current

    @property
    def error(self) -> RuntimeErrorInfo | None:
        return self.vm.error if self.vm is not None else None

    @property
    def steps(self) -> int:
        return self.vm.steps if self.vm else 0

    @property
    def statements(self) -> int:
        return self.vm.statements if self.vm else 0

    @property
    def stdout(self) -> str:
        return self.vm.stdout if self.vm else ""

    @property
    def input_prompt(self) -> str | None:
        if self._status == "waiting_input" and self.vm is not None:
            return self.vm.waiting_prompt or ""
        return None

    def drain_output(self) -> str:
        if self.vm is None:
            return ""
        text = self.vm.stdout
        new = text[self._drained:]
        self._drained = len(text)
        return new

    def result(self) -> RunResult:
        if self.vm is None:
            return RunResult(status="compile_error", diagnostics=self.compile_result.diagnostics)
        result = result_from_vm(self.vm, self.compile_result.diagnostics, self._started)
        if self._status in ("ready", "paused", "running", "waiting_input"):
            result.status = "stopped"
        return result

    # ------------------------------------------------------------ commands
    def set_breakpoints(self, lines: Iterable[int]) -> None:
        self.breakpoints = set(lines)

    def run(self, stop_at_breakpoints: bool = True) -> None:
        if not self.is_live:
            self.go_live()
        self._resume("run", stop_at_breakpoints=stop_at_breakpoints)

    def continue_(self) -> None:
        self.run(stop_at_breakpoints=True)

    def step_into(self) -> None:
        if self._history_forward():
            return
        self._resume("step_into")

    def step_over(self) -> None:
        if self._history_forward():
            return
        self._resume("step_over")

    def step_out(self) -> None:
        if self._history_forward():
            return
        self._resume("step_out")

    def run_to_line(self, line: int) -> None:
        if not self.is_live:
            self.go_live()
        self._target_line = line
        self._resume("run_to_line")

    def pause(self) -> None:
        self._pause_requested = True
        if self.vm is not None:
            self.vm.check_statements = True
            self.vm.track_access = True

    def stop(self) -> None:
        if self.vm is None or self._status in ("finished", "error", "stopped", "compile_error"):
            return
        self.vm.stop()
        self._status = "stopped"
        self._record_terminal("exception")

    def provide_input(self, text: str) -> None:
        if self.vm is None or self._status != "waiting_input":
            return
        self.vm.provide_input(text)
        self._status = "running"

    def advance(self, budget: int = 20_000) -> str:
        if self._status != "running" or self.vm is None:
            return self._status
        outcome = self.vm.run(budget)
        if outcome == PAUSED:
            self._status = "paused"
            self._pause_requested = False
        elif outcome == WAITING_INPUT:
            self._status = "waiting_input"
        elif outcome == FINISHED:
            self._status = "finished"
            self._record_terminal("finished")
        elif outcome == ERROR:
            self._status = "error"
            self._record_terminal("exception")
        elif outcome == STOPPED:
            self._status = "stopped"
        return self._status

    def _resume(self, mode: str, stop_at_breakpoints: bool = True) -> None:
        vm = self.vm
        if vm is None or self._status in ("finished", "error", "stopped", "compile_error"):
            return
        self.mode = mode
        self._stop_at_breakpoints = stop_at_breakpoints
        self._target_depth = vm.depth
        fast = mode == "run" and not stop_at_breakpoints and not self._pause_requested
        vm.check_statements = not fast
        vm.check_returns = mode in ("step_into", "step_over", "step_out")
        vm.track_access = not fast
        if self._status == "waiting_input":
            return
        vm.skip_hooks_once = self._status == "paused"
        self._status = "running"

    # --------------------------------------------------------------- hooks
    def _on_statement(self, frame: Frame, line: int) -> bool:
        vm = self.vm
        assert vm is not None
        depth = vm.depth
        mode = self.mode
        pause = self._pause_requested
        if not pause:
            if mode == "step_into":
                pause = True
            elif mode == "step_over":
                pause = depth <= self._target_depth
            elif mode == "step_out":
                pause = depth < self._target_depth
            elif mode == "run_to_line":
                pause = line == self._target_line
        if not pause and self._stop_at_breakpoints and line in self.breakpoints:
            pause = True
        if pause:
            event = "call" if frame.fresh and depth > 0 else "line"
            self._record(event, line, vm.cur_line or None)
        return pause

    def _on_return(self, frame: Frame, value: Any) -> bool:
        vm = self.vm
        assert vm is not None
        if vm.depth == 0:
            return False
        mode = self.mode
        depth = vm.depth
        if mode == "step_into":
            pause = True
        elif mode == "step_over":
            pause = depth <= self._target_depth
        elif mode == "step_out":
            pause = depth == self._target_depth
        else:
            pause = False
        if pause:
            self._record("return", frame.cur_line, vm.cur_line or None, return_value=value, has_return=True)
        return pause

    # ------------------------------------------------------------ history
    def _record(self, event: str, line: int, prev_line: int | None, *, return_value: Any = None,
                has_return: bool = False, error: RuntimeErrorInfo | None = None) -> None:
        assert self.vm is not None
        snapshot = build_snapshot(
            self.vm, index=self._seq, event=event, line=line, prev_line=prev_line,
            previous=self._current, return_value=return_value, has_return=has_return, error=error,
        )
        self._seq += 1
        self._current = snapshot
        if self.record_history:
            self.history.append(snapshot)
            if len(self.history) > self.max_history:
                del self.history[0]
            self._view_index = len(self.history) - 1
        else:
            self.history = [snapshot]
            self._view_index = 0

    def _record_terminal(self, event: str) -> None:
        vm = self.vm
        assert vm is not None
        if event == "finished":
            line = vm.cur_line or (self._current.line if self._current else 1)
            self._record("finished", line, vm.cur_line or None)
        else:
            err = vm.error
            line = err.line if err is not None else vm.cur_line
            self._record("exception", line, vm.prev_line, error=err)

    @property
    def view(self) -> Snapshot | None:
        if not self.history:
            return self._current
        return self.history[self._view_index]

    @property
    def view_index(self) -> int:
        return self._view_index

    @property
    def is_live(self) -> bool:
        return not self.history or self._view_index >= len(self.history) - 1

    @property
    def can_step_back(self) -> bool:
        return self._view_index > 0

    def step_back(self) -> Snapshot | None:
        if self._view_index > 0:
            self._view_index -= 1
        return self.view

    def go_to(self, index: int) -> Snapshot | None:
        if self.history:
            self._view_index = max(0, min(len(self.history) - 1, index))
        return self.view

    def go_live(self) -> Snapshot | None:
        if self.history:
            self._view_index = len(self.history) - 1
        return self.view

    def _history_forward(self) -> bool:
        """When viewing the past, move forward through history instead of executing."""
        if self.is_live:
            return False
        self._view_index += 1
        return True


__all__ = ["DebugSession", "build_snapshot", "value_view", "Access", "RUNNING"]
