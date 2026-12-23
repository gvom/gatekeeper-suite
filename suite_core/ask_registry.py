"""Perguntas com botões em aberto no Telegram, para reconhecer o clique que chegou tarde.

Quem pergunta é um processo de hook que morre junto com o prazo. O clique posterior não tem mais
dono: sem este registro, o botão ficava girando no celular e nada respondia. Só metadados: nunca o
texto da pergunta.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Optional

from .locks import pid_alive, pid_reused
from .paths import atomic_write_json, load_json, suite_dir

OPEN = "open"
ANSWERED = "answered"
EXPIRED = "expired"
KEEP_S = 7 * 86400
_NONCE = re.compile(r"[0-9a-f]{8}")


def _file(nonce: str) -> Optional[Path]:
    return suite_dir() / "remote-asks" / f"{nonce}.json" if _NONCE.fullmatch(nonce) else None


def _prune(pasta: Path) -> None:
    limite = time.time() - KEEP_S
    for arquivo in pasta.glob("*.json"):
        try:
            if arquivo.stat().st_mtime < limite:
                arquivo.unlink()
        except OSError:
            continue


def opened(nonce: str, deadline: float, *, pid: Optional[int] = None) -> None:
    arquivo = _file(nonce)
    if arquivo is None:
        return
    try:
        atomic_write_json(arquivo, {"state": OPEN, "deadline": float(deadline), "pid": int(pid or os.getpid())})
        _prune(arquivo.parent)
    except OSError:
        pass  # sem registro, o clique tardio cai na regra da idade da mensagem


def closed(nonce: str, outcome: str) -> None:
    arquivo = _file(nonce)
    if arquivo is None:
        return
    try:
        atomic_write_json(arquivo, {"state": outcome})
    except OSError:
        pass


def state(nonce: str) -> str:
    """`open`, `answered`, `expired`, ou '' se nunca foi registrada. Dono morto conta como vencida."""
    arquivo = _file(nonce)
    dados = load_json(arquivo, {}) if arquivo is not None and arquivo.is_file() else {}
    if not isinstance(dados, dict):
        return ""
    situacao = str(dados.get("state") or "")
    if situacao != OPEN:
        return situacao
    try:
        vivo = pid_alive(int(dados["pid"])) and not pid_reused(int(dados["pid"]), arquivo)
        no_prazo = time.time() < float(dados["deadline"]) + 5
    except (KeyError, TypeError, ValueError):
        return EXPIRED
    return OPEN if vivo and no_prazo else EXPIRED
