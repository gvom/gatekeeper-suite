"""Entrada dos hooks. O Claude Code manda JSON em UTF-8; no Windows, `sys.stdin.read()` usaria cp1252."""
from __future__ import annotations

import os
import sys


def unattended() -> bool:
    """`claude -p` ou a análise do próprio guardião: não é sessão do dono, não há o que cobrar nem perguntar.

    A política gerenciada carrega os ganchos também nesses processos, e o texto deles estragava a resposta.
    Só os registradores perguntam isto: as travas de comando e de arquivo valem em qualquer processo."""
    if "1" in (os.environ.get("GATEKEEPER_INSIDE"), os.environ.get("GATEKEEPER_REVIEW_CHILD")):
        return True
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


def read_stdin() -> str:
    bruto = getattr(sys.stdin, "buffer", None)
    return sys.stdin.read() if bruto is None else bruto.read().decode("utf-8", "replace")
