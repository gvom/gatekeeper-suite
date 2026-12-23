"""Ciclo de vida do processo da API da Mini App: `ensure/start/stop/status`.

Espelho deliberado de `suite_core.remote.broker_process`, com nomes proprios de lease e arquivo
para nao encostar nos do broker: a Mini App existe nos DOIS modos (legacy/hybrid) e nao pode
depender do broker nem do lease `telegram-poll` — ela nunca pesca o Telegram.

- `FileLease("miniapp-api-start")` serializa so a partida; double-check de health dentro dele;
- orfao que responde health e ADOTADO; anunciado vivo sem health espera o orcamento;
- anunciado MORTO e residuo: limpa e sobe;
- `GATEKEEPER_MINIAPP_ENABLED=false` -> `disabled`, sem tocar em nada.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from typing import Callable, Optional

from ..i18n import tr
from ..locks import FileLease, pid_alive, pid_reused
from ..no_window import run_kwargs
from ..paths import load_json, suite_dir
from . import flags
from .api_server import PORT_FILE, ROUTE_HEALTH

START_LEASE = "miniapp-api-start"
START_TIMEOUT_S = 5.0
_HEALTH_STEP_S = 0.2


def announced(base_dir=None) -> Optional[dict]:
    dados = load_json((base_dir or suite_dir()) / PORT_FILE, None)
    return dados if isinstance(dados, dict) else None


def health(base_dir=None, *, timeout: float = 1.0) -> bool:
    anuncio = announced(base_dir)
    if not anuncio:
        return False
    try:
        porta = int(anuncio.get("port") or 0)
    except (TypeError, ValueError):
        return False
    if porta <= 0:
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}{ROUTE_HEALTH}", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_miniapp(base_dir=None) -> Optional[int]:
    """Processo destacado nos dois SOs; stdout/stderr no miniapp.log. Nao espera health."""
    base = base_dir or suite_dir()
    comando = [sys.executable, "-m", "suite_core.miniapp.api_server"]
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    kwargs: dict = {"cwd": raiz, "stdin": subprocess.DEVNULL}
    try:
        saida = open(base / "miniapp.log", "a", encoding="utf-8")
        kwargs["stdout"] = saida
        kwargs["stderr"] = subprocess.STDOUT
    except OSError:
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
    # Console oculto, nao DETACHED_PROCESS: sem console, cada filho (claude, taskkill) abria janela.
    from suite_core.no_window import service_kwargs
    kwargs.update(service_kwargs())
    try:
        return subprocess.Popen(comando, **kwargs).pid
    except OSError:
        return None


def ensure_miniapp(base_dir=None, *, starter: Callable[[], Optional[int]] = None,
                   clock: Callable[[], float] = time.time,
                   sleep: Callable[[float], None] = time.sleep,
                   prober: Callable[[], bool] = None) -> dict:
    """Garante a API viva quando habilitada. Devolve `{ok, code, reason}`."""
    base = base_dir or suite_dir()
    sonda = prober or (lambda: health(base))
    if not flags.miniapp_enabled():
        return {"ok": False, "code": "disabled", "reason": "GATEKEEPER_MINIAPP_ENABLED=false"}
    if sonda():
        return {"ok": True, "code": "adopted", "reason": tr("api da Mini App saudável adotada",
                                                            "healthy Mini App api adopted")}
    partida = FileLease(START_LEASE, directory=base, clock=clock, sleep=sleep)
    if not partida.acquire(timeout=START_TIMEOUT_S):
        if sonda():
            return {"ok": True, "code": "adopted", "reason": tr("api subiu pelo concorrente",
                                                                "api was started by the concurrent process")}
        return {"ok": False, "code": "start_lease_busy", "reason": tr("lease de partida ocupado e sem health",
                             "start lease is taken and there is no health answer")}
    try:
        if sonda():
            return {"ok": True, "code": "adopted", "reason": tr("api saudável adotada (double-check)",
                                                                "healthy api adopted (double-check)")}
        anuncio = announced(base)
        if anuncio is not None:
            try:
                pid = int(anuncio.get("pid") or 0)
            except (TypeError, ValueError):
                pid = 0
            if pid and pid_alive(pid) and not pid_reused(pid, base / PORT_FILE):
                prazo = clock() + START_TIMEOUT_S
                while clock() < prazo:
                    if sonda():
                        return {"ok": True, "code": "adopted", "reason": tr("api respondeu dentro do prazo",
                                             "api answered in time")}
                    sleep(_HEALTH_STEP_S)
                return {"ok": False, "code": "announced_unhealthy",
                        "reason": tr("api anunciada (pid {pid}) viva mas sem health OK",
                                     "announced api (pid {pid}) alive but without health OK", pid=pid)}
            try:
                (base / PORT_FILE).unlink(missing_ok=True)
            except OSError:
                pass
        pid_novo = (starter or (lambda: start_miniapp(base)))()
        if pid_novo is None:
            return {"ok": False, "code": "spawn_failed", "reason": tr("start do processo falhou", "process start failed")}
        prazo = clock() + START_TIMEOUT_S
        while clock() < prazo:
            if sonda():
                return {"ok": True, "code": "spawned", "reason": tr("api iniciada (pid {pid})", "api started (pid {pid})",
                                     pid=pid_novo)}
            sleep(_HEALTH_STEP_S)
        return {"ok": False, "code": "spawn_unhealthy",
                "reason": tr("api iniciada (pid {pid}) não ficou saudável no prazo",
                             "api started (pid {pid}) did not become healthy in time", pid=pid_novo)}
    finally:
        partida.release()


def stop_miniapp(base_dir=None) -> bool:
    """Encerra o processo anunciado (nao ha dreno: a API nao segura decisao nenhuma — o hook
    e quem espera, e ele continua esperando pelo chat)."""
    base = base_dir or suite_dir()
    anuncio = announced(base)
    pid = 0
    if anuncio:
        try:
            pid = int(anuncio.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
    ok = True
    if pid and pid_alive(pid) and not pid_reused(pid, base / PORT_FILE):
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
                           **run_kwargs())
            else:
                os.kill(pid, signal.SIGTERM)
        except OSError:
            ok = False
    try:
        (base / PORT_FILE).unlink(missing_ok=True)
    except OSError:
        pass
    return ok


def miniapp_status(base_dir=None, *, prober: Callable[[], bool] = None) -> dict:
    base = base_dir or suite_dir()
    anuncio = announced(base)
    pid = 0
    porta = None
    if anuncio:
        try:
            pid = int(anuncio.get("pid") or 0)
            porta = int(anuncio.get("port") or 0) or None
        except (TypeError, ValueError):
            pid, porta = 0, None
    sonda = prober or (lambda: health(base))
    return {"announced": anuncio is not None, "pid": pid or None,
            "pid_alive": bool(pid and pid_alive(pid) and not pid_reused(pid, base / PORT_FILE)), "healthy": bool(sonda()), "port": porta}
