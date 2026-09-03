"""Disponibilidade da Mini App para `SURFACE=auto`: um arquivo de heartbeat, zero rede.

Quem decide se um botao web_app entra na mensagem e o guardiao ou o governor, no caminho de
ENVIO — nao pode pagar um GET ao tunel publico ali. A API escreve `miniapp-status.json` a cada
30s com a URL publica que ela mesma enxerga; o leitor so confere idade, https e pid vivo.
Qualquer duvida -> False, e `surface_for` cai em `chat` (fallback permanente do dono).

TTL de 90s = 3 batimentos perdidos. Menor que isso e um GC do Windows atrasando o heartbeat
viraria botao sumindo e voltando; maior e um tunel morto seguiria "disponivel" por minutos.
"""
from __future__ import annotations

import os
import time
from typing import Callable

from ..locks import pid_alive
from ..paths import atomic_write_json, load_json, suite_dir

STATUS_FILE = "miniapp-status.json"
TTL_S = 90.0


def write_status(base_dir=None, *, public_url: str, clock: Callable[[], float] = time.time) -> None:
    base = base_dir or suite_dir()
    atomic_write_json(base / STATUS_FILE,
                      {"ts": float(clock()), "public_url": str(public_url or ""), "pid": os.getpid()},
                      mode=0o600)


def read_status(base_dir=None) -> dict:
    try:
        dados = load_json((base_dir or suite_dir()) / STATUS_FILE, None)
    except Exception:
        return {}
    return dados if isinstance(dados, dict) else {}


def is_available(base_dir=None, *, clock: Callable[[], float] = time.time) -> bool:
    """True so com heartbeat fresco (0 <= idade < TTL_S), URL https e pid do escritor vivo."""
    try:
        dados = read_status(base_dir)
        if not dados:
            return False
        ts = float(dados.get("ts") or 0.0)
        idade = float(clock()) - ts
        if idade < 0.0 or idade >= TTL_S:
            return False
        url = str(dados.get("public_url") or "").strip()
        if not url.lower().startswith("https://"):
            return False
        pid = int(dados.get("pid") or 0)
        return bool(pid) and pid_alive(pid)
    except Exception:
        return False
