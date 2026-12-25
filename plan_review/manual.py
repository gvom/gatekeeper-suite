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

from suite_core.i18n import tr

from . import edits, protocol, state_machine, texts
from .telegram import AUTO_REVIEW, EXECUTE, MODIFY, build_prompt


def resolve_manual(request, ciclo, revisao, *, store, channel,
                   panel_available: bool = False, goal_hint: str = "",
                   run_panel=None) -> protocol.Decision:
    """Pergunta a decisão e traduz a resposta. Nunca devolve `allow` sem aprovação sua."""
    comum = dict(plan=request.plan, plan_file_path=request.plan_file_path,
                 cycle_id=ciclo.cycle_id, revision_id=revisao.revision_hash)

    if not channel.available():
        # Canal fora do ar não é motivo para bloquear nem para liberar: é motivo para o terminal
        # decidir. Transformar isto em `deny` travaria o trabalho por indisponibilidade de rede.
        return protocol.Decision(
            kind=protocol.DEFER,
            reason=tr("Canal remoto indisponível; decisão pelo terminal.",
                      "Remote channel unavailable; decide in the terminal."), **comum)

    try:
        store.set_state(ciclo.cycle_id, state_machine.WAITING_USER)
    except state_machine.InvalidTransition:
        # O ciclo não está num estado onde perguntar faça sentido. Não invento transição.
        return protocol.Decision(
            kind=protocol.DENY,
            reason=tr("O ciclo está em {estado} e não aceita decisão agora.",
                      "The cycle is in {estado} and does not accept a decision now.",
                      estado=ciclo.state), **comum)

    prompt = build_prompt(goal_hint=goal_hint, plan=request.plan,
                          revision_hash=revisao.revision_hash, round_number=ciclo.round,
                          plan_file_path=request.plan_file_path)
    resposta = channel.ask_decision(
        prompt, offer_panel=panel_available,
        context={"plan": request.plan, "revision_hash": revisao.revision_hash,
                 "round": int(ciclo.round), "goal_hint": goal_hint,
                 "plan_file_path": request.plan_file_path,
                 "session_id": request.session_id})

    if not resposta.answered():
        # Sem resposta no prazo. O estado fica em `WAITING_USER` — a pergunta continua de pé — e o
        # terminal decide agora. §9.4: não transformar silêncio em `allow`.
        return protocol.Decision(
            kind=protocol.DEFER,
            reason=tr("Sem resposta no prazo; decisão pelo terminal.",
                      "No answer in time; decide in the terminal."), **comum)

    vigente = store.current_revision(ciclo.cycle_id)
    if vigente is None or vigente.revision_hash != revisao.revision_hash:
        # Clique na mensagem de um plano que já foi trocado: não decide nem mexe no ciclo novo.
        return protocol.Decision(
            kind=protocol.DEFER,
            reason=tr("O plano mudou depois desta mensagem; decida pelo mais recente.",
                      "The plan changed after this message; decide on the latest one."), **comum)

    if resposta.kind == EXECUTE and (resposta.edits or resposta.feedback.strip()):
        return _execute_edited(request, ciclo, revisao, resposta, store=store, actor=_actor(channel))

    if resposta.kind == EXECUTE:
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_EXECUTE",
                            actor=_actor(channel))
        store.record_approval(ciclo.cycle_id, revisao.revision_hash, kind="USER_EXECUTE",
                              actor=_actor(channel))
        store.authorize(ciclo.cycle_id, revisao.revision_hash)
        return protocol.Decision(
            kind=protocol.ALLOW,
            reason=tr("Plano aprovado por você.", "Plan approved by you."), **comum)

    if resposta.kind == MODIFY:
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_MODIFY",
                            feedback=resposta.feedback, actor=_actor(channel))
        store.set_state(ciclo.cycle_id, state_machine.CHANGES_REQUIRED)
        contexto = resposta.feedback or tr(
            "Você pediu modificações e não detalhou. Reveja o plano e apresente uma versão nova.",
            "Changes were requested without details. Review the plan and present a new version.")
        return protocol.Decision(
            kind=protocol.DENY,
            reason=tr("O plano requer correções antes da execução.",
                      "The plan needs corrections before it runs."),
            additional_context=contexto, **comum)

    if resposta.kind == AUTO_REVIEW:
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_AUTO_REVIEW",
                            actor=_actor(channel))
        store.set_state(ciclo.cycle_id, state_machine.REVIEWING)
        if run_panel is None:
            # Sem painel configurado não invento revisão: o pedido fica registrado e a execução
            # permanece bloqueada, que é o oposto de aprovar por ausência de revisor.
            return protocol.Decision(
                kind=protocol.PENDING,
                reason=tr("Revisão automática solicitada, mas o painel não está configurado.",
                          "Automatic review requested, but the panel is not configured."),
                **comum)
        return run_panel(request, ciclo, revisao)

    # Resposta que eu não sei ler não vira liberação.
    return protocol.Decision(
        kind=protocol.DENY,
        reason=tr("Resposta desconhecida: {tipo}", "Unknown answer: {tipo}",
                  tipo=repr(resposta.kind)), **comum)


