#!/usr/bin/env python3
"""PostToolUse hook that removes one best-effort in-flight marker."""
import json
import os
import sys

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)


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
        sessao = str(json.loads(read_stdin() or "{}").get("session_id") or "")
    except Exception:
        sessao = ""
    try:
        from governor.inflight import InflightTracker
        InflightTracker().record_end(sessao)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
