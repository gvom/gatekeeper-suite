"""Persistent per-backend circuit breaker state."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .paths import atomic_write_json, config_base_dir, load_json
from .locks import FileLease


SCHEMA_VERSION = 3
# Tres respostas seguidas acima disso: o backend funciona, mas segura cada pedido a toa.
SLOW_MS = 15_000.0
SLOW_STREAK = 3
SLOW_SECONDS = 600.0


def default_path() -> Path:
    return config_base_dir() / "gatekeeper_cb.json"


class BackendCircuitStore:
    """Per-backend circuit state: ``{"global": {...}, "backends": {...}}``.

    The two mechanisms used to write incompatible shapes to this one path and erase each
    other: a chain-wide write left ``{"failures": n, "open_until": t}``, whose values are not
    dicts, so every per-backend cooldown read back as empty; and a per-backend write left no
    ``failures`` key, so the chain-wide counter read back as zero. Schema 3 split them into
    distinct keys.

    The chain-wide counter has since been removed from the guard — the chain skips a backend
    whose own circuit is open, so an aggregate could only throttle providers that had not
    failed. Nothing writes ``global`` any more; it is still read and preserved so a file
    written by an older version survives a read-modify-write here intact.
    """

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else default_path()

    def _payload(self) -> dict:
        payload = load_json(self.path, {})
        return payload if isinstance(payload, dict) else {}

    def read(self) -> Dict[str, dict]:
        payload = self._payload()
        backends = payload.get("backends")
        if not isinstance(backends, dict):
            # Legacy chain-wide shape carries no per-backend state at all.
            if "failures" in payload or "open_until" in payload:
                return {}
            backends = payload
        if not isinstance(backends, dict):
            return {}
        return {str(k): dict(v) for k, v in backends.items() if isinstance(v, dict)}

    def read_global(self) -> dict:
        """Chain-wide counter, migrating the legacy flat shape."""
        payload = self._payload()
        section = payload.get("global")
        if isinstance(section, dict):
            return dict(section)
        if "failures" in payload or "open_until" in payload:
            return {"failures": payload.get("failures", 0),
                    "open_until": payload.get("open_until", 0.0)}
        return {}

    def is_open(self, backend: str, now: Optional[float] = None) -> bool:
        state = self.read().get(backend, {})
        return float(state.get("openUntil", 0) or 0) > (time.time() if now is None else now)

    def slow_last(self, chain: List[str], identity: Callable[[str], str],
                  now: Optional[float] = None) -> List[str]:
        """The same chain with backends that keep answering slowly moved behind the others."""
        agora = time.time() if now is None else now
        estados = self.read()

        def lento(backend: str) -> bool:
            return float(estados.get(identity(backend), {}).get("slowUntil", 0) or 0) > agora

        return sorted(chain, key=lento)

    def _write(self, backends: Dict[str, dict], global_section: dict) -> None:
        atomic_write_json(
            self.path,
            {"schemaVersion": SCHEMA_VERSION,
             "global": global_section, "backends": backends},
            mode=0o600,
        )

    def _lease(self) -> FileLease:
        return FileLease(
            "gatekeeper-circuit-state", directory=self.path.parent, stale_after=30.0
        )

    def _mutate(self, callback) -> bool:
        """Applies ``callback`` under the lease. False means the update was dropped.

        Both mutators used to return None whether or not they wrote, so two concurrent hook
        processes lost updates in silence: a dropped ``success`` leaves a recovered backend in
        cooldown for the whole window, and a dropped ``failure`` keeps a dead one in rotation.
        """
        lease = self._lease()
        if not lease.acquire(timeout=2.0):
            return False
        try:
            states = self.read()
            keep_global = self.read_global()
            callback(states)
            self._write(states, keep_global)
        finally:
            lease.release()
        return True

    def reset(self, backend: Optional[str] = None) -> int:
        """Clears cooldowns. Returns how many backend entries were removed, -1 if dropped."""
        removed = 0

        def update(states: Dict[str, dict]) -> None:
            nonlocal removed
            if backend is None:
                removed = len(states)
                states.clear()
            elif backend in states:
                states.pop(backend, None)
                removed = 1

        # A dropped reset used to be indistinguishable from "there was nothing to clear".
        return removed if self._mutate(update) else -1

    def success(self, backend: str, elapsed_ms: Optional[float] = None) -> bool:
        def update(states: Dict[str, dict]) -> None:
            anterior = states.get(backend, {})
            agora = time.time()
            estado = {"failures": 0, "openUntil": 0, "lastSuccessAt": agora,
                      "slowStreak": int(anterior.get("slowStreak", 0) or 0),
                      "slowUntil": float(anterior.get("slowUntil", 0) or 0)}
            if elapsed_ms is not None:
                lento = elapsed_ms > SLOW_MS
                estado["slowStreak"] = estado["slowStreak"] + 1 if lento else 0
                estado["slowUntil"] = agora + SLOW_SECONDS if estado["slowStreak"] >= SLOW_STREAK else 0
            states[backend] = estado
        return self._mutate(update)

    def failure(self, backend: str, *, threshold: int = 3, reset_seconds: int = 60) -> bool:
        def update(states: Dict[str, dict]) -> None:
            state = states.get(backend, {})
            failures = int(state.get("failures", 0) or 0) + 1
            state.update({"failures": failures, "lastFailureAt": time.time()})
            if failures >= max(1, threshold):
                state["openUntil"] = time.time() + max(1, reset_seconds)
                state["failures"] = 0
            states[backend] = state
        return self._mutate(update)
