#!/usr/bin/env python3
"""Universal PreToolUse barrier with concurrent recovery records."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Callable, Optional

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)


def _git(cwd: str, *args: str) -> Optional[str]:
    try:
        result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=5, text=True,
                                creationflags=0x08000000 if os.name == "nt" else 0)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _repo_info(cwd: Optional[str]) -> dict:
    cwd = os.fspath(cwd) if cwd is not None else None
    if not cwd or not os.path.isdir(cwd):
        return {"path": cwd, "branch": None, "commit": None, "dirty": None}
    status = _git(cwd, "status", "--porcelain")
    return {
        "path": cwd,
        "branch": _git(cwd, "rev-parse", "--abbrev-ref", "HEAD"),
        "commit": _git(cwd, "rev-parse", "HEAD"),
        "dirty": bool(status) if status is not None else None,
    }


def _write_legacy_checkpoint(config, record, data: dict, tool_name: str) -> None:
    """Maintain the historical checkpoint.json as a latest-record compatibility mirror."""
    if record is None:
        return
    try:
        from suite_core.paths import atomic_write_json
        payload = {
            "recordId": record.record_id,
            "sessionId": record.session_id,
            "transcriptPath": record.transcript_path,
            "pausedAt": record.paused_at,
            "pauseReason": record.pause_reason,
            "status": record.status,
            "repository": record.repository or {},
            "blockedExecutions": [{"tool": tool_name, "status": record.status}],
        }
        atomic_write_json(config.checkpoint_path, payload, mode=0o600)
    except Exception:
        pass


def write_checkpoint(config, data: dict, tool_name: str) -> None:
    """Backward-compatible checkpoint API backed by the concurrent journal."""
    _create_recovery(data, tool_name, config=config)


def _record_start(config, session_id=None) -> None:
    try:
        from governor.inflight import InflightTracker
        InflightTracker(config).record_start(str(session_id or ""))
    except Exception:
        pass


def _reuse_recovery(journal, session_id):
    """Registro aberto da mesma sessao, reaberto como `waiting` (Rodada 11).

    Sem isto, cada chamada presa criava um registro novo, e no reset cada um virava uma mensagem.
    """
    if not session_id:
        return None
    abertos = [r for r in journal.list({"waiting", "abandoned"}) if r.session_id == session_id]
    if not abertos:
        return None
    ultimo = abertos[-1]
    if ultimo.status != "waiting":
        ultimo = journal.update(ultimo.record_id, "waiting") or ultimo
    return ultimo


def _create_recovery(data: dict, tool: str, config=None):
    try:
        from suite_core.recovery_journal import RecoveryJournal
        journal = RecoveryJournal()
        record = _reuse_recovery(journal, data.get("session_id")) or journal.create(
            session_id=data.get("session_id"),
            transcript_path=data.get("transcript_path"),
            tool=tool,
            repository=_repo_info(data.get("cwd")),
        )
        if config is not None:
            _write_legacy_checkpoint(config, record, data, tool)
        return record
    except Exception:
        return None


def run(data: dict, *, env: Optional[dict] = None, store=None, config=None, recovery=None, sleep_fn: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> int:
    env = os.environ if env is None else env
    if env.get("GATEKEEPER_INSIDE") == "1":
        return 0
    try:
        if config is None or store is None:
            from governor.config import load_config
            from governor.state_store import GlobalPauseStateStore
            config = config or load_config()
            store = store or GlobalPauseStateStore(config)
        state = store.read()
    except Exception:
        return 0
    # Last line of defence, ahead of the state check: if Claude Code has already refused to
    # continue, that is first-hand evidence and it outranks the usage telemetry the pause
    # decision is built on. Cheap — it reads the tail of the transcript, and only when the
    # word "limit" appears there.
    try:
        from governor.limit_detector import enforce_observed_limit
        if state.enforced and enforce_observed_limit(data.get("transcript_path"), store=store, config=config):
            state = store.read()
    except Exception:
        pass
    # Rodada 5, Fase 1: trava por sessao, aditiva -- NUNCA le nem escreve o estado global acima,
    # so soma uma condicao extra de pausa. Sessao sem session_id (hook antigo, teste, etc.) nunca
    # e afetada por esta trava (`is_paused` devolve False sem session_id).
    session_id = data.get("session_id")

    def _session_paused_now() -> bool:
        try:
            from suite_core.miniapp.session_pause import is_paused
            return is_paused(session_id)
        except Exception:
            return False

    if state.allows_execution() and not _session_paused_now():
        _record_start(config, session_id)
        return 0
    record = None
    if recovery is not None:
        try:
            existing = recovery.read_checkpoint()
            if existing and existing.get("status") == "waiting":
                record = existing
        except Exception:
            record = None
    if record is None:
        created = _create_recovery(data, str(data.get("tool_name") or "unknown"), config=config)
        record_id = created.record_id if created else None
    else:
        record_id = record.get("recordId") if isinstance(record, dict) else None
    if recovery is None:
        try:
            from governor.recovery import SessionRecoveryManager
            recovery = SessionRecoveryManager(config, record_id=record_id)
        except Exception:
            recovery = None
    elif record_id:
        try:
            recovery.attach(record_id)
        except Exception:
            pass
    interval = max(0.001, config.reset_check_interval_ms / 1000.0)
    cap = config.hook_wait_timeout_ms / 1000.0
    started = clock()
    while state.is_paused() or _session_paused_now():
        if clock() - started >= cap:
            try:
                if recovery:
                    recovery.mark_abandoned()
            except Exception:
                pass
            if _session_paused_now():
                return _stop_turn_paused_by_owner(session_id)
            return 0
        sleep_fn(interval)
        try:
            state = store.read()
        except Exception:
            return 0
    try:
        if recovery:
            recovery.mark_resumed()
    except Exception:
        pass
    _record_start(config, session_id)
    return 0


def _paused_by_owner_reason() -> str:
    from suite_core.i18n import tr
    return tr("Sessão pausada pelo dono pela Mini App. O turno foi encerrado para nada rodar "
              "enquanto a pausa durar; retome pela Mini App.",
              "Session paused by the owner in the Mini App. The turn was ended so nothing runs "
              "while the pause lasts; resume it in the Mini App.")


def _stop_turn_paused_by_owner(session_id) -> int:
    """No teto da espera, a sessao segue pausada pelo dono: nega a ferramenta e ENCERRA o turno.

    GATE-20261104-01: soltar aqui (o `return 0` da pausa global) fazia a ferramenta rodar com a
    sessao pausada a cada ~5h50, e a seguinte travar de novo. `continue: false` deixa a sessao
    ociosa; ao retomar, a Mini App manda "continue" pelo mod (`stoppedTurn`).
    """
    try:
        from suite_core.miniapp.session_pause import mark_stopped
        mark_stopped(session_id)
    except Exception:
        pass
    motivo = _paused_by_owner_reason()
    print(json.dumps({
        "continue": False,
        "stopReason": motivo,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": motivo,
        },
    }, ensure_ascii=False))
    return 0


def main() -> int:
    # P07: interruptor mestre — dono desligou a suite; passthrough imediato.
    try:
        from suite_core.kill_switch import suite_disabled
        if suite_disabled():
            return 0
    except Exception:
        pass
    try:
        from suite_core.hook_input import read_stdin
        payload = json.loads(read_stdin() or "{}")
    except Exception:
        return 0
    return run(payload if isinstance(payload, dict) else {})


if __name__ == "__main__":
    raise SystemExit(main())
