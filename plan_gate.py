#!/usr/bin/env python3
"""Hook de `ExitPlanMode` (`PreToolUse` e `PermissionRequest`): nenhum plano sai do plan mode sem decisão válida.

A medição que governa este arquivo inteiro: **um hook que quebra faz o Claude Code LIBERAR a
ferramenta.** Sonda de 29/07 — `exit 1` sem output liberou o `ExitPlanMode` e o transcript ainda
disse "User has approved your plan" quando ninguém aprovou nada. Consequências diretas:

  * o gate **sempre sai com 0**. A decisão vive no JSON impresso, nunca no código de saída;
  * todo caminho de erro **imprime `deny` explicitamente**, inclusive erro de codificação: se o
    `print` acentuado falhar, há um segundo `print` só-ASCII, porque um bloqueio que não chega ao
    stdout não é bloqueio;
  * `except BaseException` é deliberado. Uma exceção que escapasse daqui seria liberação.

Também medido, e por isso o desenho é este:

  * `deny` bloqueia de verdade, e `additionalContext` chega ao modelo — o canal de correção de
    §6.2 existe;
  * `allow` + `updatedInput` aprova sem prompt nativo (§6.1);
  * uma decisão do hook **suprime** o `PermissionRequest` que normalmente vem 2s depois. Quando o
    gate se abstém, os dois eventos chegam — e é por isso que a captura é idempotente por hash;
  * o payload traz o plano inteiro e o `planFilePath`: nada de observar `~/.claude/plans`.

Sem arquivo de configuração o gate é **inerte** (sai 0, sem output). Bloquear plano por causa de
um recurso que ninguém instalou seria dano, não segurança.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Optional

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)

# O `reason` é acentuado e o Claude Code lê este stdout como JSON UTF-8. No Windows o console
# padrão é cp1252, e sem isto o `print` morre — perdendo o bloqueio exatamente quando havia algo
# a bloquear. Mesma armadilha já documentada no guardião e no verificador de encerramento.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _tr(pt: str, en: str, **formato) -> str:
    """`i18n.tr` com import tardio: sem o pacote, o bloqueio ainda sai, em `pt`."""
    try:
        from suite_core.i18n import tr
        return tr(pt, en, **formato)
    except Exception:
        return pt.format(**formato) if formato else pt


def _falha_infra(detalhe: str = "") -> str:
    texto = _tr("O serviço de revisão de planos não pôde decidir. A execução permanece bloqueada.",
                "The plan review service could not decide. Execution stays blocked.")
    return f"{texto} ({detalhe})" if detalhe else texto


def _emit(envelope: dict) -> int:
    """Imprime o envelope. Nunca deixa de imprimir por causa de codificação."""
    try:
        print(json.dumps(envelope, ensure_ascii=False))
    except Exception:
        try:
            # Último recurso: só-ASCII. Perde acento, mantém o bloqueio.
            print(json.dumps(envelope, ensure_ascii=True))
        except Exception:
            # Nem isso saiu. Um `deny` mínimo, escrito à mão, sem serialização.
            try:
                sys.stdout.write(
                    '{"hookSpecificOutput":{"hookEventName":"PreToolUse",'
                    '"permissionDecision":"deny","permissionDecisionReason":'
                    '"plan gate failed to serialize its decision"}}\n')
            except Exception:
                pass
    return 0


def _deny(reason: str, *, system_message: str = "") -> int:
    from plan_review import protocol
    return _emit(protocol.to_hook_output(protocol.Decision(
        kind=protocol.DENY, reason=reason, system_message=system_message)))


def _deny_bruto(reason: str) -> int:
    """`deny` sem depender de import nenhum — para quando o próprio pacote não carrega."""
    return _emit({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }, "systemMessage": _tr("Gatekeeper Plan Review indisponível.",
                            "Gatekeeper Plan Review unavailable.")})


def resolve(request, *, store, on_undecided: str = "defer", channel=None,
            panel_available: bool = False, run_panel=None):
    """Decide um pedido já validado. Sem rede e sem LLM neste degrau.

    A ordem das perguntas é a garantia: só um hash **aprovado e conferido como atual** libera.
    Aprovação de outro texto nunca chega aqui como positiva, porque `has_approval` é consultada
    com o hash do plano que está na mesa.
    """
    from plan_review import protocol
    from plan_review.store import StoreError

    try:
        ciclo, revisao, _nova = store.capture(
            session_id=request.session_id, prompt_id=request.prompt_id, cwd=request.cwd,
            plan=request.plan, plan_file_path=request.plan_file_path)
    except StoreError as erro:
        # Ciclo cancelado é o caso principal: você recusou, e reenviar o plano não contorna a
        # recusa — nem pelo prompt nativo.
        return protocol.Decision(kind=protocol.DENY, reason=str(erro))

    atual = revisao.revision_hash
    from plan_review import texts
    texts.keep(request.session_id, atual, revisao.round, request.plan, request.plan_file_path)
    comum = dict(plan=request.plan, plan_file_path=request.plan_file_path,
                 cycle_id=ciclo.cycle_id, revision_id=atual)

    if store.authorizes(ciclo.cycle_id, atual):
        return protocol.Decision(kind=protocol.ALLOW, reason=_tr("Plano aprovado.", "Plan approved."), **comum)

    if store.has_approval(ciclo.cycle_id, atual):
        try:
            store.authorize(ciclo.cycle_id, atual)
        except StoreError as erro:
            return protocol.Decision(kind=protocol.DENY, reason=str(erro), **comum)
        return protocol.Decision(kind=protocol.ALLOW, reason=_tr("Plano aprovado.", "Plan approved."), **comum)

    # Ninguém decidiu ainda. Se existe canal remoto, a pergunta vai para você — e é lá que
    # `Executar`, `Modificar` e `Auto revisar` acontecem. Sem canal, ou sem resposta no prazo, o
    # fluxo manual devolve `defer` e o terminal decide.
    if channel is not None:
        from plan_review.manual import resolve_manual
        return resolve_manual(request, ciclo, revisao, store=store, channel=channel,
                              panel_available=panel_available, run_panel=run_panel)

    if on_undecided == "deny":
        return protocol.Decision(
            kind=protocol.DENY,
            reason=_tr("O plano ainda não foi revisado. A execução permanece bloqueada.",
                       "The plan has not been reviewed yet. Execution stays blocked."),
            additional_context=_tr(
                "Revisão de plano ativa em modo estrito: nenhum plano executa sem decisão "
                "registrada para o hash atual.",
                "Plan review is on in strict mode: no plan runs without a decision recorded "
                "for the current hash."),
            **comum)
    return protocol.Decision(
        kind=protocol.DEFER,
        reason=_tr("Plano aguardando decisão.", "Plan awaiting a decision."), **comum)


def _dual_role(payload: dict) -> str:
    """O papel deste evento com a pergunta aberta nos dois lugares (GATE-20261223-23).

    `hand_over`: o `PreToolUse` deixa a pergunta para o diálogo. `wait`: o `PermissionRequest` espera
    a resposta remota ao lado dele. `off`: `PermissionRequest` sem nada a fazer. `''`: como sempre.
    """
    evento = payload.get("hook_event_name")
    try:
        from suite_core import dual_surface
        if payload.get("agent_id"):
            return "off" if evento == "PermissionRequest" else ""
        if dual_surface.hands_over(payload) and dual_surface.plan_hook_installed():
            return "hand_over"
        if evento == "PermissionRequest":
            return "wait" if dual_surface.waits_here(payload) else "off"
    except Exception:
        return "off" if evento == "PermissionRequest" else ""
    return ""


def _decide_beside_dialog(pedido, payload: dict, configuracao, loja) -> int:
    """Espera a decisão remota com o diálogo aberto. Qualquer falha deixa o terminal decidir."""
    from plan_review import protocol
    from plan_review.manual import build_panel_runner
    from plan_review.telegram import PlanDecisionChannel
    from suite_core import dual_surface, permission_watch

    dual_surface.reap()
    canal = PlanDecisionChannel(timeout_s=dual_surface.WAIT_S)
    if not canal.available():
        return 0
    chamada = permission_watch.begin(pedido.session_id, "ExitPlanMode")
    decidido = False
    try:
        with dual_surface.waiting(pedido.session_id) as espera:
            canal.beside_dialog(espera, dual_surface.LocalAnswer(payload))
            painel = build_panel_runner(configuracao, store=loja, session_id=pedido.session_id)
            decisao = resolve(pedido, store=loja, on_undecided="defer", channel=canal,
                              panel_available=painel is not None, run_panel=painel)
        saida = protocol.to_permission_output(decisao, payload.get("tool_input"))
        decidido = bool(saida)
        return _emit(saida) if saida else 0
    finally:
        permission_watch.finish(chamada, decidido)


def record_native_approval(payload: dict, *, store) -> str:
    """Registra a aprovação que você deu no prompt nativo. Devolve um resumo para telemetria.

    Medido: `PostToolUse|ExitPlanMode` dispara, e o `tool_response` traz
    `['filePath', 'isAgent', 'plan']` — o **plano aprovado**, não o apresentado. A diferença importa
    porque o Claude Code tem um caminho "Approved Plan (edited by user)": se você editou antes de
    aprovar, o hash tem de ser o do texto que você aprovou, não o do que foi proposto.

    `isAgent` é respeitado: aprovação de plano de subagente **não** é sua decisão, e registrá-la como
    sua transformaria uma escolha que não foi feita por você em autorização.
    """
    from plan_review import state_machine
    from plan_review.store import StoreError

    resposta = payload.get("tool_response")
    if not isinstance(resposta, dict):
        return "sem tool_response: nada a registrar"
    if resposta.get("isAgent"):
        return "aprovacao de subagente: nao e sua decisao"
    plano = resposta.get("plan")
    if plano is None:
        return "tool_response sem plano"

    ciclo, revisao, _nova = store.capture(
        session_id=str(payload.get("session_id") or ""),
        prompt_id=str(payload.get("prompt_id") or ""),
        cwd=str(payload.get("cwd") or ""), plan=str(plano),
        plan_file_path=str(resposta.get("filePath") or ""))

    if store.authorizes(ciclo.cycle_id, revisao.revision_hash):
        return "ja autorizado"
    try:
        # O prompt nativo **é** um canal de decisão, então o ciclo passa por `WAITING_USER` antes de
        # `APPROVED`. A tabela exige esse degrau para que "aprovado" sempre diga quem aprovou.
        if ciclo.state != state_machine.WAITING_USER:
            store.set_state(ciclo.cycle_id, state_machine.WAITING_USER)
        store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_EXECUTE",
                            actor="prompt-nativo")
        store.record_approval(ciclo.cycle_id, revisao.revision_hash, kind="USER_NATIVE",
                              actor="prompt-nativo")
        store.authorize(ciclo.cycle_id, revisao.revision_hash)
    except (StoreError, state_machine.InvalidTransition) as erro:
        return f"nao registrado: {type(erro).__name__}: {erro}"
    return f"autorizado {revisao.revision_hash[:12]} rodada {ciclo.round}"


def main(stdin_text=None) -> int:
    # P07: interruptor mestre — dono desligou a suite; o gate fica inerte.
    try:
        from suite_core.kill_switch import suite_disabled
        if suite_disabled():
            return 0
    except Exception:
        pass
    # A configuração vem primeiro e fora do bloco geral: é ela que diz se uma falha deve bloquear
    # ou se o gate deve ser inerte.
    try:
        from plan_review.config import ConfigError, load_config
    except Exception:
        # O pacote não carrega. Sem configuração legível não há como saber se a funcionalidade
        # está instalada, e nesse caso ser inerte é o único comportamento que não causa dano.
        return 0
    try:
        configuracao = load_config()
    except ConfigError as erro:
        return _deny_bruto(_falha_infra(str(erro)))
    except Exception:
        return _deny_bruto(_falha_infra())
    if not configuracao.is_active():
        if configuracao.buttons_only():
            return _so_botoes(configuracao, stdin_text)
        return 0

    loja = None
    try:
        from plan_review import protocol
        from plan_review.store import PlanReviewStore

        bruto = sys.stdin.buffer.read().decode("utf-8", "replace") \
            if stdin_text is None else stdin_text
        payload = json.loads(bruto or "{}")
        if isinstance(payload, dict) and payload.get("hook_event_name") == "PostToolUse":
            # Aqui a ferramenta JÁ executou: não há o que permitir nem negar, só o que registrar.
            # Fail-closed não se aplica — um registrador que derrubasse o turno seria dano puro, e
            # não haveria nada a proteger em troca.
            resumo = "erro"
            try:
                loja = PlanReviewStore()
                resumo = record_native_approval(payload, store=loja)
            except BaseException as erro:  # noqa: BLE001
                resumo = f"falhou: {type(erro).__name__}"
            try:
                from suite_core.telemetry import record_event
                record_event("plan_native_approval", {
                    "sessionId": str(payload.get("session_id") or "")[:12],
                    "outcome": resumo[:120]})
            except Exception:
                pass
            return 0

        papel = _dual_role(payload) if isinstance(payload, dict) else ""
        if papel == "off":
            return 0
        pedido = protocol.build_request(payload)
        loja = PlanReviewStore()
        if papel == "wait":
            try:
                return _decide_beside_dialog(pedido, payload, configuracao, loja)
            except Exception:
                return 0  # o `PreToolUse` já passou por aqui; o diálogo está aberto e decide
        canal = None
        try:
            from plan_review.manual import build_channel, build_panel_runner
            candidato = build_channel(configuracao)
            # `available()` toca a configuração remota, não a rede: sem token nem chat não há
            # canal, e aí o terminal decide.
            canal = candidato if candidato is not None and candidato.available() else None
        except Exception:
            canal = None
        painel = None
        try:
            painel = build_panel_runner(configuracao, store=loja, session_id=pedido.session_id,
                                        time_left=getattr(canal, "remaining", None))
        except Exception:
            painel = None
        sem_decisao = configuracao.on_undecided
        if papel == "hand_over" and canal is not None:
            canal, sem_decisao = None, "defer"
        decisao = resolve(pedido, store=loja, on_undecided=sem_decisao,
                          channel=canal, panel_available=painel is not None,
                          run_panel=painel)
        return _emit(protocol.to_hook_output(decisao,
                                             hook_event_name=pedido.hook_event_name
                                             or "PreToolUse"))
    except BaseException as erro:  # noqa: BLE001 - escapar daqui seria liberar
        return _deny_bruto(_falha_infra(type(erro).__name__))
    finally:
        if loja is not None:
            try:
                loja.close()
            except Exception:
                pass


def _so_botoes(configuracao, stdin_text: Optional[str]) -> int:
    """Revisao desligada: o plano pronto ainda vai ao Telegram com botoes (Rodada 11).

    Diferente do gate ligado, aqui nada e fail-closed: o dono desligou a revisao, entao qualquer
    falha (payload estranho, canal fora, banco ilegivel) devolve o caso ao prompt nativo em vez de
    bloquear. Sem resposta no prazo, `defer` — o terminal decide.
    """
    loja = None
    try:
        from plan_review import protocol
        from plan_review.manual import build_channel, build_panel_runner
        from plan_review.store import PlanReviewStore

        bruto = (sys.stdin.buffer.read().decode("utf-8", "replace")
                 if stdin_text is None else stdin_text)
        payload = json.loads(bruto or "{}")
        if not isinstance(payload, dict) or payload.get("hook_event_name") == "PostToolUse":
            return 0
        papel = _dual_role(payload)
        if papel == "off":
            return 0
        from plan_review.autonomy import panel_authority
        poder = panel_authority(str(payload.get("session_id") or ""), cwd=str(payload.get("cwd") or ""))
        if poder.autonomous and poder.floor == "open":
            return 0  # autonomo total: o gatekeeper libera o dialogo; nao ha o que perguntar
        canal = build_channel(configuracao)
        if canal is None or not canal.available():
            return 0
        pedido = protocol.build_request(payload)
        loja = PlanReviewStore()
        if papel == "wait":
            return _decide_beside_dialog(pedido, payload, configuracao, loja)
        if papel == "hand_over":
            decisao = resolve(pedido, store=loja, on_undecided="defer")
            return _emit(protocol.to_hook_output(decisao))
        painel = build_panel_runner(configuracao, store=loja, session_id=pedido.session_id,
                                    time_left=getattr(canal, "remaining", None))
        decisao = resolve(pedido, store=loja, on_undecided="defer", channel=canal,
                          panel_available=painel is not None, run_panel=painel)
        if decisao.kind == protocol.PENDING:
            return 0
        if canal.delivered:
            _marca_card_enviado(pedido)
        return _emit(protocol.to_hook_output(decisao,
                                             hook_event_name=pedido.hook_event_name
                                             or "PreToolUse"))
    except BaseException as erro:  # noqa: BLE001 - revisao desligada nunca bloqueia
        try:
            sys.stderr.write(f"plan_gate: botoes indisponiveis ({type(erro).__name__})" + chr(10))
        except Exception:
            pass
        return 0
    finally:
        if loja is not None:
            try:
                loja.close()
            except Exception:
                pass


def _marca_card_enviado(pedido) -> None:
    """Avisa o gatekeeper que o card com botoes ja saiu, para ele nao mandar o aviso solto."""
    try:
        from suite_core.plan_notice import mark_buttons_sent
        mark_buttons_sent(pedido.session_id, pedido.plan)
    except Exception:
        pass


if __name__ == "__main__":
    # Sempre 0: `exit 1` libera a ferramenta, medido. A decisão está no stdout.
    raise SystemExit(main())
