"""Cadencia do getUpdates enquanto ha um card da Mini App aberto (decisao do dono, C2)."""
from __future__ import annotations


def poll_cap_s(default: int = 25) -> int:
    try:
        from ..config_registry import effective
        valor = int(float(effective("GATEKEEPER_MINIAPP_POLL_CAP_S")[0]))
    except Exception:
        return int(default)
    return max(2, min(25, valor))
