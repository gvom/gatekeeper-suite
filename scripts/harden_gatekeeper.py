#!/usr/bin/env python3
"""Idempotently harden the monolithic Gatekeeper runtime during installation.

The source project can keep a single-file hook for portability while installed copies
receive operational capabilities shared with the rest of the suite:
- no package installation from a hook;
- canonical ``CLAUDE_CONFIG_DIR`` paths;
- secrets loaded from a permission-restricted store;
- per-project floor overrides;
- per-backend circuit breakers;
- correct treatment of mutating Git commands.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

MARKER = "# gatekeeper-suite runtime hardening v7"


def _replace_once(source: str, old: str, new: str, description: str) -> str:
    if old not in source:
        raise RuntimeError(f"could not locate Gatekeeper {description}")
    return source.replace(old, new, 1)


def _replace_once_re(source: str, pattern: str, repl: str, description: str) -> str:
    """Como ``_replace_once``, mas por regex — para âncoras que carregam um valor volátil.

    ``_replace_once`` é literal, então uma âncora que embuta versão quebra a instalação a cada
    bump. Use ``\\g<0>`` em ``repl`` para reemitir o texto casado.
    """
    updated, count = re.subn(pattern, repl, source, count=1)
    if count != 1:
        raise RuntimeError(f"could not locate Gatekeeper {description}")
    return updated


def _replace_once_after(source: str, anchor: str, old: str, new: str, description: str) -> str:
    """Replace the first ``old`` that follows ``anchor``.

    Required where identically indented code exists earlier in the file: a plain
    first-occurrence replace would patch the wrong site and fail only at runtime.
    """
    index = source.find(anchor)
    if index < 0:
        raise RuntimeError(f"could not locate Gatekeeper {description} anchor")
    return source[:index] + _replace_once(source[index:], old, new, description)


def harden_text(source: str) -> str:
    if MARKER in source:
        return source
    # Permit upgrading a copy previously transformed by the v2 overlay.
    for _old_marker in (
        "# gatekeeper-suite runtime hardening v2\n",
        "# gatekeeper-suite runtime hardening v3\n",
        "# gatekeeper-suite runtime hardening v4\n",
        "# gatekeeper-suite runtime hardening v5\n",
    ):
        source = source.replace(_old_marker, "")

    ensure_pattern = re.compile(
        r"def _ensure_httpx\(\):\n.*?\nhttpx, HAS_HTTPX = _ensure_httpx\(\)",
        re.DOTALL,
    )
    replacement = '''def _ensure_httpx():
    """Import httpx if installed; never invoke pip from a Claude Code hook."""
    try:
        import httpx as _h
        return _h, True
    except ImportError:
        return None, False

httpx, HAS_HTTPX = _ensure_httpx()'''
    updated, count = ensure_pattern.subn(replacement, source, count=1)
    if count != 1:
        raise RuntimeError("could not locate Gatekeeper _ensure_httpx block")

    # Regex em vez de literal: a âncora antiga embutia "8.2" e qualquer bump de versão
    # levantava RuntimeError em toda instalação.
    path_anchor = r'HOOK_VERSION\s*=\s*"[^"]+"'
    # MARKER interpolado: duplicar o literal aqui fez o bump de versão quebrar o
    # curto-circuito de idempotência (`MARKER in source`).
    # `_gatekeeper_config_dir` / `_gatekeeper_path` sao definidos no PROPRIO gatekeeper.py.
    # Antes eram injetados aqui, junto com a reescrita de oito literais `~/.claude/...`, o que
    # deixava o fonte do repo escrevendo no diretorio do usuario mesmo com CLAUDE_CONFIG_DIR
    # apontando para outro lugar: so a copia instalada resolvia certo. Definir de novo aqui
    # duplicaria as funcoes; a injecao ficou restrita ao carregamento de segredos, que depende
    # de `suite_core` e por isso nao pode viver no fonte do hook.
    helper = f'''{MARKER}

# Load secrets kept outside settings.json before module-level configuration is read.
try:
    from suite_core.secrets import load_secrets_into_environ as _gk_load_secrets
    _gk_load_secrets()
except Exception:
    pass

'''
    updated = _replace_once_re(updated, path_anchor, helper + r"\g<0>", "configuration anchor")

    # Verificacao fail-loud no lugar das oito substituicoes cegas. Um `str.replace` que nao
    # encontra o literal nao reclama, entao um caminho novo adicionado ao gatekeeper.py sem
    # passar por `_gatekeeper_path` seria instalado com `~/.claude` fixo e ninguem saberia.
    # `gatekeeper_cb.json` saiu da lista com o contador agregado: quem resolve o caminho agora
    # e `suite_core.backend_health.default_path`, por `config_base_dir`.
    for _state_file in ("gatekeeper.log", "gatekeeper_session.json", "gatekeeper_cache.json",
                        "gatekeeper_remote_asks.json", "gatekeeper_failopen.json",
                        "gatekeeper_http_cache.json", "gatekeeper_secret.key"):
        if f'_gatekeeper_path("{_state_file}")' not in updated:
            raise RuntimeError(
                f"gatekeeper.py nao resolve {_state_file} por _gatekeeper_path; "
                "o estado do guardiao ignoraria CLAUDE_CONFIG_DIR"
            )
    if 'os.path.expanduser("~/.claude/' in updated:
        raise RuntimeError(
            "gatekeeper.py ainda tem caminho literal ~/.claude; use _gatekeeper_path"
        )

    # Provider responses can contain code/context. Keep raw payload logging opt-in and
    # disabled by default; normal logs only record provider/transport metadata.
    payload_replacements = {
        'log(f"Ollama raw (stream): {body[:200]}")': 'log("[LLM] ollama stream response received")',
        'log(f"Ollama raw (dict): {str(content_raw)[:200]}")': 'log("[LLM] ollama structured response received")',
        'log(f"Ollama raw: {str(content_raw)[:200]}")': 'log("[LLM] ollama response received")',
        'log(f"OpenAI-compat raw (stream): {body[:200]}")': 'log("[LLM] openai-compatible stream response received")',
        'log(f"OpenAI-compat raw: {text[:200]}")': 'log("[LLM] openai-compatible response received")',
        'log(f"Anthropic raw (stream): {body[:200]}")': 'log("[LLM] anthropic stream response received")',
        'log(f"Anthropic raw: {text[:200]}")': 'log("[LLM] anthropic response received")',
    }
    for _raw_log, _safe_log in payload_replacements.items():
        updated = updated.replace(_raw_log, _safe_log)

    # `git add` changes the index; it may be permitted by policy, but is not read-only.
    updated = re.sub(
        r'(GIT_READ_ONLY\s*=\s*\{.*?)(\n\s*"add",)(.*?\n\})',
        r'\1\3', updated, count=1, flags=re.DOTALL,
    )

    # The agent must not silently weaken a repository policy file. Anchored on the
    # sensitive-state pattern list; a silent skip here would leave the policy file
    # writable, so this must fail loudly when the anchor drifts.
    sensitive_anchor = "    re.compile(r'(?:gatekeeper|qwen_guardian)_(?:session|secret|failopen|cache|http_cache|cb|remote_asks)', re.IGNORECASE),"
    updated = _replace_once(
        updated,
        sensitive_anchor,
        "    re.compile(r'(?:^|/)\\.gatekeeper-suite\\.json$', re.IGNORECASE),\n" + sensitive_anchor,
        "sensitive state pattern list",
    )

    # Serialize Telegram getUpdates cycles across concurrent Claude sessions.
    cli_marker = "# ─── CLI (toggle mid-sessao, sem stdin)"
    remote_wrapper = r'''_gatekeeper_remote_ask_impl = remote_ask

def remote_ask(*args, **kwargs):
    # O lease serializa quem PESCA o Telegram. So o modo legado pesca: no hibrido o unico poller e
    # o broker, e tomar `telegram-poll` aqui bloquearia o proximo pedido por nada — pior, faria a
    # permissao esperar um lease que ninguem vai soltar por um motivo que nao existe naquele modo.
    # A pergunta e feita a capacidade, nao ao enum: e o que permite remover um modo sem cacar `if`.
    try:
        from suite_core.remote import polls_directly as _polls
        _quer_lease = _polls()
    except Exception:
        _quer_lease = True      # sem o pacote o modo e legado, que pesca
    if not _quer_lease:
        return _gatekeeper_remote_ask_impl(*args, **kwargs)
    try:
        from suite_core.locks import FileLease
        _timeout = max(1, int(globals().get("REMOTE_TIMEOUT", 60)))
        _lease = FileLease("telegram-poll", stale_after=max(120.0, _timeout + 60.0))
        if not _lease.acquire(timeout=min(5.0, max(1.0, _timeout / 4.0))):
            return "ask", "[REMOTE] outra solicitacao remota esta em andamento; confirmacao local necessaria"
    except Exception:
        _lease = None
    try:
        return _gatekeeper_remote_ask_impl(*args, **kwargs)
    finally:
        if _lease is not None:
            try:
                _lease.release()
            except Exception:
                pass

'''
    # Idempotência: só injeta uma vez. A âncora, porém, é obrigatória — sem ela o wrapper
    # que serializa o polling do Telegram desapareceria em silêncio.
    if "_gatekeeper_remote_ask_impl" not in updated:
        updated = _replace_once(updated, cli_marker, remote_wrapper + cli_marker, "CLI marker")

    # Enrich the in-chat status with the same health model used by doctor/status.
    status_pattern = re.compile(
        r'(def _status_report\(.*?)(    return "\\n"\.join\(lines\))',
        re.DOTALL,
    )
    status_code = (
        r'\1    try:\n'
        r'        from suite_core.health import build_health_report as _gk_build_health\n'
        r'        _health = _gk_build_health()\n'
        r'        for _key in ("governor_daemon", "governor_state", "fail_open", "circuit_breaker", "recovery"):\n'
        r'            _item = _health.item(_key)\n'
        r'            if _item is not None:\n'
        r'                lines.append(f"  {_key}: {_item.summary}")\n'
        r'    except Exception:\n'
        r'        pass\n'
        r'\2'
    )
    updated, status_count = status_pattern.subn(status_code, updated, count=1)
    if status_count != 1:
        raise RuntimeError("could not locate Gatekeeper _status_report")

    # Project context becomes available to the floor resolver without changing hook schemas.
    # Anchored on the payload read; a silent skip here leaves the readers injected without the
    # setter, and the project policy then resolves from the process cwd instead of the call's.
    event_line = '        event = json.loads(raw.decode("utf-8", errors="replace"))'
    # A idempotencia testa a ATRIBUICAO, nao o nome da variavel. Testar o nome fazia o
    # guardiao pular a injecao em silencio no momento em que o proprio gatekeeper.py passou a
    # LER `GATEKEEPER_PROJECT_CWD` — e sem o setter a politica de projeto resolveria pelo cwd
    # do processo em vez do cwd do hook.
    if 'os.environ["GATEKEEPER_PROJECT_CWD"]' not in updated:
        updated = _replace_once(
            updated,
            event_line,
            event_line + '\n        if isinstance(event, dict) and event.get("cwd"):\n            os.environ["GATEKEEPER_PROJECT_CWD"] = str(event.get("cwd"))',
            "hook payload read",
        )

    # Explicit, protected project policy may opt into or out of autonomy.
    autonomous_line = "    if not session_id:\n        return False"
    autonomous_injection = """    try:
        from suite_core.project_policy import load_project_policy as _gk_load_project_policy
        _project_policy = _gk_load_project_policy(os.getenv("GATEKEEPER_PROJECT_CWD"))
    except Exception:
        _project_policy = None
    if _project_policy is not None and _project_policy.autonomous is not None:
        return bool(_project_policy.autonomous)
    if not session_id:
        return False"""
    updated = _replace_once(updated, autonomous_line, autonomous_injection, "_is_autonomous session guard")

    # The closest .gatekeeper-suite.json may override the default/session floor.
    floor_line = '    val = data.get("auto_floor") if isinstance(data, dict) else None'
    floor_injection = """    try:
        from suite_core.project_policy import project_floor as _gk_project_floor
        _project_floor = _gk_project_floor(os.getenv("GATEKEEPER_PROJECT_CWD"))
    except Exception:
        _project_floor = None
    val = data.get("auto_floor") if isinstance(data, dict) else None
    if _project_floor:
        val = _project_floor"""
    updated = _replace_once(updated, floor_line, floor_injection, "_auto_floor implementation")

    # Use a circuit breaker per backend rather than disabling the entire provider chain.
    # O breaker POR BACKEND e a captura de telemetria vivem no PROPRIO gatekeeper.py desde
    # esta versao. Eram injetados aqui por substituicao literal de seis ancoras dentro do laco
    # da cadeia, e `_replace_once` levanta quando a ancora falta: qualquer edicao no laco
    # abortava `install.py` DEPOIS de copiar o arquivo. Duas dessas ancoras nem eram fail-loud
    # — casavam substring e, com `query_llm` convertido, patcheariam silenciosamente o
    # `_resolver_llm_call`. Verificacao fail-loud no lugar delas:
    for _needed, _why in (
        ("def _backend_circuit_is_open(", "cooldown por backend"),
        ("_backend_circuit_failure(backend)", "registro de falha por backend na cadeia"),
        ('globals()["_GATEKEEPER_LAST_BACKEND"]', "telemetria de backend"),
    ):
        if _needed not in updated:
            raise RuntimeError(
                f"gatekeeper.py nao contem {_needed!r} ({_why}); a cadeia voltaria ao "
                "circuit breaker global, em que a falha de um backend derruba os outros"
            )

    telemetry_anchor = "    try:\n        record_decision(event, decision)\n"
    telemetry_code = """    try:
        from suite_core.telemetry import record_event as _gk_record_event
        _gk_record_event("gatekeeper_decision", {
            "decision": decision,
            "event": hook_event,
            "tool": _tn if "_tn" in locals() else tool_name,
            "risk": tier if "tier" in locals() else None,
            "floor": _auto_floor(event.get("session_id", "")),
            "backend": globals().get("_GATEKEEPER_LAST_BACKEND") or (reason.split("]", 1)[0].lstrip("[") if str(reason).startswith("[") else None),
            "latencyMs": globals().get("_GATEKEEPER_LAST_BACKEND_LATENCY_MS"),
        })
    except Exception:
        pass

    try:
        record_decision(event, decision)
"""
    updated = _replace_once(updated, telemetry_anchor, telemetry_code, "decision telemetry anchor")
    return updated


def harden_file(path: Path) -> bool:
    source = path.read_text(encoding="utf-8")
    updated = harden_text(source)
    if updated == source:
        return False
    path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    changed = harden_file(args.path)
    print("hardened" if changed else "already hardened")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
