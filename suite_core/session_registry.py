"""Sessões do Claude Code abertas agora nesta máquina (Rodada 10, Fase 3).

A home da Mini App listava manifestos com fase aberta, não sessões abertas. Um manifesto
sobrevive ao terminal fechado, e o daemon regravava o `updated_at` dele de hora em hora, então
uma sessão morta havia dias continuava na tela.

A fonte agora é o registro que o próprio Claude Code mantém em `<config>/sessions/<pid>.json`:
um arquivo por processo interativo, com `sessionId`, `cwd`, `name`, `status` (`busy`/`idle`) e
`procStart` (instante de criação do processo). Medido no 2.1.296 (GATE-20261010-03). O formato
não é documentado. Por isso:

* um registro só conta como aberto se o PID estiver vivo **e** o processo com esse PID tiver
  nascido no `procStart` gravado; PID reutilizado por outro programa não ressuscita a sessão;
* se o diretório não existir ou nenhum arquivo for legível, cai para `claude agents --json`,
  que é a interface documentada (2–3 s por chamada, por isso só no fallback).

Sessões de SDK (`entrypoint` `sdk-*`, como os observadores do claude-mem) e as de `claude -p`
não são sessões que o dono abriu num terminal, e ficam de fora.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import List, Optional

from .paths import config_base_dir

SESSIONS_DIRNAME = "sessions"
_AGENTS_TIMEOUT_S = 10.0
_AGENTS_CACHE_S = 4.0
_agents_cache: dict = {"at": 0.0, "items": None}
# Sessão mandada para segundo plano (`bg` no registro, `background` na CLI) continua sendo do dono.
_KINDS = ("interactive", "bg", "background")


@dataclass(frozen=True)
class LiveSession:
    session_id: str
    pid: int
    cwd: str
    name: str
    status: str          # "busy" | "idle" | "waiting" | "" (desconhecido)
    started_at_ms: int
    entrypoint: str
    job_id: str = ""     # só em segundo plano: o id que `claude stop` recebe
    proc_start: str = ""  # vazio quando a fonte não informa

    def to_dict(self) -> dict:
        return {
            "sessionId": self.session_id, "pid": self.pid, "cwd": self.cwd, "name": self.name,
            "status": self.status, "startedAtMs": self.started_at_ms,
            "entrypoint": self.entrypoint,
        }


def sessions_dir() -> str:
    return os.path.join(str(config_base_dir()), SESSIONS_DIRNAME)


def _windows_creation_filetime(pid: int) -> Optional[int]:
    """Instante de criação do processo em FILETIME, ou None se o processo não existe."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    handle = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        criacao, saida, kernel, usuario = (wintypes.FILETIME() for _ in range(4))
        ok = kernel32.GetProcessTimes(handle, ctypes.byref(criacao), ctypes.byref(saida),
                                      ctypes.byref(kernel), ctypes.byref(usuario))
        if not ok:
            return None
        codigo = wintypes.DWORD()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(codigo)) and codigo.value != 259:
            return None  # STILL_ACTIVE = 259; qualquer outro código é processo encerrado
        return (criacao.dwHighDateTime << 32) | criacao.dwLowDateTime
    finally:
        kernel32.CloseHandle(handle)


