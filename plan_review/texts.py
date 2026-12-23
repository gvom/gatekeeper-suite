"""Texto dos planos por 30 dias, para comparar versões (decisão do dono, 23/12/2026).

Fica só nesta máquina, com segredos mascarados. É cópia para leitura: nada aqui volta para o plano
nem decide coisa alguma.
"""
from __future__ import annotations

import difflib
import hashlib
import re
import time
from pathlib import Path
from typing import List, Optional

from suite_core.paths import atomic_write_json, load_json, suite_dir
from suite_core.secret_patterns import redact_text

KEEP_S = 30 * 24 * 3600.0
_MAX_CHARS = 400_000
_CONTEXT = 3


def _root() -> Path:
    return suite_dir() / "plan-texts"


def _folder(session_id: str) -> Path:
    return _root() / hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()[:24]


def keep(session_id: str, revision_hash: str, round_number: int, plan: str, plan_file_path: str = "") -> None:
    """Guarda esta versão. Falhar aqui só custa a comparação; a decisão do plano não depende disto."""
    alvo = _folder(session_id) / f"{re.sub(r'[^0-9a-f]', '', str(revision_hash))[:64]}.json"
    arquivo = hashlib.sha256(str(plan_file_path).encode("utf-8")).hexdigest()[:16]
    try:
        prune()
        ultima = next((v for v in reversed(_versions(session_id)) if v.get("file") == arquivo), {})
        # Voltar a um texto antigo e uma versao nova: a data dele anda junto.
        if session_id and ultima.get("hash") != revision_hash:
            atomic_write_json(alvo, {
                "hash": revision_hash, "round": int(round_number), "ts": time.time(),
                "file": arquivo,
                "plan": redact_text(str(plan))[:_MAX_CHARS]}, mode=0o600)
    except OSError:
        pass


def prune(now: Optional[float] = None) -> int:
    limite = (now or time.time()) - KEEP_S
    apagados = 0
    for arquivo in _root().glob("*/*.json"):
        try:
            if arquivo.stat().st_mtime < limite:
                arquivo.unlink()
                apagados += 1
        except OSError:
            continue
    for pasta in _root().glob("*"):
        try:
            pasta.rmdir()  # só some quando está vazia
        except OSError:
            continue
    return apagados


def _versions(session_id: str) -> List[dict]:
    achados = [load_json(a, None) for a in _folder(session_id).glob("*.json")]
    return sorted((v for v in achados if isinstance(v, dict) and isinstance(v.get("plan"), str)),
                  key=lambda v: float(v.get("ts") or 0))


def changes(session_id: str, revision_hash: str) -> Optional[dict]:
    """O que mudou desde a versão anterior do mesmo arquivo de plano, ou `None` se não há anterior.

    `lines`: `op` é `' '`, `'+'`, `'-'` ou `'@'` (trecho igual omitido).
    """
    versoes = _versions(session_id)
    atual = next((v for v in versoes if v.get("hash") == revision_hash), None)
    if atual is None:
        return None
    antes = [v for v in versoes if v["ts"] < atual["ts"] and v.get("file") == atual.get("file")]
    if not antes:
        return None
    linhas = []
    for linha in difflib.unified_diff(antes[-1]["plan"].splitlines(), atual["plan"].splitlines(),
                                      lineterm="", n=_CONTEXT):
        if linha.startswith(("---", "+++")) and not linhas:
            continue
        linhas.append({"op": "@", "text": ""} if linha.startswith("@@") else {"op": linha[0], "text": linha[1:]})
    return {"fromRound": antes[-1].get("round"), "round": atual.get("round"), "lines": linhas}
