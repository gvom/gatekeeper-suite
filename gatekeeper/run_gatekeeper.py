"""Lançador fino do gatekeeper (Rodada 11, Fase 8).

Rodar `gatekeeper.py` direto como script recompila os ~500KB a cada processo de hook (430-730ms
medidos): `__main__` nunca reaproveita `.pyc`. Importado como módulo, ele usa o `__pycache__`.

Antes do import pesado, quatro atalhos saem sem fazer nada, com a mesma regra do gatekeeper:
- `GATEKEEPER_INSIDE=1` (filho headless do próprio guardião);
- UserPromptSubmit que não é comando `gk` (mesma regex de `_PROMPT_CMD_RE`) nem tem aval a pedir;
- PreToolUse de PowerShell, MCP ou agente fora da regra de produção (é só ela que olha esses eventos);
- PostToolUse sem fechamento remoto e sem live na sessão (os dois únicos trabalhos dele).

Qualquer dúvida ou erro cai no gatekeeper completo: o atalho só existe para economizar.
"""
import io
import json
import os
import re
import sys

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

# Espelho de `gatekeeper._PROMPT_CMD_RE` (contrato conferido em teste).
PROMPT_CMD_RE = re.compile(
    r'^\s*/?gk(?:\s+(auto|status|floor|policy|help|\?|--help|live)(?:\s+\S+)*)?\s*$', re.IGNORECASE)


def _post_tool_use_has_work(event: dict) -> bool:
    sid = str(event.get("session_id") or "")
    try:
        from suite_core import live_mirror
        if live_mirror.session_enabled(sid) if sid else live_mirror.default_enabled():
            return True
    except Exception:
        return True
    if os.getenv("GATEKEEPER_REMOTE", "").lower() != "telegram":
        return False
    try:
        from suite_core.remote import closes_remote_message_on_local
        return bool(closes_remote_message_on_local())
    except Exception:
        return True


def _policy_has_request(event: dict) -> bool:
    """A política do projeto espera o aval do dono, e ele ainda não foi avisado."""
    try:
        from suite_core import kill_switch, project_policy
        cwd = str(event.get("cwd") or "")
        if kill_switch.suite_disabled() or project_policy.find_policy(cwd) is None:
            return False
        from suite_core import policy_consent
        return policy_consent.to_ask(str(event.get("session_id") or ""), cwd) is not None
    except Exception:
        return True


def fast_exit(event: dict) -> bool:
    """True quando o gatekeeper completo não teria nada a fazer com este evento."""
    nome = event.get("hook_event_name")
    if nome == "UserPromptSubmit":
        # Mesmas chaves de `gatekeeper._handle_prompt_command`.
        prompt = event.get("prompt") or event.get("user_prompt") or event.get("prompt_text") or ""
        return isinstance(prompt, str) and not PROMPT_CMD_RE.match(prompt) and not _policy_has_request(event)
    if nome == "PostToolUse":
        return not _post_tool_use_has_work(event)
    ferramenta = str(event.get("tool_name") or "")
    entrada = event.get("tool_input")
    if ferramenta in ("CronCreate", "ScheduleWakeup") and isinstance(entrada, dict) and PROMPT_CMD_RE.match(
            str(entrada.get("prompt") or "")):
        return False  # comando do dono agendado pelo agente: o gatekeeper nega
    if nome == "PreToolUse" and ferramenta not in ("Bash", "Monitor", "AskUserQuestion", "ExitPlanMode"):
        try:
            from suite_core import kill_switch, production_guard
            if not production_guard.only_this_rule(ferramenta):
                return False
            return kill_switch.suite_disabled() or production_guard.decide(event).action == production_guard.GO
        except Exception:
            return False
    return False


def _ask_after_failure(event, error: Exception) -> None:
    """O gatekeeper não carregou. Sair com erro liberaria a ação sem análise: pergunta no terminal."""
    nome = type(error).__name__
    motivo = (f"Gatekeeper nao carregou ({nome}); rode `gatekeeper-suite doctor`. / "
              f"Gatekeeper failed to load ({nome}); run `gatekeeper-suite doctor`.")
    print(f"[gatekeeper] {motivo}", file=sys.stderr)
    if isinstance(event, dict) and event.get("hook_event_name") == "PreToolUse":
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "ask",
            "permissionDecisionReason": motivo}}))


def main() -> None:
    if os.getenv("GATEKEEPER_INSIDE") == "1":
        sys.exit(0)
    if len(sys.argv) > 1:
        import gatekeeper
        gatekeeper.main()
        return
    bruto = sys.stdin.buffer.read()
    evento = None
    try:
        evento = json.loads(bruto.decode("utf-8", errors="replace"))
        if isinstance(evento, dict) and fast_exit(evento):
            sys.exit(0)
    except (ValueError, UnicodeError):
        pass
    # O gatekeeper lê `sys.stdin.buffer`: devolve o payload já lido.
    sys.stdin = io.TextIOWrapper(io.BytesIO(bruto), encoding="utf-8")
    try:
        import gatekeeper
    except Exception as erro:
        _ask_after_failure(evento, erro)
        return
    gatekeeper.main()


if __name__ == "__main__":
    main()