def pid_alive(pid: int, proc_start: object = None) -> bool:
    """Processo vivo e, quando `proc_start` vem, nascido nesse instante (tolerância de 1 s)."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            criado = _windows_creation_filetime(pid)
        except Exception:
            return False
        if criado is None:
            return False
        try:
            esperado = int(str(proc_start)) if proc_start not in (None, "") else None
        except ValueError:
            esperado = None
        return esperado is None or abs(criado - esperado) <= 10_000_000
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _is_terminal_session(data: dict) -> bool:
    entrada = str(data.get("entrypoint") or "")
    if entrada.startswith("sdk"):
        return False
    return str(data.get("kind") or "interactive") in _KINDS


def _from_registry_dir(diretorio: str, alive=pid_alive) -> Optional[List[LiveSession]]:
    """Sessões do diretório de registro. None quando o diretório não serve como fonte."""
    try:
        nomes = [n for n in os.listdir(diretorio) if n.endswith(".json")]
    except OSError:
        return None
    vistos = 0
    sessoes: List[LiveSession] = []
    trabalhos, estacionadas, sem_uso = set(), {}, set()
    for nome in nomes:
        try:
            with open(os.path.join(diretorio, nome), encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue  # escrita em andamento: o próximo poll lê
        if not isinstance(data, dict) or not data.get("sessionId"):
            continue
        vistos += 1
        if not _is_terminal_session(data):
            continue
        try:
            pid = int(data.get("pid"))
        except (TypeError, ValueError):
            continue
        if not alive(pid, data.get("procStart")):
            continue
        if data.get("jobId"):
            trabalhos.add(str(data["jobId"]))
        if data.get("parkedJobId"):
            estacionadas[str(data["sessionId"])] = str(data["parkedJobId"])
            if data.get("status") == "idle" and not data.get("promptedAt"):
                sem_uso.add(str(data["sessionId"]))
        sessoes.append(LiveSession(
            session_id=str(data["sessionId"]), pid=pid, cwd=str(data.get("cwd") or ""),
            name=str(data.get("name") or ""), status=str(data.get("status") or ""),
            started_at_ms=int(data.get("startedAt") or 0),
            entrypoint=str(data.get("entrypoint") or ""), job_id=str(data.get("jobId") or ""),
            proc_start=str(data.get("procStart") or "")))
    if not nomes:
        return []
    # O terminal que mandou a conversa para segundo plano só a exibe: mostrar os dois duplicava a
    # sessão, e o terminal aparecia como parado enquanto o trabalho seguia. Encerrado o trabalho, ele
    # só volta à lista quando alguém o usa de novo.
    sessoes = [s for s in sessoes if s.session_id not in sem_uso
               and estacionadas.get(s.session_id) not in trabalhos]
    return sessoes if vistos else None


def _claude_binary() -> Optional[str]:
    import shutil
    return shutil.which("claude")


def _from_agents_cli(run=subprocess.run) -> List[LiveSession]:
    agora = time.monotonic()
    if _agents_cache["items"] is not None and agora - _agents_cache["at"] < _AGENTS_CACHE_S:
        return list(_agents_cache["items"])
    binario = _claude_binary()
    if not binario:
        return []
    try:
        from suite_core.no_window import run_kwargs
        saida = run([binario, "agents", "--json"], capture_output=True, text=True,
                    timeout=_AGENTS_TIMEOUT_S, encoding="utf-8", errors="replace",
                    **run_kwargs())
        itens = json.loads(saida.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    sessoes = []
    for data in itens if isinstance(itens, list) else []:
        if not isinstance(data, dict) or not data.get("sessionId") or not data.get("pid"):
            continue
        if str(data.get("kind") or "") not in _KINDS:
            continue
        sessoes.append(LiveSession(
            session_id=str(data["sessionId"]), pid=int(data["pid"]),
            cwd=str(data.get("cwd") or ""), name=str(data.get("name") or ""),
            status=str(data.get("status") or ""),
            started_at_ms=int(data.get("startedAt") or 0), entrypoint="cli",
            job_id=str(data.get("id") or "")))
    _agents_cache.update(at=agora, items=list(sessoes))
    return sessoes


def _hidden(cwd: str) -> bool:
    """Pastas ocultas por config (`GATEKEEPER_MINIAPP_HIDE_CWD`, separadas por `;`)."""
    padroes = [p.strip().lower() for p in
               os.getenv("GATEKEEPER_MINIAPP_HIDE_CWD", ".claude-mem").split(";") if p.strip()]
    alvo = cwd.replace("/", "\\").lower()
    return any(p.replace("/", "\\") in alvo for p in padroes)


def live_sessions(diretorio: Optional[str] = None, *, alive=pid_alive,
                  run=subprocess.run) -> List[LiveSession]:
    """Sessões abertas agora, mais recentes primeiro. Uma por `sessionId`."""
    sessoes = _from_registry_dir(diretorio or sessions_dir(), alive=alive)
    if sessoes is None:
        sessoes = _from_agents_cli(run=run)
    unicas = {}
    for sessao in sorted(sessoes, key=lambda s: s.started_at_ms, reverse=True):
        if _hidden(sessao.cwd):
            continue
        unicas.setdefault(sessao.session_id, sessao)
    return list(unicas.values())


def find(session_id: str, **kw) -> Optional[LiveSession]:
    sid = str(session_id or "")
    if not sid or sid in (".", "..") or "/" in sid or "\\" in sid:
        return None
    return next((s for s in live_sessions(**kw) if s.session_id == sid), None)
