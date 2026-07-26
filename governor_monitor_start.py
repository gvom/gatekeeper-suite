#!/usr/bin/env python3
"""SessionStart hook that launches the Governor daemon once."""
import os
import sys

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)


def main() -> int:
    try:
        from governor.monitor import spawn_detached
        spawn_detached()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
