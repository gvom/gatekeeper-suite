#!/usr/bin/env python3
"""Hook `PreToolUse|ExitPlanMode`: nenhum plano sai do plan mode sem decisão válida.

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

_FALHA_INFRA = ("O servico de revisao de planos nao pode decidir. A execucao permanece "
                "bloqueada.")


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
    }, "systemMessage": "Gatekeeper Plan Review indisponivel."})


def resolve(request, *, store, on_undecided: str = "defer", channel=None,
            panel_available: bool = False, run_panel=None):
    """Decide um pedido já validado. Sem rede e sem LLM neste degrau.

    A ordem das perguntas é a garantia: só um hash **aprovado e conferido como atual** libera.
    Aprovação de outro texto nunca chega aqui como positiva, porque `has_approval` é consultada
    com o hash do plano que está na mesa.
    """
    from plan_review import protocol
    from plan_review.normalize import revision_hash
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
    comum = dict(plan=request.plan, plan_file_path=request.plan_file_path,
                 cycle_id=ciclo.cycle_id, revision_id=atual)

    if store.authorizes(ciclo.cycle_id, atual):
        return protocol.Decision(kind=protocol.ALLOW, reason="Plano aprovado.", **comum)

    if store.has_approval(ciclo.cycle_id, atual):
        try:
            store.authorize(ciclo.cycle_id, atual)
        except StoreError as erro:
            return protocol.Decision(kind=protocol.DENY, reason=str(erro), **comum)
        return protocol.Decision(kind=protocol.ALLOW, reason="Plano aprovado.", **comum)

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
            reason="O plano ainda nao foi revisado. A execucao permanece bloqueada.",
            additional_context=(
                "Revisao de plano ativa em modo estrito: nenhum plano executa sem decisao "
                "registrada para o hash atual."),
            **comum)
    return protocol.Decision(kind=protocol.DEFER, reason="Plano aguardando decisao.", **comum)


def main(stdin_text=None) -> int:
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
        return _deny_bruto(f"{_FALHA_INFRA} ({erro})")
    except Exception:
        return _deny_bruto(_FALHA_INFRA)
    if not configuracao.is_active():
        return 0

    loja = None
    try:
        from plan_review import protocol
        from plan_review.store import PlanReviewStore

        bruto = sys.stdin.buffer.read().decode("utf-8", "replace") \
            if stdin_text is None else stdin_text
        payload = json.loads(bruto or "{}")
        pedido = protocol.build_request(payload)
        loja = PlanReviewStore()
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
            painel = build_panel_runner(configuracao, store=loja,
                                        session_id=pedido.session_id)
        except Exception:
            painel = None
        decisao = resolve(pedido, store=loja, on_undecided=configuracao.on_undecided,
                          channel=canal, panel_available=painel is not None,
                          run_panel=painel)
        return _emit(protocol.to_hook_output(decisao,
                                             hook_event_name=pedido.hook_event_name
                                             or "PreToolUse"))
    except BaseException as erro:  # noqa: BLE001 - escapar daqui seria liberar
        return _deny_bruto(f"{_FALHA_INFRA} ({type(erro).__name__})")
    finally:
        if loja is not None:
            try:
                loja.close()
            except Exception:
                pass


if __name__ == "__main__":
    # Sempre 0: `exit 1` libera a ferramenta, medido. A decisão está no stdout.
    raise SystemExit(main())
