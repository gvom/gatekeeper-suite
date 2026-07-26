"""Atomic, versioned global Governor state."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Optional

from suite_core.paths import atomic_write_json
from .config import GovernorConfig, load_config

RUNNING = "RUNNING"
PAUSE_REQUESTED = "PAUSE_REQUESTED"
WAITING_FOR_AGENTS = "WAITING_FOR_AGENTS"
PAUSED_WAITING_FOR_RESET = "PAUSED_WAITING_FOR_RESET"
RESUMING = "RESUMING"
FAILED = "FAILED"
VALID_STATES = frozenset({RUNNING, PAUSE_REQUESTED, WAITING_FOR_AGENTS, PAUSED_WAITING_FOR_RESET, RESUMING, FAILED})
_ALLOWED = frozenset({RUNNING, RESUMING, FAILED})
_PAUSED = frozenset({PAUSE_REQUESTED, WAITING_FOR_AGENTS, PAUSED_WAITING_FOR_RESET})


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class GovernorState:
    state: str = RUNNING
    reason: Optional[str] = None
    usage_percentage: Optional[float] = None
    remaining_usage: Optional[float] = None
    detected_at: Optional[str] = None
    expected_reset_at: Optional[str] = None
    pressure_window: Optional[str] = None
    last_metrics_at: Optional[str] = None
    metrics_unavailable_since: Optional[str] = None
    updated_at: Optional[str] = None
    version: int = 0
    synthetic_fail_open: bool = False

    def allows_execution(self) -> bool:
        return self.synthetic_fail_open or self.state in _ALLOWED

    def is_paused(self) -> bool:
        return not self.synthetic_fail_open and self.state in _PAUSED

    def to_dict(self) -> dict:
        return {
            "state": self.state,
            "paused": self.is_paused(),
            "reason": self.reason,
            "usagePercentage": self.usage_percentage,
            "remainingUsage": self.remaining_usage,
            "detectedAt": self.detected_at,
            "expectedResetAt": self.expected_reset_at,
            "pressureWindow": self.pressure_window,
            "lastMetricsAt": self.last_metrics_at,
            "metricsUnavailableSince": self.metrics_unavailable_since,
            "updatedAt": self.updated_at,
            "version": self.version,
        }

    @staticmethod
    def from_dict(data: dict) -> "GovernorState":
        state = data.get("state", RUNNING)
        if state not in VALID_STATES:
            return GovernorState(synthetic_fail_open=True)
        try:
            version = int(data.get("version", 0) or 0)
        except (TypeError, ValueError):
            version = 0
        return GovernorState(
            state=state,
            reason=data.get("reason"),
            usage_percentage=data.get("usagePercentage"),
            remaining_usage=data.get("remainingUsage"),
            detected_at=data.get("detectedAt"),
            expected_reset_at=data.get("expectedResetAt"),
            pressure_window=data.get("pressureWindow"),
            last_metrics_at=data.get("lastMetricsAt"),
            metrics_unavailable_since=data.get("metricsUnavailableSince"),
            updated_at=data.get("updatedAt"),
            version=version,
        )


def _fail_open() -> GovernorState:
    return GovernorState(synthetic_fail_open=True)


class GlobalPauseStateStore:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()
        self._path = self._config.state_file_path

    @property
    def path(self) -> str:
        return self._path

    def read(self) -> GovernorState:
        try:
            with open(self._path, encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return _fail_open()
        except (OSError, ValueError):
            return _fail_open()
        return GovernorState.from_dict(data) if isinstance(data, dict) else _fail_open()

    def _write_atomic(self, state: GovernorState) -> GovernorState:
        stamped = replace(state, updated_at=_now())
        atomic_write_json(self._path, stamped.to_dict())
        return stamped

    def write(self, state: GovernorState) -> GovernorState:
        current = self.read()
        version = 0 if current.synthetic_fail_open else current.version
        return self._write_atomic(replace(state, version=version + 1, synthetic_fail_open=False))

    def transition(self, new_state: str, **fields) -> GovernorState:
        if new_state not in VALID_STATES:
            raise ValueError(f"invalid state: {new_state}")
        current = self.read()
        base = current if not current.synthetic_fail_open else GovernorState()
        candidate = replace(base, state=new_state, synthetic_fail_open=False, **fields)
        significant = (
            "state", "reason", "usage_percentage", "expected_reset_at", "pressure_window",
            "metrics_unavailable_since",
        )
        if not current.synthetic_fail_open and all(getattr(current, name) == getattr(candidate, name) for name in significant):
            return current
        return self.write(candidate)

    def mark_running(self, last_metrics_at: Optional[str] = None) -> GovernorState:
        return self.transition(
            RUNNING, reason=None, usage_percentage=None, remaining_usage=None,
            detected_at=None, expected_reset_at=None, pressure_window=None,
            metrics_unavailable_since=None,
            last_metrics_at=last_metrics_at or self.read().last_metrics_at,
        )

    def request_pause(self, reason: str, usage_pct: Optional[float], reset_at: Optional[str], pressure_window: Optional[str] = None, last_metrics_at: Optional[str] = None) -> GovernorState:
        return self.transition(
            PAUSE_REQUESTED, reason=reason, usage_percentage=usage_pct,
            remaining_usage=None if usage_pct is None else max(0.0, 100.0 - usage_pct),
            detected_at=_now(), expected_reset_at=reset_at, pressure_window=pressure_window,
            metrics_unavailable_since=None, last_metrics_at=last_metrics_at,
        )

    def mark_waiting_for_reset(self, usage_pct: Optional[float], reset_at: Optional[str], pressure_window: Optional[str] = None, last_metrics_at: Optional[str] = None) -> GovernorState:
        return self.transition(
            PAUSED_WAITING_FOR_RESET, usage_percentage=usage_pct,
            remaining_usage=None if usage_pct is None else max(0.0, 100.0 - usage_pct),
            expected_reset_at=reset_at, pressure_window=pressure_window or self.read().pressure_window,
            metrics_unavailable_since=None, last_metrics_at=last_metrics_at,
        )

    def mark_metrics_unavailable(self) -> GovernorState:
        current = self.read()
        return self.transition(
            current.state if current.state in VALID_STATES else RUNNING,
            metrics_unavailable_since=current.metrics_unavailable_since or _now(),
        )

    def mark_resuming(self) -> GovernorState:
        return self.transition(RESUMING)

    def mark_failed(self, reason: str) -> GovernorState:
        return self.transition(FAILED, reason=reason)
