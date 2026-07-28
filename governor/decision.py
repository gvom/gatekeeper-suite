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
    window: Optional[str] = None


class PauseDecisionEngine:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()

    def threshold_for(self, window: Optional[str]) -> float:
        """Ceiling for one window.

        The windows are independent constraints with independent resets, and collapsing them
        into `max_utilization()` hid the one that matters: with `seven_day` pinned at 99 the
        maximum never moved, so `five_hour` — the window that produces "You've hit your
        session limit" — could climb from 0 to 99 without changing a single observed sample.
        """
        for name, value in self._config.window_thresholds:
            if name == window:
                return value
        return self._config.maximum_usage_percentage

    def _effective_utilization(self, current_utilization: float, in_flight_requests: int) -> float:
        extra = max(0, in_flight_requests) * self._config.maximum_estimated_usage_per_in_flight_request
        return min(100.0, max(0.0, current_utilization) + extra)

    def decide_for(self, window: Optional[str], current_utilization: float,
                   minutes_to_100: Optional[float], in_flight_requests: int = 0) -> PauseDecision:
        effective = self._effective_utilization(current_utilization, in_flight_requests)
        ceiling = self.threshold_for(window)
        if effective >= ceiling:
            return PauseDecision(True, "usage_threshold", effective, minutes_to_100, window)
        if minutes_to_100 is not None and minutes_to_100 <= self._config.safety_margin_ms / 60_000.0:
            return PauseDecision(True, "predictive", effective, minutes_to_100, window)
        return PauseDecision(False, "ok", effective, minutes_to_100, window)

    def per_window(self, utilizations: dict, minutes: dict,
                   in_flight_requests: int = 0) -> dict:
        return {
            name: self.decide_for(name, utilization, minutes.get(name), in_flight_requests)
            for name, utilization in utilizations.items()
            if utilization is not None
        }

    def decide_windows(self, utilizations: dict, minutes: dict,
                       in_flight_requests: int = 0) -> PauseDecision:
        """The governing decision: the most urgent window wins.

        Urgency is the projection first, then how far past its own ceiling a window sits —
        a window two points over a 92 ceiling is more urgent than one one point over 97.
        """
        decisions = self.per_window(utilizations, minutes, in_flight_requests)
        pausing = [d for d in decisions.values() if d.should_pause]
        if not pausing:
            worst = min(
                decisions.values(),
                key=lambda d: (float("inf") if d.minutes_to_100 is None else d.minutes_to_100),
                default=PauseDecision(False, "ok", 0.0, None, None),
            )
            return worst
        return min(pausing, key=lambda d: (
            float("inf") if d.minutes_to_100 is None else d.minutes_to_100,
            -(d.effective_utilization - self.threshold_for(d.window)),
        ))

    def may_resume_windows(self, reason: str, utilizations: dict, minutes: dict,
                           in_flight_requests: int = 0) -> bool:
        """Every window must clear. One window resetting is not capacity while another is
        exhausted — resuming there would release execution straight into the other limit."""
        if not utilizations:
            return False
        return all(
            self.may_resume(reason, utilization, minutes.get(name), in_flight_requests, window=name)
            for name, utilization in utilizations.items()
            if utilization is not None
        )

    def decide(self, current_utilization: float, minutes_to_100: Optional[float], in_flight_requests: int = 0) -> PauseDecision:
        effective = self._effective_utilization(current_utilization, in_flight_requests)
        if effective >= self._config.maximum_usage_percentage:
            return PauseDecision(True, "usage_threshold", effective, minutes_to_100)
        if minutes_to_100 is not None and minutes_to_100 <= self._config.safety_margin_ms / 60_000.0:
            return PauseDecision(True, "predictive", effective, minutes_to_100)
        return PauseDecision(False, "ok", effective, minutes_to_100)

    def may_resume(self, reason: str, current_utilization: float,
                   minutes_to_100: Optional[float], in_flight_requests: int = 0,
                   window: Optional[str] = None) -> bool:
        """Whether the condition that caused ``reason`` has cleared, with hysteresis.

        Leaving must be harder than entering. Resuming on the same criterion oscillates
        around the threshold — pause, rate falls, resume, rate climbs, pause — and resuming
        on an unrelated criterion is worse: the monitor used to lift any pause the moment
        ``100 - utilization`` cleared a static 50%, so a predictive pause taken at 40% was
        cancelled on the very next cycle, whatever the trend was doing.
        """
        effective = self._effective_utilization(current_utilization, in_flight_requests)
        ceiling = self.threshold_for(window)
        if reason == "usage_threshold":
            # Nothing but a real drop lowers the ceiling; waiting alone never clears it.
            return effective <= ceiling - self._config.usage_hysteresis
        if reason == "predictive":
            if effective >= ceiling:
                return False
            if minutes_to_100 is None:
                return False
            horizon = (self._config.safety_margin_ms / 60_000.0) * self._config.resume_horizon_factor
            return minutes_to_100 >= horizon
        # Unknown provenance: state written by an older version, or by another process. Use
        # the evidence-based rule, not the trend one. Demanding a trend here would deadlock a
        # monitor that restarted during a pause, because it has no samples yet and the
        # utilization it can actually see may be perfectly safe.
        return effective <= ceiling - self._config.usage_hysteresis
