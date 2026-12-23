"""Como terminou o ultimo turno de cada sessao (GATE-20261223-08 e 14).

O Stop grava aqui o veredito, e o proximo pedido o invalida. E o que a tela inicial mostra numa
sessao parada: concluida, incompleta, esperando voce, ou parada sem nada que prove a conclusao.
"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Optional, Sequence

from .paths import atomic_write_json, load_json, suite_dir
from .secret_patterns import redact_text

WORKING = "working"
COMPLETED, INCOMPLETE, NEEDS_USER, UNVERIFIED = "completed", "incomplete", "needs_user", "unverified"
OUTCOMES = (WORKING, COMPLETED, INCOMPLETE, NEEDS_USER, UNVERIFIED)


def outcome_path(session_id: str) -> Path:
    nome = hashlib.sha256(str(session_id).encode("utf-8")).hexdigest()[:24]
    return suite_dir() / "session-outcome" / f"{nome}.json"


def load(session_id: str) -> dict:
    """Registro da sessao; `{}` quando nao ha ou nao da para ler."""
    dados = load_json(outcome_path(session_id), None) if session_id else None
    return dados if isinstance(dados, dict) and dados.get("outcome") in OUTCOMES else {}


def note_prompt(session_id: str, *, now: Optional[float] = None) -> dict:
    """Pedido novo: o veredito anterior deixa de valer. Devolve o que valia, para fechar o card."""
    anterior = load(session_id)
    agora = time.time() if now is None else now
    atomic_write_json(outcome_path(session_id), {
        "sessionId": session_id, "outcome": WORKING, "at": agora, "promptAt": agora})
    return anterior


def record(session_id: str, outcome: str, *, reason: str = "", pending: Sequence[str] = (),
           card: str = "", now: Optional[float] = None) -> dict:
    if outcome not in OUTCOMES:
        raise ValueError(f"desfecho invalido: {outcome}")
    dados = {"sessionId": session_id, "outcome": outcome, "at": time.time() if now is None else now,
             "promptAt": float(load(session_id).get("promptAt") or 0.0), "reason": redact_text(str(reason))[:300],
             # Os itens vem do pedido do dono: podem trazer senha.
             "pending": [redact_text(str(p))[:200] for p in list(pending)[:20]], "card": str(card)}
    atomic_write_json(outcome_path(session_id), dados)
    return dados
