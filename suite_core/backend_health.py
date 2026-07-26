"""Persistent per-backend circuit breaker state."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Dict, Optional

from .paths import atomic_write_json, config_base_dir, load_json
from .locks import FileLease


def default_path() -> Path:
    return config_base_dir() / "gatekeeper_cb.json"


class BackendCircuitStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else default_path()

    def read(self) -> Dict[str, dict]:
        payload = load_json(self.path, {})
        if not isinstance(payload, dict):
            return {}
        backends = payload.get("backends", payload)
        return {str(k): dict(v) for k, v in backends.items() if isinstance(v, dict)} if isinstance(backends, dict) else {}

    def is_open(self, backend: str, now: Optional[float] = None) -> bool:
        state = self.read().get(backend, {})
        return float(state.get("openUntil", 0) or 0) > (time.time() if now is None else now)

    def _mutate(self, callback) -> None:
        lease = FileLease("gatekeeper-circuit-state", directory=self.path.parent, stale_after=30.0)
        if not lease.acquire(timeout=2.0):
            return
        try:
            states = self.read()
            callback(states)
            atomic_write_json(self.path, {"schemaVersion": 2, "backends": states}, mode=0o600)
        finally:
            lease.release()

    def success(self, backend: str) -> None:
        def update(states: Dict[str, dict]) -> None:
            states[backend] = {"failures": 0, "openUntil": 0, "lastSuccessAt": time.time()}
        self._mutate(update)

    def failure(self, backend: str, *, threshold: int = 3, reset_seconds: int = 60) -> None:
        def update(states: Dict[str, dict]) -> None:
            state = states.get(backend, {})
            failures = int(state.get("failures", 0) or 0) + 1
            state.update({"failures": failures, "lastFailureAt": time.time()})
            if failures >= max(1, threshold):
                state["openUntil"] = time.time() + max(1, reset_seconds)
                state["failures"] = 0
            states[backend] = state
        self._mutate(update)
