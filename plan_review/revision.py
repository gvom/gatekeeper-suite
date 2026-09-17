# -*- coding: utf-8 -*-
"""Gerador de revisão de plano: transforma achados mantidos em plano corrigido, via LLM.

O painel negou e apontou correções objetivas; este módulo pede ao modelo o plano completo
corrigido. **Nada aqui aprova coisa alguma.** Toda resposta suspeita vira `RevisionError`,
e quem chama trata isso como "rodadas esgotadas" — o caminho seguro é sempre devolver a
decisão para o dono, nunca deixar uma revisão degenerada passar como progresso.

A intenção original vem **do transcript** (mesma regra do árbitro, §arbiter): a seção
`Context` que o próprio plano escreveu sobre si não serve de fonte — um plano ruim
descreveria a própria intenção de forma conveniente.
"""
from __future__ import annotations

import json
from typing import Callable, Tuple

from .budget import Budget, truncate

REVISION_SCHEMA = {
    "type": "object",
    "properties": {"plan": {"type": "string"}},
    "required": ["plan"],
    "additionalProperties": False,
}

REVISER = "revision"


class RevisionError(ValueError):
    """Revisão inválida. Tratar como rodadas esgotadas — nunca como aprovação."""


def _upheld_findings(outcome) -> list:
    """Achados dos critérios mantidos, com o essencial para corrigir sem alucinar."""
    mantidos = set(outcome.upheld)
    linhas = []
    for voto in outcome.votes:
        if mantidos and voto.criterion_id not in mantidos:
            continue
        for achado in voto.findings:
            linhas.append({
                "criterionId": achado.criterion_id,
                "planSection": achado.plan_section,
                "evidence": achado.evidence,
                "correction": achado.correction,
            })
    return linhas


def build_revision_prompt(plan: str, outcome, *, original_intent: str,
                          limits) -> Tuple[str, bool]:
    """Prompt de correção. Devolve `(prompt, truncou_o_plano)`."""
    plano, cortou = truncate(plan, limits.max_plan_chars)
    achados = json.dumps(_upheld_findings(outcome), ensure_ascii=False, indent=1)
    linhas = [
        "Você vai corrigir um plano de implementação reprovado por um painel de revisão.",
        "Regras:",
        "  - responda APENAS o JSON do schema, no formato {\"plan\": \"...\"};",
        "  - devolva o plano COMPLETO corrigido, não um diff nem um resumo;",
        "  - corrija todos os achados listados, sem inventar escopo novo;",
        "  - preserve tudo que não foi apontado.",
        "",
        "── Pedido original de quem pediu o plano (fonte da intenção) ──",
        original_intent or "(não disponível)",
        "",
        "── Achados mantidos pelo painel ──",
        achados,
    ]
    if outcome.corrections:
        linhas += ["", "── Correções pedidas ──"] + [f"- {c}" for c in outcome.corrections]
    linhas += ["", "── Plano a corrigir ──", plano]
    return "\n".join(linhas), cortou


def revise(plan: str, outcome, *, original_intent: str, run_reviser: Callable,
           budget: Budget) -> str:
    """Uma rodada de revisão. Devolve o texto do plano revisado, ou levanta.

    `run_reviser(prompt, schema, deadline_s)` devolve o dict bruto do modelo.
    `BudgetExceeded`/`Cancelled` propagam intactos — teto é teto, não é falha de revisão.
    """
    prompt, _ = build_revision_prompt(plan, outcome, original_intent=original_intent,
                                      limits=budget.limits)
    # Cobra ANTES de gastar, como as lentes: estourar aqui propaga, não vira RevisionError.
    budget.charge_call(REVISER)
    try:
        bruto = run_reviser(prompt, REVISION_SCHEMA, budget.call_deadline())
    except Exception as erro:
        raise RevisionError(f"transporte falhou: {type(erro).__name__}: {erro}") from erro

    if not isinstance(bruto, dict) or not isinstance(bruto.get("plan"), str):
        raise RevisionError("resposta fora do schema {plan: str}")
    revisado = bruto["plan"]
    # Achado ao vivo (Rodada 4, Fase 6): o modelo às vezes devolve o próprio envelope
    # `{"plan": "..."}` codificado DENTRO do campo `plan` (o exemplo de formato no prompt,
    # linha acima em `build_revision_prompt`, "vaza" pro valor). Sem desembrulhar, o plano
    # vira texto com `\n` literal e a próxima rodada revisa lixo. Só desembrulha se o
    # resultado bater com o mesmo schema — nunca por achar que "começa com `{`" já basta,
    # senão um plano legítimo que cite JSON na Etapa 1 seria destruído.
    for _ in range(2):
        candidato = revisado.strip()
        if not (candidato.startswith("{") and candidato.endswith("}")):
            break
        try:
            interno = json.loads(candidato)
        except ValueError:
            break
        if not (isinstance(interno, dict) and isinstance(interno.get("plan"), str)):
            break
        revisado = interno["plan"]
    if not revisado.strip():
        raise RevisionError("plano revisado vazio")
    if len(revisado) > budget.limits.max_plan_chars:
        raise RevisionError(
            f"plano revisado com {len(revisado)} chars excede o teto de "
            f"{budget.limits.max_plan_chars}")
    if revisado.strip() == str(plan).strip():
        raise RevisionError("plano revisado idêntico ao original — revisão não corrigiu nada")
    return revisado
