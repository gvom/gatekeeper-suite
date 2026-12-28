"""Encerrar uma sessão aberta do Claude Code a pedido do dono (GATE-20261228-01).

Sessão em segundo plano sai por `claude stop`. A de terminal não tem comando equivalente, então o
processo dela é encerrado, e só ele: a API da Mini App e o daemon do Claude Code podem ter nascido
dessa sessão, e derrubar a árvore os levaria junto. A conversa fica gravada e pode ser reaberta.

Antes do sinal, o processo precisa provar que é o da sessão registrada:

* o programa é o Claude Code;
* Windows: o PID nasceu no `procStart` gravado (1 s de tolerância). PID e instante de criação juntos
  identificam um único processo;
* Linux e macOS: nasceu a no máximo 60 s do `startedAt` gravado, para antes ou para depois.

Dado que falta ou não bate: nada é encerrado, e a tela diz para fechar no computador.
"""
from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from typing import Tuple

from .no_window import run_kwargs
from .session_registry import LiveSession, _claude_binary, pid_alive

# A Mini App desiste do envio em 20 s: comando e espera cabem nisso.
_STOP_TIMEOUT_S = 10.0
_WAIT_S = 5.0
_BIRTH_WINDOW_S = 60.0
_JOB_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,63}")


class CloseError(Exception):
    pass


def _stop_job(job_id: str) -> None:
    binario = _claude_binary()
    if not binario or not _JOB_ID_RE.fullmatch(job_id):
        raise CloseError("job")
    saida = subprocess.run([binario, "stop", job_id], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=_STOP_TIMEOUT_S, **run_kwargs())
    if saida.returncode != 0:
        raise CloseError("stop")


def _windows_image(pid: int) -> str:
    """Caminho do executável do processo, ou vazio."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD))
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        nome = ctypes.create_unicode_buffer(32768)
        tamanho = wintypes.DWORD(len(nome))
        return nome.value if kernel32.QueryFullProcessImageNameW(handle, 0, nome, ctypes.byref(tamanho)) else ""
    finally:
        kernel32.CloseHandle(handle)


def _age_seconds(etime: str) -> int:
    """`[[dd-]hh:]mm:ss` do `ps`."""
    if not re.fullmatch(r"(?:(?:\d+-)?\d+:)?\d+:\d+", etime):
        raise CloseError("ps")
    dias, _, relogio = etime.rpartition("-")
    total = 0
    for parte in relogio.split(":"):
        total = total * 60 + int(parte)
    return total + int(dias or 0) * 86400


def _posix_process(pid: int) -> Tuple[float, str]:
    """Idade em segundos e linha de comando."""
    saida = subprocess.run(["ps", "-p", str(pid), "-o", "etime=", "-o", "args="], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, universal_newlines=True, timeout=5).stdout
    idade, _, linha = saida.strip().partition(" ")
    return _age_seconds(idade), linha.strip()


def _is_claude(programa: str, argumentos: str) -> bool:
    nome = re.split(r"[\\/]", programa)[-1].lower()
    # Instalação antiga pelo npm: o programa é o Node, e o Claude Code vem no argumento.
    return nome in ("claude", "claude.exe") or (nome == "node" and "claude-code" in argumentos)


def _is_the_session(sessao: LiveSession) -> bool:
    if sys.platform == "win32":
        return (sessao.proc_start.isdigit() and pid_alive(sessao.pid, sessao.proc_start)
                and _is_claude(_windows_image(sessao.pid), ""))
    idade, linha = _posix_process(sessao.pid)
    programa, _, argumentos = linha.partition(" ")
    distancia = abs(time.time() - idade - sessao.started_at_ms / 1000)
    return _is_claude(programa, argumentos) and distancia <= _BIRTH_WINDOW_S


def _signal(pid: int) -> None:
    os.kill(pid, signal.SIGTERM)


def _close_terminal(sessao: LiveSession) -> None:
    try:
        if not _is_the_session(sessao):
            raise CloseError("identity")
        _signal(sessao.pid)
    except (OSError, CloseError):
        if pid_alive(sessao.pid):
            raise
        # Saiu sozinha entre a consulta e o sinal.


def close(sessao: LiveSession) -> None:
    """Encerra e confere que o processo saiu."""
    try:
        if sessao.job_id:
            _stop_job(sessao.job_id)
        else:
            _close_terminal(sessao)
    except (OSError, subprocess.SubprocessError) as erro:
        raise CloseError(type(erro).__name__) from erro
    limite = time.monotonic() + _WAIT_S
    while pid_alive(sessao.pid):
        if time.monotonic() >= limite:
            raise CloseError("alive")
        time.sleep(0.1)
