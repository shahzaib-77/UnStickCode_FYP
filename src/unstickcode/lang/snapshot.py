"""Read-only views of program state used by the debugger and visualizer.

A :class:`Snapshot` is captured by :class:`~unstickcode.lang.debugger.DebugSession`
whenever execution pauses (and, while recording, before every statement). It
contains only plain Python data, so UI code can keep old snapshots for
"step back" without touching the live virtual machine.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .errors import RuntimeErrorInfo


@dataclass(frozen=True)
class ValueView:
    """How one value is displayed.

    kind: "int" | "float" | "str" | "bool" | "none" | "list" | "function" |
          "builtin" | "range" | "type"
    text: display text using Python-style repr, e.g. ``5``, ``'hi'``, ``True``,
          ``[1, 2]``, ``range(0, 5)``, ``function add(a, b)``.
    ref:  heap object id when kind == "list" (key into :attr:`Snapshot.heap`).
    """

    kind: str
    text: str
    ref: int | None = None


@dataclass(frozen=True)
class VarView:
    name: str
    value: ValueView
    changed: bool = False  # value differs from the previous snapshot of the same frame


@dataclass(frozen=True)
class FrameView:
    frame_id: int            # unique per function call, stable while the call is alive
    name: str                # "<module>" for the global frame, otherwise the function name
    line: int                # line this frame is on (the call site for non-top frames)
    depth: int               # 0 for the global frame
    variables: tuple[VarView, ...]
    return_value: ValueView | None = None  # set on "return" events for the top frame
    args_text: str = ""      # e.g. "n=3" for a call to fact(3); empty for the global frame

    @property
    def display_name(self) -> str:
        return "Global frame" if self.name == "<module>" else self.name


@dataclass(frozen=True)
class HeapObject:
    oid: int
    kind: str                # "list"
    items: tuple[ValueView, ...]


@dataclass(frozen=True)
class Access:
    """A list element read or written by the most recent statement."""

    oid: int
    index: int
    mode: str                # "read" | "write" | "iter"
    label: str = ""          # source text of the index expression, e.g. "j+1", or loop variable


@dataclass(frozen=True)
class Snapshot:
    index: int               # position in the session history (0-based)
    step: int                # VM instructions executed so far
    event: str               # "start" | "line" | "call" | "return" | "exception" | "finished"
    line: int                # next line to run in the top frame (or the line of the error / return)
    prev_line: int | None    # line that ran just before this snapshot
    frames: tuple[FrameView, ...]  # bottom (global) to top (current)
    heap: dict[int, HeapObject] = field(default_factory=dict)
    stdout_len: int = 0      # len(session.stdout) when the snapshot was taken
    accesses: tuple[Access, ...] = ()
    error: RuntimeErrorInfo | None = None

    @property
    def top(self) -> FrameView | None:
        return self.frames[-1] if self.frames else None