def _execute_edited(request, ciclo, revisao, resposta, *, store, actor: str) -> protocol.Decision:
    """Executar com as suas edições e notas: a aprovação vale para o texto que você deixou.

    Se o arquivo do plano não puder receber a edição, nada é aprovado: o agente recebe o que mudar e
    apresenta de novo. Aprovar o texto antigo jogaria fora justamente o que você corrigiu.
    """
    trechos = edits.parse_edits(list(resposta.edits))
    novo = None if trechos is None else edits.apply(request.plan, trechos, resposta.feedback)
    if novo is not None and edits.save(request.plan_file_path, request.cwd, revisao.revision_hash, novo):
        ciclo, revisao, _nova = store.capture(
            session_id=request.session_id, prompt_id=request.prompt_id, cwd=request.cwd, plan=novo,
            plan_file_path=request.plan_file_path)
        store.set_state(ciclo.cycle_id, state_machine.WAITING_USER)
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_EXECUTE", actor=actor)
        store.record_approval(ciclo.cycle_id, revisao.revision_hash, kind="USER_EXECUTE", actor=actor)
        store.authorize(ciclo.cycle_id, revisao.revision_hash)
        # A proxima versao e comparada com o que voce aprovou, nao com o original.
        texts.keep(request.session_id, revisao.revision_hash, revisao.round, novo, request.plan_file_path)
        return protocol.Decision(
            kind=protocol.ALLOW,
            reason=tr("Plano aprovado por você, com as suas alterações.",
                      "Plan approved by you, with your changes."),
            plan=novo, plan_file_path=request.plan_file_path, cycle_id=ciclo.cycle_id,
            revision_id=revisao.revision_hash)

    store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_MODIFY",
                        feedback=resposta.feedback, actor=actor)
    store.set_state(ciclo.cycle_id, state_machine.CHANGES_REQUIRED)
    mudancas = edits.as_diff(request.plan, novo) if novo is not None else edits.as_text(resposta.edits, resposta.feedback)
    return protocol.Decision(
        kind=protocol.DENY,
        reason=tr("O plano foi aprovado com alterações que não puderam ser gravadas no arquivo.",
                  "The plan was approved with changes that could not be written to the file."),
        additional_context=tr("Aplique exatamente estas alterações e apresente o plano de novo:",
                              "Apply exactly these changes and present the plan again:") + "\n\n" + mudancas,
        plan=request.plan, plan_file_path=request.plan_file_path, cycle_id=ciclo.cycle_id,
        revision_id=revisao.revision_hash)


def _actor(channel) -> str:
    try:
        return str(getattr(getattr(channel, "_bridge", None), "_chat_id", "") or "telegram")
    except Exception:
        return "telegram"


