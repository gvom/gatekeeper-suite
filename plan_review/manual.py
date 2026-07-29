"""Fluxo manual: você decide o plano pelo Telegram, e o terminal é o fallback.

A regra que ordena tudo: **ausência de resposta nunca é aprovação.** Sem canal disponível ou sem
resposta no prazo, o resultado é `defer` — que devolve o caso ao prompt nativo do Claude Code, onde
você decide no terminal. §9.4 pede exatamente isso, e a medição confirmou que `defer` é abstenção,
não decisão.

`Executar` autoriza **o hash que apareceu na mensagem**, não "o plano". Se o plano mudar entre a
pergunta e a resposta, o hash muda e a autorização não alcança o texto novo — é o mesmo mecanismo
que faz uma aprovação velha não valer para plano novo.

`Modificar` devolve `deny` com o seu texto em `additionalContext`, o que mantém o Claude no plan
mode e entrega a correção. Medido na sonda: `additionalContext` chega ao modelo junto com a
negativa.
"""
from __future__ import annotations

from typing import Optional

from . import protocol, state_machine
from .telegram import AUTO_REVIEW, EXECUTE, MODIFY, build_prompt


def resolve_manual(request, ciclo, revisao, *, store, channel,
                   panel_available: bool = False, goal_hint: str = "") -> protocol.Decision:
    """Pergunta a decisão e traduz a resposta. Nunca devolve `allow` sem aprovação sua."""
    comum = dict(plan=request.plan, plan_file_path=request.plan_file_path,
                 cycle_id=ciclo.cycle_id, revision_id=revisao.revision_hash)

    if not channel.available():
        # Canal fora do ar não é motivo para bloquear nem para liberar: é motivo para o terminal
        # decidir. Transformar isto em `deny` travaria o trabalho por indisponibilidade de rede.
        return protocol.Decision(
            kind=protocol.DEFER,
            reason="Canal remoto indisponivel; decisao pelo terminal.", **comum)

    try:
        store.set_state(ciclo.cycle_id, state_machine.WAITING_USER)
    except state_machine.InvalidTransition:
        # O ciclo não está num estado onde perguntar faça sentido. Não invento transição.
        return protocol.Decision(
            kind=protocol.DENY,
            reason=f"O ciclo esta em {ciclo.state} e nao aceita decisao agora.", **comum)

    prompt = build_prompt(goal_hint=goal_hint, plan=request.plan,
                          revision_hash=revisao.revision_hash, round_number=ciclo.round,
                          plan_file_path=request.plan_file_path)
    resposta = channel.ask_decision(prompt, offer_panel=panel_available)

    if not resposta.answered():
        # Sem resposta no prazo. O estado fica em `WAITING_USER` — a pergunta continua de pé — e o
        # terminal decide agora. §9.4: não transformar silêncio em `allow`.
        return protocol.Decision(
            kind=protocol.DEFER,
            reason="Sem resposta no prazo; decisao pelo terminal.", **comum)

    if resposta.kind == EXECUTE:
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_EXECUTE",
                            actor=_actor(channel))
        store.record_approval(ciclo.cycle_id, revisao.revision_hash, kind="USER_EXECUTE",
                              actor=_actor(channel))
        store.authorize(ciclo.cycle_id, revisao.revision_hash)
        return protocol.Decision(kind=protocol.ALLOW, reason="Plano aprovado por voce.", **comum)

    if resposta.kind == MODIFY:
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_MODIFY",
                            feedback=resposta.feedback, actor=_actor(channel))
        store.set_state(ciclo.cycle_id, state_machine.CHANGES_REQUIRED)
        contexto = resposta.feedback or (
            "Você pediu modificações e não detalhou. Reveja o plano e apresente uma versão nova.")
        return protocol.Decision(
            kind=protocol.DENY,
            reason="O plano requer correcoes antes da execucao.",
            additional_context=contexto, **comum)

    if resposta.kind == AUTO_REVIEW:
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_AUTO_REVIEW",
                            actor=_actor(channel))
        store.set_state(ciclo.cycle_id, state_machine.REVIEWING)
        return protocol.Decision(
            kind=protocol.PENDING,
            reason="Revisao automatica solicitada; a execucao permanece bloqueada.", **comum)

    # Resposta que eu não sei ler não vira liberação.
    return protocol.Decision(
        kind=protocol.DENY, reason=f"Resposta desconhecida: {resposta.kind!r}", **comum)


def _actor(channel) -> str:
    try:
        return str(getattr(getattr(channel, "_bridge", None), "_chat_id", "") or "telegram")
    except Exception:
        return "telegram"


def build_channel(config, *, bridge=None) -> Optional[object]:
    """Canal configurado, ou `None` quando a decisão remota está desligada."""
    from .telegram import PlanDecisionChannel
    return PlanDecisionChannel(bridge, timeout_s=config.decision_timeout_s)
