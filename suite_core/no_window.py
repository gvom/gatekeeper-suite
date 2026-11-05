"""Processos filhos sem janela no Windows.

**Por que existe (dono, 2026-11-04).** Terminais piscavam por instantes, alguns de `claude.exe`.
Os serviços de fundo (API da Mini App, broker, túnel, monitor do governor) subiam com
`DETACHED_PROCESS`: processo **sem console**. Todo filho de console que eles rodam
(`claude agents --json` a cada poll da home, `claude update`, `claude -p`, `taskkill`, `git`)
então ganha um console novo, e visível. `DETACHED_PROCESS` também anula `CREATE_NO_WINDOW`
quando os dois vão juntos.

A regra: serviço de fundo sobe com console **oculto** (`service_kwargs`), e chamada curta a
programa de console leva `CREATE_NO_WINDOW` (`run_kwargs`). Fora do Windows, ambos são no-op
(o serviço ganha `start_new_session`).
"""
from __future__ import annotations

import os
import subprocess

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200


def _hidden_startupinfo():
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 0  # SW_HIDE
    return info


def run_kwargs() -> dict:
    """Para `subprocess.run`/`Popen` de chamada curta: sem janela no Windows."""
    if os.name != "nt":
        return {}
    return {"creationflags": CREATE_NO_WINDOW, "startupinfo": _hidden_startupinfo()}


def service_kwargs() -> dict:
    """Para subir serviço de fundo: console oculto herdável e grupo próprio (sem o Ctrl+C do pai).

    Sem `DETACHED_PROCESS`: com ele o serviço fica sem console e cada filho abre um visível.
    O console oculto é novo, não o do pai, então fechar o terminal não derruba o serviço.
    """
    if os.name != "nt":
        return {"start_new_session": True}
    return {"creationflags": CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
            "startupinfo": _hidden_startupinfo()}
