#!/usr/bin/env python3
"""Hook `PostToolUse|ExitPlanMode`: abre o manifesto da execução na aprovação do plano.

Registrador, não porteiro. A ferramenta já executou quando este hook roda: não há o que permitir nem
negar, e por isso a disciplina é o oposto da dos gates — aqui **nada pode derrubar o turno**. Um
registrador que quebrasse a sessão seria dano puro, sem nada protegido em troca.

Que o plano foi aprovado vem do próprio evento: `PostToolUse` só dispara depois de a ferramenta
executar, e `ExitPlanMode` recusado não executa. Não há aprovação a inferir.

Tambem atende `UserPromptSubmit`: um pedido em lista abre um controle dos itens, e o agente recebe os
ids para registrar cada um (GATE-20261223-14).

Na aprovacao, sai sempre 0, sem output. `PostToolUse` aceita `additionalContext`, mas encher o contexto do modelo
com "abri um manifesto" a cada plano seria ruído — o registro fica na telemetria.
"""
from __future__ import annotations

import json
import os
import sys

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)


def main(stdin_text=None) -> int:
    # P07: interruptor mestre — dono desligou a suite; passthrough imediato.
    try:
        from suite_core.kill_switch import suite_disabled
        from suite_core.hook_input import unattended
        if suite_disabled() or unattended():
            return 0
    except Exception:
        pass
    resumo = "erro"
    sessao = ""
    try:
        bruto = sys.stdin.buffer.read().decode("utf-8", "replace") \
            if stdin_text is None else stdin_text
        payload = json.loads(bruto or "{}")
        sessao = str(payload.get("session_id") or "") if isinstance(payload, dict) else ""

        if isinstance(payload, dict) and payload.get("hook_event_name") == "UserPromptSubmit":
            from suite_core.manifest_bootstrap import on_prompt
            from suite_core.link_context import if_changed
            contexto = "\n\n".join(t for t in (on_prompt(payload), if_changed(sessao)) if t)
            if contexto:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                         "additionalContext": contexto}}))
            return 0
        from suite_core.manifest_bootstrap import bootstrap
        resumo = bootstrap(payload)
    except BaseException as erro:  # noqa: BLE001 - nada aqui pode escapar e derrubar o turno
        resumo = f"falhou: {type(erro).__name__}"

    try:
        from suite_core.telemetry import record_event
        record_event("manifest_bootstrap", {"sessionId": sessao[:12], "outcome": resumo[:160]})
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
