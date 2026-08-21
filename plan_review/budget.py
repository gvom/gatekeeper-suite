"""Orçamento e cancelamento do painel. Estourar o teto bloqueia, nunca aprova.

Os limites de §14, e uma regra que atravessa todos: **exceder é `BudgetExceeded`, e o motor traduz
isso em bloqueio.** Um painel que aprova porque acabou o dinheiro seria pior que painel nenhum,
porque daria a aparência de revisão.

O prazo global é medido em relógio monotônico e injetável: a decisão de "ainda dá tempo de chamar
outro revisor?" não pode depender do calendário da máquina.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional


class BudgetExceeded(RuntimeError):
    """Teto atingido. Sempre vira bloqueio, nunca aprovação."""


class Cancelled(RuntimeError):
    """Cancelamento cooperativo — pedido seu ou plano trocado no meio da revisão."""


@dataclass(frozen=True)
class Limits:
    max_rounds: int = 3
    max_calls: int = 24
    max_calls_per_reviewer: int = 2
    max_headless_calls: int = 4
    max_cost_usd: float = 1.0
    global_deadline_s: float = 240.0
    backend_deadline_s: float = 60.0
    max_plan_chars: int = 40_000
    max_context_chars: int = 20_000
    max_findings: int = 40

    def validated(self) -> "Limits":
        for nome in ("max_rounds", "max_calls", "max_calls_per_reviewer", "max_headless_calls",
                     "max_findings"):
            if int(getattr(self, nome)) < 1:
                raise ValueError(f"{nome} deve ser >= 1")
        for nome in ("max_cost_usd", "global_deadline_s", "backend_deadline_s",
                     "max_plan_chars", "max_context_chars"):
            if float(getattr(self, nome)) <= 0:
                raise ValueError(f"{nome} deve ser > 0")
        if self.backend_deadline_s > self.global_deadline_s:
            # Um backend com prazo maior que o global consumiria a janela inteira numa chamada.
            raise ValueError("backend_deadline_s nao pode exceder global_deadline_s")
        return self


@dataclass
class Budget:
    limits: Limits = field(default_factory=Limits)
    clock: Callable[[], float] = time.monotonic
    calls: int = 0
    headless_calls: int = 0
    cost_usd: float = 0.0
    rounds: int = 0
    per_reviewer: Dict[str, int] = field(default_factory=dict)
    cancelled_reason: str = ""
    started_at: Optional[float] = None

    def __post_init__(self):
        self.limits = self.limits.validated()
        if self.started_at is None:
            self.started_at = self.clock()

    # ── tempo ────────────────────────────────────────────────────────────────
    def elapsed(self) -> float:
        return max(0.0, self.clock() - float(self.started_at))

    def remaining(self) -> float:
        return max(0.0, self.limits.global_deadline_s - self.elapsed())

    def expired(self) -> bool:
        return self.remaining() <= 0.0

    def call_deadline(self) -> float:
        """Prazo desta chamada: o menor entre o do backend e o que resta do global."""
        return max(0.0, min(self.limits.backend_deadline_s, self.remaining()))

    # ── cancelamento ─────────────────────────────────────────────────────────
    def cancel(self, reason: str) -> None:
        self.cancelled_reason = str(reason or "cancelado")

    def cancelled(self) -> bool:
        return bool(self.cancelled_reason)

    def check(self) -> None:
        """Levanta se o painel não pode continuar. Chamado antes de cada chamada."""
        if self.cancelled():
            raise Cancelled(self.cancelled_reason)
        if self.expired():
            raise BudgetExceeded(
                f"prazo global de {self.limits.global_deadline_s:.0f}s esgotado")

    # ── contabilidade ────────────────────────────────────────────────────────
    def charge_call(self, reviewer: str, *, headless: bool = False,
                    cost_usd: float = 0.0) -> None:
        """Registra uma chamada. Levanta ANTES de estourar, não depois.

        Cobrar depois de gastar deixaria o último excesso passar — e "só uma chamada além" é
        exatamente como um teto deixa de ser teto.
        """
        self.check()
        if self.calls + 1 > self.limits.max_calls:
            raise BudgetExceeded(f"teto de {self.limits.max_calls} chamadas atingido")
        usadas = self.per_reviewer.get(reviewer, 0)
        if usadas + 1 > self.limits.max_calls_per_reviewer:
            raise BudgetExceeded(
                f"revisor {reviewer} atingiu o teto de "
                f"{self.limits.max_calls_per_reviewer} chamadas")
        if headless and self.headless_calls + 1 > self.limits.max_headless_calls:
            raise BudgetExceeded(
                f"teto de {self.limits.max_headless_calls} chamadas headless atingido")
        custo = max(0.0, float(cost_usd or 0.0))
        if self.cost_usd + custo > self.limits.max_cost_usd:
            raise BudgetExceeded(
                f"custo excederia o teto de US$ {self.limits.max_cost_usd:.2f}")
        self.calls += 1
        self.per_reviewer[reviewer] = usadas + 1
        if headless:
            self.headless_calls += 1
        self.cost_usd += custo

    def start_round(self) -> int:
        """Abre uma rodada nova. O cap por revisor vale DENTRO de uma rodada.

        Ele existe para conter retry/fallback repetido na mesma rodada — não para
        impedir que o mesmo revisor participe de rodadas de correção legítimas.
        Sem o reset, `max_calls_per_reviewer` < `max_rounds` transformaria o teto
        de rodadas em BLOCKED_INFRA antes da hora. O teto global (`max_calls`)
        continua acumulando entre rodadas.
        """
        self.check()
        if self.rounds + 1 > self.limits.max_rounds:
            raise BudgetExceeded(f"teto de {self.limits.max_rounds} rodadas atingido")
        self.rounds += 1
        self.per_reviewer = {}
        return self.rounds

    def can_afford(self, reviewer: str, *, headless: bool = False) -> bool:
        """Pergunta sem cobrar. Útil para decidir se vale tentar o fallback."""
        try:
            snapshot = (self.calls, dict(self.per_reviewer), self.headless_calls, self.cost_usd)
            self.charge_call(reviewer, headless=headless)
        except (BudgetExceeded, Cancelled):
            return False
        else:
            self.calls, self.per_reviewer, self.headless_calls, self.cost_usd = (
                snapshot[0], snapshot[1], snapshot[2], snapshot[3])
            return True

    def snapshot(self) -> dict:
        """Estado para a telemetria. Sem isto, um teto atingido é invisível no log."""
        return {"calls": self.calls, "headlessCalls": self.headless_calls,
                "costUsd": round(self.cost_usd, 4), "rounds": self.rounds,
                "elapsedS": round(self.elapsed(), 2),
                "remainingS": round(self.remaining(), 2),
                "perReviewer": dict(self.per_reviewer),
                "cancelled": self.cancelled_reason}


def truncate(texto: str, limite: int) -> tuple:
    """Corta declarando o corte. Devolve `(texto, foi_cortado)`.

    Cortar em silêncio faria o revisor opinar sobre metade do plano acreditando ver o todo.
    """
    bruto = str(texto or "")
    if len(bruto) <= limite:
        return bruto, False
    return bruto[:limite], True
