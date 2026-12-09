"""Error and diagnostic types produced by the UnStick compiler and virtual machine.

These are plain data classes so the IDE, grader and tutor can consume them
without depending on compiler internals.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Span:
    """A 1-based line / 0-based column range in the source file."""

    line: int
    col: int = 0
    end_line: int | None = None
    end_col: int | None = None

    def end(self) -> tuple[int, int]:
        return (self.end_line or self.line, self.end_col if self.end_col is not None else self.col + 1)


@dataclass
class Diagnostic:
    """A compile-time error, warning or note.

    ``code`` is a stable dotted identifier (for example ``syntax.missing_colon`` or
    ``warn.shadow_builtin``) that tools such as the tutor can rely on. ``message``
    is written for beginners; ``hint`` is an optional short suggestion.
    """

    severity: str  # "error" | "warning" | "info"
    code: str
    message: str
    line: int
    col: int = 0
    end_line: int | None = None
    end_col: int | None = None
    hint: str | None = None

    @property
    def is_error(self) -> bool:
        return self.severity == "error"

    @property
    def kind(self) -> str:
        """Python-style error name shown to students, e.g. ``SyntaxError``."""
        if self.code.startswith("indent."):
            return "IndentationError"
        if self.code.startswith("syntax."):
            return "SyntaxError"
        if self.code == "semantic.undefined_name":
            return "NameError"
        if self.code == "semantic.wrong_arg_count":
            return "TypeError"
        if self.severity == "warning":
            return "Warning"
        return "SyntaxError"

    def format(self) -> str:
        text = f"Line {self.line}: {self.kind}: {self.message}"
        if self.hint:
            text += f"\n  Hint: {self.hint}"
        return text


@dataclass(frozen=True)
class TraceEntry:
    function: str  # "<module>" for top-level code
    line: int


@dataclass
class RuntimeErrorInfo:
    """An error raised while the program was running.

    ``kind`` uses Python-like names (NameError, TypeError, IndexError,
    ZeroDivisionError, ValueError, RecursionError, AttributeError,
    UnboundLocalError) plus UnStick execution guards (StepLimitError,
    OutputLimitError, MemoryLimitError, InputError, StoppedError).
    ``detail`` is a stable machine tag describing the specific situation,
    e.g. ``concat_str_int`` or ``index_too_large``.
    """

    kind: str
    message: str
    line: int
    col: int = 0
    end_col: int | None = None
    detail: str = ""
    hint: str | None = None
    traceback: list[TraceEntry] = field(default_factory=list)

    @property
    def is_limit(self) -> bool:
        return self.kind in {"StepLimitError", "OutputLimitError", "MemoryLimitError"}

    def format(self) -> str:
        parts = []
        if len(self.traceback) > 1:
            parts.append("Traceback (most recent call last):")
            for entry in self.traceback:
                where = "top level" if entry.function == "<module>" else f"function {entry.function}()"
                parts.append(f"  line {entry.line}, in {where}")
        parts.append(f"Line {self.line}: {self.kind}: {self.message}")
        if self.hint:
            parts.append(f"  Hint: {self.hint}")
        return "\n".join(parts)


class CompileError(Exception):
    """Raised internally by the lexer/parser; converted to a Diagnostic."""

    def __init__(self, code: str, message: str, line: int, col: int = 0,
                 end_col: int | None = None, hint: str | None = None,
                 end_line: int | None = None):
        super().__init__(message)
        self.diagnostic = Diagnostic("error", code, message, line, col, end_line, end_col, hint)


class UnStickRuntimeError(Exception):
    """Raised inside the VM; carries a RuntimeErrorInfo once located."""

    def __init__(self, kind: str, message: str, detail: str = "", hint: str | None = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.detail = detail
        self.hint = hint
