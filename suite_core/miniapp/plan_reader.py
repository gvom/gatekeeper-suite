"""Plano atual para a tela da Mini App — o TEXTO que o chat mostrou cortado, inteiro.

A store do plan review nao guarda o texto de proposito (privacidade, ver `plan_review/models.py`).
O que ela guarda e o `revision_hash` apresentado no chat e o `plan_file_path`. Este modulo le o
arquivo e SO devolve o texto se o hash bater: servir texto que nao e o hash mostrado ao dono
seria pedir decisao sobre uma coisa mostrando outra — o mesmo erro que `store.authorizes` existe
para impedir.

Fail-closed: qualquer duvida levanta `PlanUnavailable` com um `code` de uma palavra.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..i18n import tr


class PlanUnavailable(Exception):
    """`code` em: no_cycle, no_revision, no_file, hash_mismatch, unreadable."""

    def __init__(self, code: str) -> None:
        super().__init__(tr("plano indisponível ({code})", "plan unavailable ({code})", code=code))
        self.code = code


@dataclass(frozen=True)
class CurrentPlan:
    cycle_id: str
    revision_hash: str
    round: int
    plan: str
    plan_file_path: str
    state: str


def _latest_waiting_cycle_id(store, session_id: str = "") -> Optional[str]:
    """Ciclo esperando o dono. Com `session_id`, so o DESSA sessao (Rodada 10): com duas sessoes
    planejando ao mesmo tempo, o mais recente global mostrava o plano da outra no card."""
    from plan_review import state_machine
    if session_id:
        linha = store._conexao.execute(
            "SELECT cycle_id FROM review_cycle WHERE state = ? AND session_id = ? "
            "ORDER BY updated_at DESC, rowid DESC LIMIT 1",
            (state_machine.WAITING_USER, str(session_id))).fetchone()
    else:
        linha = store._conexao.execute(
            "SELECT cycle_id FROM review_cycle WHERE state = ? ORDER BY updated_at DESC, rowid DESC LIMIT 1",
            (state_machine.WAITING_USER,)).fetchone()
    return None if linha is None else str(linha["cycle_id"])


def current_plan(store=None, session_id: str = "") -> CurrentPlan:
    from plan_review.normalize import revision_hash
    from plan_review.store import PlanReviewStore

    fechar = store is None
    store = store or PlanReviewStore()
    try:
        cycle_id = _latest_waiting_cycle_id(store, session_id)
        if not cycle_id:
            raise PlanUnavailable("no_cycle")
        ciclo = store.cycle(cycle_id)
        revisao = store.current_revision(cycle_id)
        if ciclo is None or revisao is None:
            raise PlanUnavailable("no_revision")
        caminho = str(revisao.plan_file_path or "").strip()
        if not caminho:
            raise PlanUnavailable("no_file")
        try:
            texto = Path(caminho).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise PlanUnavailable("unreadable")
        if revision_hash(texto) != revisao.revision_hash:
            raise PlanUnavailable("hash_mismatch")
        return CurrentPlan(cycle_id=cycle_id, revision_hash=revisao.revision_hash,
                           round=int(revisao.round), plan=texto, plan_file_path=caminho,
                           state=str(ciclo.state))
    finally:
        if fechar:
            store.close()
