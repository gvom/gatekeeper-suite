"""Impressao barata do estado em disco: data e tamanho dos arquivos, sem reler o conteudo."""
from __future__ import annotations

import hashlib
import os
import threading
import time
from typing import List, Optional, Tuple

_MIN_TTL_S = 1.0
_LOCK = threading.Lock()
_VIVAS: dict = {"ate": 0.0, "itens": None}


def file_mark(path) -> Optional[Tuple[int, int]]:
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


def dir_marks(path, suffix: str = ".json") -> List[Tuple[str, int, int]]:
    try:
        with os.scandir(path) as entradas:
            marcas = []
            for entrada in entradas:
                if not entrada.name.endswith(suffix):
                    continue  # travas e temporarios do atomic_write mudam sem o dado mudar
                try:
                    info = entrada.stat()
                except OSError:
                    continue
                marcas.append((entrada.name, info.st_mtime_ns, info.st_size))
    except OSError:
        return []
    return sorted(marcas)


def digest(*partes) -> str:
    return hashlib.sha1(repr(partes).encode("utf-8", "replace")).hexdigest()[:12]


def live() -> list:
    """Sessoes vivas, reusadas por 1 s (ou 3x o custo da consulta: o fallback pela CLI leva 2-3 s)."""
    from .. import session_registry
    with _LOCK:
        if _VIVAS["itens"] is None or time.monotonic() >= _VIVAS["ate"]:
            inicio = time.monotonic()
            _VIVAS["itens"] = session_registry.live_sessions()
            fim = time.monotonic()
            _VIVAS["ate"] = fim + max(_MIN_TTL_S, 3 * (fim - inicio))
        return list(_VIVAS["itens"])


def live_marks() -> list:
    return [(s.session_id, s.status, s.name, s.cwd) for s in live()]


def reset_cache() -> None:
    with _LOCK:
        _VIVAS.update(ate=0.0, itens=None)
