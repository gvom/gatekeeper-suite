"""Atomic, versioned global Governor state."""
from __future__ import annotations

import functools
import json
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from suite_core.locks import FileLease
from suite_core.paths import atomic_write_json
from .config import governor_enabled, GovernorConfig, load_config

RUNNING = "RUNNING"
PAUSE_REQUESTED = "PAUSE_REQUESTED"
WAITING_FOR_AGENTS = "WAITING_FOR_AGENTS"
PAUSED_WAITING_FOR_RESET = "PAUSED_WAITING_FOR_RESET"
RESUMING = "RESUMING"
FAILED = "FAILED"
VALID_STATES = frozenset({RUNNING, PAUSE_REQUESTED, WAITING_FOR_AGENTS, PAUSED_WAITING_FOR_RESET, RESUMING, FAILED})
_ALLOWED = frozenset({RUNNING, RESUMING, FAILED})
_PAUSED = frozenset({PAUSE_REQUESTED, WAITING_FOR_AGENTS, PAUSED_WAITING_FOR_RESET})
OBSERVED_LIMIT_REASON = "observed_limit_message"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_int(value: object) -> Optional[int]:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _as_float(value: object) -> Optional[float]:
    try:
        return None if value is None else float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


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
    override_until: Optional[str] = None
    override_reason: Optional[str] = None
    monitor_version: Optional[str] = None
    monitor_heartbeat_at: Optional[str] = None
    monitor_pid: Optional[int] = None
    windows: Optional[dict] = None
    observed_limit_marker: Optional[str] = None
    observed_limit_text: Optional[str] = None
    observed_limit_at: Optional[str] = None
    # Teto da janela no momento da pausa. Retomar com um teto maior e o caso "o dono liberou
    # mais limite", que merece aviso; retomar com o mesmo teto nao.
    pause_ceiling: Optional[float] = None
    # Governor ligado? Preenchido na leitura, nunca gravado. Desligado, a pausa por uso nao vale.
    enforced: bool = True

    def override_active(self, now: Optional[datetime] = None) -> bool:
        """Whether a manual override is currently suspending enforcement.

        Expiry is derived at read time, never by a writer: the daemon may be dead, and the
        block still has to come back on its own. An unparseable stamp is not an override —
        a truncated or hand-edited value must never read as permission.
        """
        if not self.override_until:
            return False
        try:
            until = datetime.fromisoformat(str(self.override_until))
        except (TypeError, ValueError):
            return False
        if until.tzinfo is None:
            until = until.replace(tzinfo=timezone.utc)
        return until > (now or datetime.now(timezone.utc))

    def allows_execution(self) -> bool:
        return not self.enforced or self.synthetic_fail_open or self.state in _ALLOWED or self.override_active()

    def is_paused(self) -> bool:
        return self.enforced and self.pause_recorded()

    def pause_recorded(self) -> bool:
        """Ha pausa gravada, mesmo com o governor desligado."""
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
            "overrideUntil": self.override_until,
            "overrideReason": self.override_reason,
            "monitorVersion": self.monitor_version,
            "monitorHeartbeatAt": self.monitor_heartbeat_at,
            "monitorPid": self.monitor_pid,
            "windows": self.windows,
            "observedLimitMarker": self.observed_limit_marker,
            "observedLimitText": self.observed_limit_text,
            "observedLimitAt": self.observed_limit_at,
            "pauseCeiling": self.pause_ceiling,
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
            override_until=data.get("overrideUntil"),
            override_reason=data.get("overrideReason"),
            monitor_version=data.get("monitorVersion"),
            monitor_heartbeat_at=data.get("monitorHeartbeatAt"),
            monitor_pid=_as_int(data.get("monitorPid")),
            windows=data.get("windows") if isinstance(data.get("windows"), dict) else None,
            observed_limit_marker=data.get("observedLimitMarker"),
            observed_limit_text=data.get("observedLimitText"),
            observed_limit_at=data.get("observedLimitAt"),
            pause_ceiling=_as_float(data.get("pauseCeiling")),
        )


def _fail_open() -> GovernorState:
    return GovernorState(synthetic_fail_open=True)


