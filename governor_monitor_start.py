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


def main() -> int:
    try:
        from governor.monitor import spawn_detached
        spawn_detached()
    except Exception:
        pass

    try:
        from suite_core.instructions import session_context
        # `ensure_ascii=True`: este stdout é lido como JSON e o console do Windows é cp1252. O texto
        # da instrução é ASCII de propósito, mas escapar é o que garante que continue saindo caso
        # alguém acrescente um acento depois.
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": session_context(),
        }}, ensure_ascii=True))
    except Exception:
        # Sessão segue normalmente sem a instrução. Falhar aqui não pode custar o daemon nem o turno.
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
