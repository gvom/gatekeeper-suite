"""Permissões lembradas: o MESMO comando, na MESMA pasta, até vencer.

A regra guarda só a impressão digital da chamada, nunca um padrão: mudou uma letra do comando, a
pasta ou um arquivo citado nele, o pedido volta. Quem calcula a impressão é o guardião, e ele a deixa
vazia para o que nunca pode ser lembrado (produção, publicação, rede, destruição, segredo).
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import List, Optional

from .locks import FileLease
from .paths import atomic_write_json, load_json, suite_dir

DEFAULT_DAYS = 7
MAX_DAYS = 30
MAX_RULES = 200
_DAY = 86400.0


def _path() -> Path:
    return suite_dir() / "project-rules.json"


def _read() -> List[dict]:
    dados = load_json(_path(), {})
    itens = dados.get("rules") if isinstance(dados, dict) else None
    return [r for r in itens if isinstance(r, dict) and r.get("exact")] if isinstance(itens, list) else []


def _expires(rule: dict) -> float:
    try:
        return float(rule.get("expires") or 0)
    except (TypeError, ValueError):
        return 0.0


def active(now: Optional[float] = None) -> List[dict]:
    agora = time.time() if now is None else now
    return [r for r in _read() if _expires(r) > agora]


def exists() -> bool:
    """Barato: evita calcular a impressão digital quando não há regra nenhuma."""
    return _path().is_file()


def match(exact: str, now: Optional[float] = None) -> Optional[dict]:
    return next((r for r in active(now) if r["exact"] == exact), None) if exact else None


def _write(change) -> bool:
    lease = FileLease("project-rules", stale_after=10.0)
    if not lease.acquire(timeout=3.0):
        return False
    try:
        atomic_write_json(_path(), {"rules": change(active())[-MAX_RULES:]}, mode=0o600)
        return True
    except OSError:
        return False
    finally:
        lease.release()


def allow(decision: dict, days: int = DEFAULT_DAYS) -> Optional[dict]:
    """Cria a regra a partir de uma decisão do registro. None se ela não pode ser lembrada."""
    exact = str(decision.get("exact") or "")
    if not exact:
        return None
    agora = time.time()
    regra = {"id": exact[:12], "exact": exact, "project": decision.get("project") or "",
             "command": str(decision.get("command") or "")[:300], "created": agora,
             "expires": agora + max(1, min(int(days), MAX_DAYS)) * _DAY}
    return regra if _write(lambda atuais: [*(r for r in atuais if r["exact"] != exact), regra]) else None


def revoke(rule_id: str) -> bool:
    if not any(r.get("id") == rule_id for r in active()):
        return False
    return _write(lambda atuais: [r for r in atuais if r.get("id") != rule_id])
