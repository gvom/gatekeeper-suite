"""Modelos do ciclo de revisão. Congelados, e sem lugar para o texto do plano.

O plano não entra em nenhum modelo de propósito: ele chega inteiro no payload do hook a cada
chamada, então guardá-lo seria custo de privacidade (§21) sem ganho. O que precisa persistir é o
**hash**, porque é ele que amarra uma aprovação a um texto.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PlanCycle:
    cycle_id: str
    session_id: str
    prompt_id: str
    cwd: str
    state: str
    round: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PlanRevision:
    cycle_id: str
    revision_hash: str
    round: int
    plan_chars: int
    plan_file_path: str
    created_at: str
