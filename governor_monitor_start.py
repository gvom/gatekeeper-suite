#!/usr/bin/env python3
"""SessionStart hook that launches the Governor daemon and injects the suite's standing instruction.

The instruction rides along here instead of in a hook of its own because SessionStart already pays
for one process launch and the payload is a single string. The two jobs stay independent: a daemon
that fails to spawn must not cost the instruction, and vice versa, so each has its own guard.
"""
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


def _payload() -> dict:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _policy_warning(cwd: str) -> str:
    """Aviso ao dono de que a política do projeto está ilegível; vazio quando está tudo certo."""
    try:
        from suite_core.i18n import tr
        from suite_core.session_mode import resolve
        caminho = resolve("", cwd or None).unreadable_policy
        return caminho and tr(
            "Gatekeeper: não consegui ler a política do projeto em {p}. As sessões daqui ficam em Manual até o arquivo "
            "ser corrigido.",
            "Gatekeeper: could not read the project policy at {p}. Sessions here stay in Manual until the file is fixed.",
            p=caminho)
    except Exception:
        return ""


def _linked_context(session_id: str) -> str:
    """Pares, papéis e pedidos abertos desta sessão; vazio sem vínculo."""
    try:
        from suite_core.link_context import session_start
        return session_start(session_id)
    except Exception:
        return ""


def main() -> int:
    # P07: interruptor mestre — dono desligou a suite; nem o daemon sobe.
    try:
        from suite_core.kill_switch import suite_disabled
        if suite_disabled():
            return 0
    except Exception:
        pass
    try:
        from governor.monitor import spawn_detached
        spawn_detached()
    except Exception:
        pass

    # Retrato do ambiente ANTES de qualquer coisa: e o que permite uma configuracao gravada depois
    # valer na proxima chamada de ferramenta, sem reiniciar a sessao. O Claude Code exporta o bloco
    # `env` do `settings.json` para os hooks no inicio; sem registrar isso, aquele valor era
    # confundido com um export de shell e vencia o arquivo para sempre.
    try:
        from suite_core.config_registry import SETTINGS
        from suite_core.env_snapshot import record
        record(SETTINGS.keys())
    except Exception:
        # Sem retrato a precedencia volta a ser a antiga, que e o lado conservador. Nao vale
        # arriscar o daemon nem a instrucao por causa disto.
        pass

    try:
        from suite_core.hook_input import unattended
        if unattended():
            return 0  # a instrucao fala com o agente do dono
        from suite_core.instructions import session_context
        entrada = _payload()
        sessao = str(entrada.get("session_id") or "")
        contexto = "\n\n".join(t for t in (session_context(sessao), _linked_context(sessao)) if t)
        # `ensure_ascii=True`: este stdout é lido como JSON e o console do Windows é cp1252. O texto
        # da instrução é ASCII de propósito, mas escapar é o que garante que continue saindo caso
        # alguém acrescente um acento depois.
        saida = {"hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": contexto,
        }}
        aviso = _policy_warning(str(entrada.get("cwd") or ""))
        if aviso:
            saida["systemMessage"] = aviso
        print(json.dumps(saida, ensure_ascii=True))
    except Exception:
        # Sessão segue normalmente sem a instrução. Falhar aqui não pode custar o daemon nem o turno.
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
