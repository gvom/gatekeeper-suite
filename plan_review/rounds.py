"""Laço de rodadas: revisão → correção → recaptura, até aprovar ou esgotar.

O laço não decide o destino do plano — isso é do chamador (gate/manual). Ele apenas
repete o painel com autocorreção quando a política permite, e devolve um resultado
honesto sobre COMO parou:

  * `outcome.approved()`   — o painel aprovou (nesta ou numa rodada corrigida);
  * `exhausted=False`      — a política manda devolver ao humano (ASK na primeira recusa);
  * `exhausted=True`       — não dava mais: teto de rodadas, revisão falhou, orçamento
                             estourou (BLOCKED_INFRA) ou política de correção sem reviser.

Transições da store por rodada de correção (§7): REVIEWING → CHANGES_REQUIRED →
PLAN_CAPTURED (recaptura do plano revisado) → REVIEWING. O estado FINAL do ciclo é
responsabilidade do chamador, que conhece o piso e o modo.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Dict, Optional, Tuple

from . import engine as en
from . import revision as rvn
from . import state_machine as sm
from .budget import Budget, BudgetExceeded, Cancelled

# Políticas de impasse por piso (mapeadas em quem chama; aqui só o comportamento).
ASK = "ASK"                        # não corrige: devolve ao humano na primeira recusa
FIX_THEN_ASK = "FIX_THEN_ASK"      # corrige até o teto; esgotou -> humano
FIX_THEN_DECIDE = "FIX_THEN_DECIDE"  # corrige até o teto; esgotou -> chamador decide

_FIXING = frozenset({FIX_THEN_ASK, FIX_THEN_DECIDE})


@dataclass(frozen=True)
class RoundsResult:
    outcome: en.Outcome
    plan: str
    revision_hash: str
    rounds_used: int
    exhausted: bool
    trail: Tuple[Dict[str, object], ...] = ()


def _fixes(policy: str) -> bool:
    """Política desconhecida não corrige nada: fail-safe é perguntar, nunca inventar."""
    return str(policy or "").strip().upper() in _FIXING


def review_with_autofix(panel: en.PanelInput, *, policy: str, store, cycle_id: str,
                        run_lens: Callable, run_reviser: Optional[Callable] = None,
                        run_arbiter: Optional[Callable] = None,
                        run_validator: Optional[Callable] = None,
                        budget: Optional[Budget] = None) -> RoundsResult:
    """Roda o painel com autocorreção. Devolve o último desfecho e o plano vigente."""
    orcamento = budget or Budget()
    plano = panel.plan
    hash_atual = panel.revision_hash
    trilha: list = []

    def _resultado(desfecho: en.Outcome, esgotado: bool) -> RoundsResult:
        return RoundsResult(outcome=desfecho, plan=plano, revision_hash=hash_atual,
                            rounds_used=orcamento.rounds, exhausted=esgotado,
                            trail=tuple(trilha))

    while True:
        desfecho = en.review(replace(panel, plan=plano, revision_hash=hash_atual),
                             run_lens=run_lens, run_arbiter=run_arbiter,
                             run_validator=run_validator, budget=orcamento)
        trilha.append({"round": orcamento.rounds, "revisionHash": hash_atual,
                       "state": desfecho.state, "reasons": list(desfecho.reasons)})

        if desfecho.approved():
            return _resultado(desfecho, False)
        if desfecho.state == en.BLOCKED_INFRA:
            # Orçamento/infra no meio do caminho: fail-closed, nada de nova tentativa.
            return _resultado(desfecho, True)
        if not _fixes(policy):
            return _resultado(desfecho, False)
        if run_reviser is None:
            trilha[-1]["revisionError"] = "politica de correcao sem reviser configurado"
            return _resultado(desfecho, True)
        if orcamento.rounds >= orcamento.limits.max_rounds:
            return _resultado(desfecho, True)

        try:
            revisado = rvn.revise(plano, desfecho, original_intent=panel.original_intent,
                                  run_reviser=run_reviser, budget=orcamento)
        except rvn.RevisionError as erro:
            trilha[-1]["revisionError"] = str(erro)
            return _resultado(desfecho, True)
        except (BudgetExceeded, Cancelled) as erro:
            trilha[-1]["revisionError"] = f"orcamento: {erro}"
            return _resultado(desfecho, True)

        # Recaptura do plano revisado: a aprovação vale para um hash, não para o ciclo.
        ciclo = store.cycle(cycle_id)
        store.set_state(cycle_id, sm.CHANGES_REQUIRED)
        ciclo, rev, _ = store.capture(session_id=ciclo.session_id,
                                      prompt_id=ciclo.prompt_id, cwd=ciclo.cwd,
                                      plan=revisado)
        store.set_state(cycle_id, sm.REVIEWING)
        plano, hash_atual = revisado, rev.revision_hash