def _exclusive(method):
    """Read-change-write under a short cross-process lock: the monitor, the barrier and the CLI
    write the same file, and the last writer used to erase the change of the other one."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        if self._lease.acquired:  # a method that calls another one
            return method(self, *args, **kwargs)
        # Busy for too long: writing without the lock is better than losing a pause.
        self._lease.acquire(timeout=1.0)
        try:
            return method(self, *args, **kwargs)
        finally:
            self._lease.release()
    return wrapper


class GlobalPauseStateStore:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()
        self._path = self._config.state_file_path
        path = Path(self._path)
        self._lease = FileLease(path.name, directory=path.parent, stale_after=10.0, poll_interval=0.02)

    @property
    def path(self) -> str:
        return self._path

    def read(self) -> GovernorState:
        try:
            with open(self._path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return _fail_open()
        if not isinstance(data, dict):
            return _fail_open()
        return replace(GovernorState.from_dict(data), enforced=governor_enabled())

    def _write_atomic(self, state: GovernorState) -> GovernorState:
        stamped = replace(state, updated_at=_now())
        atomic_write_json(self._path, stamped.to_dict())
        return stamped

    def write(self, state: GovernorState) -> GovernorState:
        current = self.read()
        version = 0 if current.synthetic_fail_open else current.version
        return self._write_atomic(replace(state, version=version + 1, synthetic_fail_open=False))

    @_exclusive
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

    @_exclusive
    def mark_running(self, last_metrics_at: Optional[str] = None) -> GovernorState:
        return self.transition(
            RUNNING, reason=None, usage_percentage=None, remaining_usage=None,
            detected_at=None, expected_reset_at=None, pressure_window=None,
            metrics_unavailable_since=None,
            # An override belongs to the pause it was granted against. Carrying it into the
            # next one would pre-authorise a block the owner has not seen.
            override_until=None, override_reason=None, pause_ceiling=None,
            last_metrics_at=last_metrics_at or self.read().last_metrics_at,
        )

    @_exclusive
    def set_override(self, until: str, *, reason: Optional[str] = None) -> GovernorState:
        """Suspends enforcement until ``until`` without discarding the pause.

        The pause stays recorded: the usage problem is real and the state must keep saying so.
        Only the barrier stops blocking.
        """
        current = self.read()
        base = current if not current.synthetic_fail_open else GovernorState()
        return self.write(replace(base, override_until=until, override_reason=reason,
                                  synthetic_fail_open=False))

    @_exclusive
    def clear_override(self) -> GovernorState:
        current = self.read()
        base = current if not current.synthetic_fail_open else GovernorState()
        return self.write(replace(base, override_until=None, override_reason=None,
                                  synthetic_fail_open=False))

    @_exclusive
    def touch_monitor(self, version: str, *, pid: Optional[int] = None,
                      at: Optional[str] = None) -> GovernorState:
        """Records which build is running and that it is still alive.

        Deliberately bypasses `transition`, for two reasons: the significance check there
        would suppress a stamp that changes nothing else, and bumping `version` once per
        30s cycle is what drove the live counter to 6866 and made it meaningless.
        """
        current = self.read()
        base = current if not current.synthetic_fail_open else GovernorState()
        stamped = replace(
            base, monitor_version=version, monitor_pid=pid,
            monitor_heartbeat_at=at or _now(), synthetic_fail_open=False,
        )
        return self._write_atomic(stamped)

    def request_pause(self, reason: str, usage_pct: Optional[float], reset_at: Optional[str], pressure_window: Optional[str] = None, last_metrics_at: Optional[str] = None, pause_ceiling: Optional[float] = None) -> GovernorState:
        return self.transition(
            PAUSE_REQUESTED, reason=reason, usage_percentage=usage_pct,
            remaining_usage=None if usage_pct is None else max(0.0, 100.0 - usage_pct),
            detected_at=_now(), expected_reset_at=reset_at, pressure_window=pressure_window,
            metrics_unavailable_since=None, last_metrics_at=last_metrics_at,
            pause_ceiling=pause_ceiling,
        )

    def mark_waiting_for_reset(self, usage_pct: Optional[float], reset_at: Optional[str], pressure_window: Optional[str] = None, last_metrics_at: Optional[str] = None, windows: Optional[dict] = None) -> GovernorState:
        return self.transition(
            PAUSED_WAITING_FOR_RESET, usage_percentage=usage_pct,
            remaining_usage=None if usage_pct is None else max(0.0, 100.0 - usage_pct),
            expected_reset_at=reset_at, pressure_window=pressure_window or self.read().pressure_window,
            metrics_unavailable_since=None, last_metrics_at=last_metrics_at,
            windows=windows if windows is not None else self.read().windows,
        )

    @_exclusive
    def mark_observed_limit(self, marker: str, *, reset_at: Optional[str] = None,
                            text: Optional[str] = None, at: Optional[str] = None) -> GovernorState:
        """Pauses on first-hand evidence that Claude Code already blocked.

        The marker is a watermark, not decoration: the barrier calls this on every tool call,
        and without it one message would re-pause immediately after every legitimate resume.
        It survives `mark_running` deliberately, for the same reason.
        """
        current = self.read()
        base = current if not current.synthetic_fail_open else GovernorState()
        return self.write(replace(
            base, state=PAUSED_WAITING_FOR_RESET, reason=OBSERVED_LIMIT_REASON,
            detected_at=_now(), expected_reset_at=reset_at,
            observed_limit_marker=marker, observed_limit_text=text,
            observed_limit_at=at or base.observed_limit_at,
            metrics_unavailable_since=None, synthetic_fail_open=False,
        ))

    @_exclusive
    def record_windows(self, windows: dict) -> GovernorState:
        """Per-window observability, written without touching `version`.

        Same reasoning as `touch_monitor`: this changes on every cycle, and routing it through
        `transition` would bump the counter 2880 times a day."""
        current = self.read()
        base = current if not current.synthetic_fail_open else GovernorState()
        return self._write_atomic(replace(base, windows=windows, synthetic_fail_open=False))

    @_exclusive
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
