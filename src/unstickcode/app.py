"""Application entry point for ``python -m unstickcode`` and the packaged EXE."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if "--selftest" in args:
        from unstickcode.selftest import run_selftest

        return run_selftest(args)
    from unstickcode.ui.app import run_app

    return run_app(args)
