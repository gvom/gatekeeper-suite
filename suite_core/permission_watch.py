"""Pedidos de permissao em curso, por sessao (GATE-20261223-11).

O Claude Code avisa "esperando voce" ~6s depois de abrir o dialogo, mesmo com o hook ainda decidindo.
No autonomo isso virava um aviso no celular para algo que ninguem precisava responder. Aqui fica
escrito o que o hook esta fazendo; o aviso so sai quando sobrou pergunta para o dono.

Um arquivo por chamada: dois hooks da mesma sessao nunca disputam o mesmo arquivo.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import List, Optional, Tuple

from .locks import pid_alive, pid_reused
from .paths import atomic_write_json, load_json, suite_dir

INFLIGHT, RESOLVED, ASKED = "inflight", "resolved", "asked"
# Quanto tempo uma decisao recente ainda explica um aviso que chega atrasado.
RECENT_S = 15.0
_KEEP_S = 600.0


def _folder(session_id: str, base_dir=None) -> Path:
    nome = hashlib.sha256(str(session_id or "sem-sessao").encode("utf-8")).hexdigest()[:24]
    return Path(base_dir or suite_dir()) / "permission-watch" / nome


def _silenced(call: Path) -> Path:
    return call.with_suffix(".silenced")


def begin(session_id: str, tool: str, *, base_dir=None) -> Optional[Path]:
    """Abre o registro desta chamada; None se nao deu para gravar (e ai o aviso sai, como antes)."""
    pasta = _folder(session_id, base_dir)
    try:
        _sweep(pasta)
        call = pasta / f"{os.getpid()}-{time.time_ns()}.json"
        atomic_write_json(call, {"pid": os.getpid(), "tool": str(tool), "state": INFLIGHT, "ts": time.time()})
        return call
    except OSError:
        return None


def finish(call: Optional[Path], resolved: bool) -> bool:
    """Fecha o registro. True quando um aviso foi calado e a pergunta sobrou para o dono."""
    if call is None:
        return False
    try:
        atomic_write_json(call, {"pid": os.getpid(), "state": RESOLVED if resolved else ASKED, "ts": time.time()})
        return not resolved and _silenced(call).exists()
    except OSError:
        return False


def should_silence(session_id: str, *, base_dir=None) -> bool:
    """O dialogo aberto agora ainda esta com o hook, ou acabou de ser resolvido por ele?"""
    agora = time.time()
    vivos: List[Path] = []
    recentes = set()
    for call, estado, ts in _calls(_folder(session_id, base_dir)):
        if estado == INFLIGHT:
            pid = int(call.name.split("-", 1)[0])
            if pid_alive(pid) and not pid_reused(pid, call):
                vivos.append(call)
        elif agora - ts < RECENT_S:
            recentes.add(estado)
    if ASKED in recentes:
        return False
    for call in vivos:
        try:
            _silenced(call).touch()
        except OSError:
            return False  # sem a marca ninguem avisaria depois
    return bool(vivos) or RESOLVED in recentes


def _calls(pasta: Path) -> List[Tuple[Path, str, float]]:
    achados = []
    for call in pasta.glob("*-*.json") if pasta.is_dir() else ():
        dados = load_json(call, None)
        if isinstance(dados, dict):
            achados.append((call, str(dados.get("state")), float(dados.get("ts") or 0.0)))
    return achados


def _sweep(pasta: Path) -> None:
    limite = time.time() - _KEEP_S
    for call, estado, ts in _calls(pasta):
        pid = int(call.name.split("-", 1)[0])
        if ts < limite and (estado != INFLIGHT or not pid_alive(pid)):
            call.unlink(missing_ok=True)
            _silenced(call).unlink(missing_ok=True)
