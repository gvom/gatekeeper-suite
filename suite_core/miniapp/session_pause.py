"""Trava de pausa por sessão (Rodada 5, Fase 1) — aditiva à pausa global do Governor.

Um arquivo JSON por sessão em `suite_dir()/miniapp/session_pause/<id>.json`, mesmo desenho de
`decision_inbox.py` (um arquivo por entidade, `atomic_write_json`, `0o600`, `FileLease` na
escrita). A pausa GLOBAL de cota (`governor/state_store.py::GlobalPauseStateStore`) não muda
nada aqui e continua sendo o primeiro check em `governor_barrier.py` — esta trava é um bloqueio
ADICIONAL, checado só para a sessão marcada, nunca substituindo a global.

`is_paused()` é leitura pura, sem lease — o pior caso de uma corrida com uma escrita concorrente
é ler o estado de um instante atrás, o mesmo risco que qualquer leitura de config já aceita.
`pause()`/`resume()` usam o lease porque são a fonte de verdade que o barrier consulta a cada
chamada de ferramenta: uma escrita corrompida travaria (ou destravaria) a sessão errada.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Callable, Optional

from ..locks import FileLease
from ..paths import atomic_write_json, load_json, suite_dir

LEASE = "miniapp-session-pause"
# Sem minimo de tamanho (diferente de decision_inbox.py, cujo id sempre nasce de
# secrets.token_urlsafe(16)) -- session_id vem do Claude Code (UUID de 36 chars) OU de fixture de
# teste ("s1"), nunca escolhido por quem ataca; so bloqueia caractere fora de alnum/dash/underscore
# (path traversal via "/", "..", etc.).
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _dir(base_dir=None) -> Path:
    return (base_dir or suite_dir()) / "miniapp" / "session_pause"


def _caminho(session_id: str, base_dir) -> Optional[Path]:
    if not isinstance(session_id, str) or not _ID_RE.match(session_id):
        return None
    return _dir(base_dir) / f"{session_id}.json"


def is_paused(session_id: Optional[str], *, base_dir=None) -> bool:
    """Leitura pura -- é isto que `governor_barrier.py` chama a cada ferramenta."""
    if not session_id:
        return False
    caminho = _caminho(session_id, base_dir)
    if caminho is None:
        return False
    dados = load_json(caminho, None)
    return bool(isinstance(dados, dict) and dados.get("paused"))


def _escrever(session_id: str, paused: bool, reason: str, base_dir,
              clock: Callable[[], float]) -> Optional[dict]:
    caminho = _caminho(session_id, base_dir)
    if caminho is None:
        return None
    pasta = _dir(base_dir)
    pasta.mkdir(parents=True, exist_ok=True)
    registro = {"sessionId": session_id, "paused": bool(paused), "reason": str(reason or ""),
               "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(clock()))}
    with FileLease(LEASE, directory=pasta, stale_after=10.0):
        atomic_write_json(caminho, registro, mode=0o600)
    return registro


def pause(session_id: str, *, reason: str = "", base_dir=None,
          clock: Callable[[], float] = time.time) -> Optional[dict]:
    return _escrever(session_id, True, reason, base_dir, clock)


def resume(session_id: str, *, base_dir=None,
           clock: Callable[[], float] = time.time) -> Optional[dict]:
    return _escrever(session_id, False, "", base_dir, clock)


def stopped_turn(session_id: Optional[str], *, base_dir=None) -> bool:
    """A barreira encerrou o turno desta sessao por ela seguir pausada (GATE-20261104-01)."""
    caminho = _caminho(session_id or "", base_dir)
    dados = load_json(caminho, None) if caminho is not None else None
    return bool(isinstance(dados, dict) and dados.get("stoppedTurn"))


def mark_stopped(session_id: str, *, base_dir=None) -> bool:
    """Grava `stoppedTurn` sem mexer no resto: so tem efeito se a sessao continua pausada."""
    caminho = _caminho(session_id, base_dir)
    if caminho is None:
        return False
    with FileLease(LEASE, directory=_dir(base_dir), stale_after=10.0):
        dados = load_json(caminho, None)
        if not (isinstance(dados, dict) and dados.get("paused")):
            return False
        atomic_write_json(caminho, {**dados, "stoppedTurn": True}, mode=0o600)
    return True
