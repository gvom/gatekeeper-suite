#!/usr/bin/env python3
"""PostToolUse hook that removes one best-effort in-flight marker."""
import os
import sys

HOOKS_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)


def main() -> int:
    try:
        from governor.inflight import InflightTracker
        InflightTracker().record_end()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
