"""Persistent per-backend circuit breaker state."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Dict, Optional

from .paths import atomic_write_json, config_base_dir, load_json
from .locks import FileLease


SCHEMA_VERSION = 3


def default_path() -> Path:
    return config_base_dir() / "gatekeeper_cb.json"


class BackendCircuitStore:
    """Per-backend circuit state, sharing one file with the chain-wide counter.

    Schema 3 keeps both under distinct keys: ``{"global": {...}, "backends": {...}}``.
    Before that, the two mechanisms wrote incompatible shapes to the same path and erased
    each other: a chain-wide write left ``{"failures": n, "open_until": t}``, whose values
    are not dicts, so every per-backend cooldown read back as empty; and a per-backend write
    left no ``failures`` key, so the chain-wide counter read back as zero. Each side now
    preserves the other's key.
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

    def mutate_global(self, callback) -> bool:
        """Updates the chain-wide counter without touching per-backend state."""
        lease = self._lease()
        if not lease.acquire(timeout=2.0):
            return False
        try:
            states = self.read()
            section = self.read_global()
            callback(section)
            self._write(states, section)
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

    def success(self, backend: str) -> bool:
        def update(states: Dict[str, dict]) -> None:
            states[backend] = {"failures": 0, "openUntil": 0, "lastSuccessAt": time.time()}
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
