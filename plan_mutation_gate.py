#!/usr/bin/env python3
"""Hook `PreToolUse`: bloqueia mutação enquanto a revisão do plano está pendente.

Roda antes do classificador geral e só consulta estado — sem LLM, sem rede. É o hook mais
frequente da suite depois da barreira do governor, então o caminho comum (nenhum ciclo de revisão)
tem de sair barato: leitura de um arquivo de configuração e, quando a funcionalidade está ativa,
uma consulta ao banco.

Mesma disciplina do `plan_gate.py`, pela mesma medição: **hook que quebra libera a ferramenta.**
Sai sempre com 0, imprime `deny` explicitamente em qualquer falha, e tem fallback só-ASCII.

Atua nos dois modos. Antes era só no estrito, porque no modo `defer` um ciclo vivo sem aprovação
registrada podia significar "eu me abstive e você aprovou no prompt nativo" — e bloquear aí travaria
a sessão depois de uma aprovação legítima. Isso deixou de valer quando o registrador de aprovação
nativa entrou: medido, o `PostToolUse|ExitPlanMode` dispara e traz o plano aprovado, então a sua
aprovação no terminal passa a ficar gravada e o ciclo chega a `EXECUTION_AUTHORIZED`.

Consequência que fica declarada: se o registrador falhar, o ciclo continua vivo e a escrita fica
bloqueada depois de uma aprovação sua. É a direção fail-closed, o motivo aparece na negativa, e a
saída é desligar a funcionalidade — mas é um bloqueio possível por falha de registro, não só por
falta de decisão.
"""
from __future__ import annotations

import json
import os
import sys

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_FALHA = ("A revisao de plano nao pode confirmar o estado do ciclo. A alteracao permanece "
          "bloqueada.")


def _emit(envelope: dict) -> int:
    try:
        print(json.dumps(envelope, ensure_ascii=False))
    except Exception:
        try:
            print(json.dumps(envelope, ensure_ascii=True))
        except Exception:
            try:
                sys.stdout.write(
                    '{"hookSpecificOutput":{"hookEventName":"PreToolUse",'
                    '"permissionDecision":"deny","permissionDecisionReason":'
                    '"plan mutation gate failed to serialize its decision"}}\n')
            except Exception:
                pass
    return 0


def _deny(reason: str) -> int:
    return _emit({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }})


def main(stdin_text=None) -> int:
    # P07: interruptor mestre — dono desligou a suite; o gate fica inerte.
    try:
        from suite_core.kill_switch import suite_disabled
        if suite_disabled():
            return 0
    except Exception:
        pass
    try:
        from plan_review.config import ConfigError, load_config
    except Exception:
        # Pacote ausente: a funcionalidade não está instalada e este hook não opina.
        return 0
    try:
        configuracao = load_config()
    except ConfigError:
        # Configuração presente e quebrada. Só bloqueia se o modo estrito for o contrato — e o
        # modo é justamente o que não consigo ler. Aqui a escolha é conservadora: bloquear.
        return _deny(_FALHA)
    except Exception:
        return _deny(_FALHA)
    if not configuracao.is_active():
        return 0

    loja = None
    try:
        from plan_review.mutation import block_reason, is_mutating
        from plan_review.store import PlanReviewStore

        bruto = sys.stdin.buffer.read().decode("utf-8", "replace") \
            if stdin_text is None else stdin_text
        payload = json.loads(bruto or "{}")
        if not isinstance(payload, dict):
            return _deny(_FALHA)
        if not is_mutating(payload.get("tool_name"), configuracao.mutable_mcp_tools):
            # Ferramenta de leitura. O matcher já filtra, mas um matcher mal registrado não pode
            # transformar este hook em bloqueador universal.
            return 0
        loja = PlanReviewStore()
        motivo = block_reason(payload, store=loja, config=configuracao)
        return 0 if motivo is None else _deny(motivo)
    except BaseException:  # noqa: BLE001 - escapar daqui seria liberar
        return _deny(_FALHA)
    finally:
        if loja is not None:
            try:
                loja.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
