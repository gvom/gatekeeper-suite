"""Dedup do aviso "plano pronto" compartilhado entre o gate de plano e o gatekeeper.

Rodada 11: com a revisao desligada, o `plan_gate` manda o card com botoes no Telegram. O
`PermissionRequest` do gatekeeper chega depois e mandaria o aviso solto por cima. Os dois usam a
mesma chave (`sha256("<sid>:<plano>")[:16]`) no mesmo arquivo (`gatekeeper_plan_notify.json`), entao
marcar aqui faz o gatekeeper ver "aviso ja enviado" e nao repetir.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from .paths import config_base_dir

FILE_NAME = "gatekeeper_plan_notify.json"
KEEP_S = 24 * 3600.0
MAX_KEYS = 50


def notice_key(session_id: str, plan: str) -> str:
    return hashlib.sha256(f"{session_id}:{plan}".encode("utf-8")).hexdigest()[:16]


def _path() -> str:
    return os.path.join(str(config_base_dir()), FILE_NAME)


def mark_buttons_sent(session_id: str, plan: str, *, now: float = 0.0) -> None:
    agora = now or time.time()
    vistos: dict = {}
    try:
        with open(_path(), encoding="utf-8") as f:
            dados = json.load(f)
        if isinstance(dados, dict):
            vistos = {str(k): float(v) for k, v in dados.items() if isinstance(v, (int, float))}
    except (OSError, ValueError):
        vistos = {}
    vistos[notice_key(str(session_id or ""), str(plan or ""))] = agora
    vistos = {k: v for k, v in vistos.items() if agora - v < KEEP_S}
    if len(vistos) > MAX_KEYS:
        for k in sorted(vistos, key=vistos.get)[:len(vistos) - MAX_KEYS]:
            vistos.pop(k, None)
    tmp = f"{_path()}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(vistos, f)
    os.replace(tmp, _path())
