"""The UnStick language: compiler, virtual machine and debugger.

Public names are loaded lazily so that light-weight users (for example the
editor's syntax highlighter) do not pay for importing the whole engine.
"""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, str] = {
    # errors / diagnostics
    "Diagnostic": ".errors",
    "RuntimeErrorInfo": ".errors",
    "TraceEntry": ".errors",
    "Span": ".errors",
    # snapshots
    "Snapshot": ".snapshot",
    "FrameView": ".snapshot",
    "VarView": ".snapshot",
    "ValueView": ".snapshot",
    "HeapObject": ".snapshot",
    "Access": ".snapshot",
    # editor helpers
    "highlight_line": ".highlight",
    "HighlightToken": ".highlight",
    "KEYWORDS": ".constants",
    "BUILTIN_FUNCTIONS": ".constants",
    "LIST_METHODS": ".constants",
    "STRING_METHODS": ".constants",
    # compiler
    "compile_source": ".compiler",
    "CompileResult": ".compiler",
    "Program": ".bytecode",
    # execution
    "Limits": ".limits",
    "run_source": ".runner",
    "RunResult": ".runner",
    "Interpreter": ".runner",
    "CallResult": ".runner",
    "DebugSession": ".debugger",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module 'unstickcode.lang' has no attribute {name!r}")
    module = importlib.import_module(module_name, __name__)
    value = getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(list(globals()) + __all__)
