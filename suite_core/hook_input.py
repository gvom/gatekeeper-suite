"""Entrada dos hooks. O Claude Code manda JSON em UTF-8; no Windows, `sys.stdin.read()` usaria cp1252."""
from __future__ import annotations

import sys


def read_stdin() -> str:
    bruto = getattr(sys.stdin, "buffer", None)
    return sys.stdin.read() if bruto is None else bruto.read().decode("utf-8", "replace")