def build_channel(config, *, bridge=None) -> Optional[object]:
    """Canal configurado, ou `None` quando a decisão remota está desligada."""
    from .telegram import PlanDecisionChannel
    from .config import GATE_BUDGET_S
    return PlanDecisionChannel(bridge, timeout_s=config.decision_timeout_s, budget_s=GATE_BUDGET_S)


def build_panel_runner(config, *, store, callers=(), session_id: str = "",
                       authority=None, time_left=None) -> Optional[callable]:
    """Fecha o painel automático sobre a configuração, ou `None` quando ele está desligado.

    `time_left()` diz quantos segundos o gancho ainda tem; o painel usa só o que resta.

    O painel é opt-in porque custa dinheiro medido: ~US$ 0,42 por chamada, ~US$ 2,50 por revisão
    completa. Ligá-lo por padrão gastaria sem você pedir.
    """
    if not getattr(config, "panel_enabled", False):
        return None

    def run_panel(request, ciclo, revisao):
        from dataclasses import replace as _replace
        from . import autonomy, engine, protocol, rounds
        from .budget import Budget, Limits
        from .reviewers import Panel
        from .transcript import extract_intent

        # A autoridade do painel vem do piso e do `gk auto` que voce ja configurou — nao de um
        # interruptor paralelo. Sem isso, o painel aprovaria plano num piso `strict`, contradizendo
        # a mesma pergunta ja respondida para ferramentas.
        poder = authority if authority is not None else autonomy.panel_authority(
            session_id or request.session_id, cwd=request.cwd)
        intencao = extract_intent(request.transcript_path, request.prompt_id)
        limites = Limits(max_cost_usd=config.max_cost_usd)
        resta = time_left() if time_left is not None else None
        if resta is not None:
            prazo = max(1.0, min(limites.global_deadline_s, resta))
            limites = _replace(limites, global_deadline_s=prazo,
                               backend_deadline_s=min(limites.backend_deadline_s, prazo))
        orcamento = Budget(limits=limites)
        # Cascata de §14: os backends que voce configurou primeiro, headless como rede de
        # seguranca no fim. `callers` explicito (teste) desliga a montagem automatica.
        if callers:
            transporte = Panel(orcamento, callers=callers)
        else:
            from .backends import build_callers
            # `append_headless=True` e o que faz a selecao vazia continuar funcionando: sem backend
            # nenhum, o painel ainda revisa — so que apenas pelo headless do Claude Code, que e
            # exatamente o comportamento pedido para "nenhum selecionado".
            escolhidos = build_callers(selected=getattr(config, "backends", None))
            transporte = Panel(orcamento, callers=escolhidos, append_headless=True,
                               model=getattr(config, "model", ""))
        painel = engine.PanelInput(
            plan=request.plan, revision_hash=revisao.revision_hash,
            original_intent=intencao.original_request,
            clarifications=intencao.clarifications)

        # Rodada 4, Fase 6: antes, uma unica rodada de `engine.review()` — qualquer coisa que
        # nao fosse APPROVED unanime sempre voltava pro dono, mesmo em pisos com autonomia
        # ligada. `stalemate_policy(poder)` (ja existia, so nunca era chamada aqui) decide se
        # cabe corrigir e revalidar antes de perguntar; `transporte.run_reviser` (novo) e quem
        # de fato pede a correcao a um backend.
        resultado_rodadas = rounds.review_with_autofix(
            painel, policy=autonomy.stalemate_policy(poder), store=store,
            cycle_id=ciclo.cycle_id, run_lens=transporte.run_lens,
            run_reviser=transporte.run_reviser, run_arbiter=transporte.run_arbiter,
            budget=orcamento)
        desfecho = resultado_rodadas.outcome
        request = _replace(request, plan=resultado_rodadas.plan)
        revisao = _replace(revisao, revision_hash=resultado_rodadas.revision_hash)
        comum = dict(plan=request.plan, plan_file_path=request.plan_file_path,
                     cycle_id=ciclo.cycle_id, revision_id=revisao.revision_hash)

        # `engine.review()` sozinho tinha `current_hash=` pra recusar aprovar um plano que
        # mudou ENQUANTO o painel rodava (autorizaria texto que ninguem revisou).
        # `rounds.review_with_autofix()` nao repassa esse parametro pro `en.review()` interno
        # (nao existe no seu contrato) — o mesmo cheque, uma vez so, aqui no final, cobre a
        # mesma garantia: nunca autorizar um hash que nao e mais o vigente no store.
        if desfecho.approved():
            vigente = store.current_revision(ciclo.cycle_id)
            if vigente is None or vigente.revision_hash != revisao.revision_hash:
                desfecho = _replace(
                    desfecho, state=engine.CHANGES_REQUIRED,
                    reasons=desfecho.reasons + (
                        tr("o plano mudou durante a revisão; o resultado não vale para "
                           "o texto atual",
                           "the plan changed during the review; the result does not apply to "
                           "the current text"),))

        avisos = list(desfecho.warnings)
        if not intencao.available:
            # O árbitro decidiu sem a intenção original. Não invalida a revisão, mas não pode ser
            # apresentado como se ela tivesse sido completa.
            avisos.append(tr("intenção original indisponível: {nota}",
                             "original intent unavailable: {nota}", nota=intencao.note))
        elif intencao.note:
            avisos.append(intencao.note)

        if desfecho.state == engine.APPROVED and not poder.may_auto_approve:
            # O painel revisou e nao achou bloqueio, mas nao tem autoridade para aprovar. O
            # resultado volta para voce em vez de virar aprovacao — e o estado volta a esperar sua
            # decisao, para o proximo `ExitPlanMode` mostrar os botoes de novo.
            try:
                store.set_state(ciclo.cycle_id, state_machine.WAITING_USER)
            except state_machine.InvalidTransition:
                pass
            resumo = [tr("O painel não encontrou achado bloqueante.",
                         "The panel found no blocking finding.")]
            resumo += [tr("Ressalva: {aviso}", "Caveat: {aviso}", aviso=a) for a in avisos]
            resumo.append(poder.reason)
            resumo.append(tr("Use Executar para aprovar.", "Use Run to approve."))
            return protocol.Decision(
                kind=protocol.DENY,
                reason=tr("Revisão consultiva concluída ({motivo}).",
                          "Advisory review finished ({motivo}).", motivo=poder.reason),
                additional_context="\n".join(resumo), **comum)

        if desfecho.state == engine.APPROVED:
            store.record_approval(ciclo.cycle_id, revisao.revision_hash, kind="AUTO_APPROVED",
                                 actor="panel")
            store.authorize(ciclo.cycle_id, revisao.revision_hash)
            return protocol.Decision(
                kind=protocol.ALLOW,
                reason=tr("Plano aprovado pelo painel automático ({motivo}).",
                          "Plan approved by the automatic panel ({motivo}).", motivo=poder.reason)
                       + (tr(" Ressalvas: {avisos}", " Caveats: {avisos}",
                             avisos="; ".join(avisos)) if avisos else ""),
                **comum)

        if desfecho.state == engine.CHANGES_REQUIRED:
            try:
                store.set_state(ciclo.cycle_id, state_machine.CHANGES_REQUIRED)
            except state_machine.InvalidTransition:
                pass
            contexto = "\n".join(list(desfecho.corrections) or list(desfecho.reasons))
            return protocol.Decision(
                kind=protocol.DENY,
                reason=tr("O painel automático pediu correções: ",
                          "The automatic panel asked for corrections: ")
                + "; ".join(desfecho.reasons),
                additional_context=contexto, **comum)

        try:
            store.set_state(ciclo.cycle_id, state_machine.BLOCKED_INFRA)
        except state_machine.InvalidTransition:
            pass
        return protocol.Decision(
            kind=protocol.DENY,
            reason=tr("A revisão automática não pôde concluir: ",
                      "The automatic review could not finish: ") + "; ".join(desfecho.reasons),
            **comum)

    return run_panel
