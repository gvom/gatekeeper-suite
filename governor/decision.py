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
