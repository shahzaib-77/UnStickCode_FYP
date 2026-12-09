"""Command-line access to the UnStick compiler and VM.

    usc run program.usc [--input LINE ...]
    usc check program.usc
    usc dis program.usc
    usc trace program.usc [--input LINE ...]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .compiler import compile_source
from .debugger import DebugSession
from .runner import run_source


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="usc", description="UnStick language tools")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "check", "dis", "trace"):
        p = sub.add_parser(name)
        p.add_argument("file", type=Path)
        if name in ("run", "trace"):
            p.add_argument("--input", action="append", default=[], help="one line of input (repeatable)")
    args = parser.parse_args(argv)
    source = args.file.read_text(encoding="utf-8")

    if args.command == "check":
        result = compile_source(source)
        for diag in result.diagnostics:
            print(diag.format())
        print("OK" if result.ok else "Compilation failed")
        return 0 if result.ok else 1

    if args.command == "dis":
        result = compile_source(source)
        if not result.ok:
            for diag in result.diagnostics:
                print(diag.format())
            return 1
        print(result.program.disassemble())
        return 0

    if args.command == "trace":
        session = DebugSession(source, inputs=args.input)
        if not session.compile_result.ok:
            for diag in session.compile_result.diagnostics:
                print(diag.format())
            return 1
        while session.status not in ("finished", "error", "stopped"):
            session.step_into()
            while session.advance() == "running":
                pass
            if session.status == "waiting_input":
                print("program is waiting for input; pass --input")
                return 1
            snap = session.current
            if snap is None:
                break
            top = snap.top
            shown = ", ".join(f"{v.name}={v.value.text}" for v in top.variables) if top else ""
            print(f"[{snap.index:>4}] {snap.event:<9} line {snap.line:>3}  {top.display_name if top else ''}  {shown}")
        out = session.stdout
        if out:
            print("--- output ---")
            print(out, end="" if out.endswith("\n") else "\n")
        if session.error:
            print(session.error.format())
        return 0 if session.status == "finished" else 1

    result = run_source(source, inputs=args.input)
    for diag in result.diagnostics:
        print(diag.format(), file=sys.stderr)
    sys.stdout.write(result.stdout)
    if result.error is not None:
        print(result.error.format(), file=sys.stderr)
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
