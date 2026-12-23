"""Mensagens cujo teclado nao pode ser retirado porque a rede caiu (GATE-20261223-26).

Quem perguntou e um hook que termina; sem esta fila, os botoes ficavam no celular sem ninguem para
responder. A proxima conversa com o Telegram retira. So o id da mensagem fica guardado.
"""
from __future__ import annotations

import time
from typing import Callable

from .paths import atomic_write_json, suite_dir

KEEP_S = 47 * 3600.0  # o Telegram recusa editar mensagem com mais de 48 h


def _pasta():
    return suite_dir() / "stale-buttons"


def later(message_id: object) -> None:
    try:
        atomic_write_json(_pasta() / f"{int(str(message_id))}.json", {"ts": time.time()})
    except (OSError, ValueError):
        pass  # o clique tardio ainda e respondido pelo registro de perguntas


def sweep(clear: Callable[[int], bool], *, limit: int = 2) -> int:
    """Retira ate `limit` teclados. `clear` devolve True quando nao ha mais o que fazer na mensagem."""
    feitos = 0
    try:
        fila = sorted(_pasta().glob("*.json"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return 0
    for arquivo in fila:
        try:
            if time.time() - arquivo.stat().st_mtime > KEEP_S:
                arquivo.unlink()
                continue
            if feitos >= limit or not clear(int(arquivo.stem)):
                break
            arquivo.unlink()
            feitos += 1
        except (OSError, ValueError):
            break
    return feitos
