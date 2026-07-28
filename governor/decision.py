"""Governor pause decision engine."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .config import GovernorConfig, load_config


@dataclass(frozen=True)
class PauseDecision:
    should_pause: bool
    reason: str
    effective_utilization: float
    minutes_to_100: Optional[float]


class PauseDecisionEngine:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()

    def _effective_utilization(self, current_utilization: float, in_flight_requests: int) -> float:
        extra = max(0, in_flight_requests) * self._config.maximum_estimated_usage_per_in_flight_request
        return min(100.0, max(0.0, current_utilization) + extra)

    def decide(self, current_utilization: float, minutes_to_100: Optional[float], in_flight_requests: int = 0) -> PauseDecision:
        effective = self._effective_utilization(current_utilization, in_flight_requests)
        if effective >= self._config.maximum_usage_percentage:
            return PauseDecision(True, "usage_threshold", effective, minutes_to_100)
        if minutes_to_100 is not None and minutes_to_100 <= self._config.safety_margin_ms / 60_000.0:
            return PauseDecision(True, "predictive", effective, minutes_to_100)
        return PauseDecision(False, "ok", effective, minutes_to_100)

    def may_resume(self, reason: str, current_utilization: float,
                   minutes_to_100: Optional[float], in_flight_requests: int = 0) -> bool:
        """Whether the condition that caused ``reason`` has cleared, with hysteresis.

        Leaving must be harder than entering. Resuming on the same criterion oscillates
        around the threshold — pause, rate falls, resume, rate climbs, pause — and resuming
        on an unrelated criterion is worse: the monitor used to lift any pause the moment
        ``100 - utilization`` cleared a static 50%, so a predictive pause taken at 40% was
        cancelled on the very next cycle, whatever the trend was doing.
        """
        effective = self._effective_utilization(current_utilization, in_flight_requests)
        if reason == "usage_threshold":
            # Nothing but a real drop lowers the ceiling; waiting alone never clears it.
            return effective <= self._config.maximum_usage_percentage - self._config.usage_hysteresis
        if reason == "predictive":
            if effective >= self._config.maximum_usage_percentage:
                return False
            if minutes_to_100 is None:
                return False
            horizon = (self._config.safety_margin_ms / 60_000.0) * self._config.resume_horizon_factor
            return minutes_to_100 >= horizon
        # Unknown provenance: state written by an older version, or by another process. Use
        # the evidence-based rule, not the trend one. Demanding a trend here would deadlock a
        # monitor that restarted during a pause, because it has no samples yet and the
        # utilization it can actually see may be perfectly safe.
        return effective <= self._config.maximum_usage_percentage - self._config.usage_hysteresis
