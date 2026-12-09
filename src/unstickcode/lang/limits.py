"""Execution guards for the UnStick virtual machine."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Limits:
    max_steps: int = 10_000_000       # VM instructions per run (about 2 s)
    max_depth: int = 1000             # nested function calls
    max_output_chars: int = 200_000
    max_collection_len: int = 1_000_000
    max_int_digits: int = 4000

    @property
    def max_int(self) -> int:
        return 10 ** self.max_int_digits
