"""Governor pause decision engine."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .config import GovernorConfig, load_config


# GATE-20261222-01: most points the flat per-call floor may add, however many calls are counted.
# Uncapped, ~48 counted calls paused at a real 52% (19/12). Consumption that is really happening
# is covered by the burn rate, which has no cap.
MAX_INFLIGHT_FLOOR = 4.0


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

    def inflight_cost(self, *, count: int, burn_rate_per_min: Optional[float]) -> float:
        """Consumption of calls still running that the usage reading does NOT show yet.

        GATE-20261104-01: this used to be rate x the calls' AGE. What a running call already
        consumed is in the usage figure (it is counted as the model requests complete), so a
        subagent 30 minutes deep added ~45 points on top of usage that already held them: the
        governor paused at a real 82%, resumed when the call finished, and paused again.
        What is genuinely not yet visible is the consumption until the next reading:
        rate x poll interval. The configured per-call constant stays as a floor, and a falling
        or missing trend never lowers it — a negative rate must never read as credit.
        """
        count = max(0, int(count))
        if not count:
            return 0.0
        per_call = self._config.maximum_estimated_usage_per_in_flight_request
        floor = min(max(MAX_INFLIGHT_FLOOR, per_call), count * per_call)
        if not burn_rate_per_min or burn_rate_per_min <= 0:
            return floor
        ate_a_proxima_leitura = burn_rate_per_min * (self._config.monitoring_interval_ms / 60_000.0)
        return max(floor, ate_a_proxima_leitura)

    def safety_margin_minutes(self, *, metrics_age_s: float = 0.0) -> float:
        """Fixed floor plus room for how stale the reading is.

        A sample is up to one poll interval old before it is even read, and at 1% granularity a
        single step can be a lot of tokens. Reacting to a stale number needs more room, not the
        same amount — but the configured floor is never given up.
        """
        floor = self._config.safety_margin_ms / 60_000.0
        poll = self._config.monitoring_interval_ms / 60_000.0
        return floor + poll + max(0.0, metrics_age_s) / 60.0

    def _effective_utilization(self, current_utilization: float, in_flight_requests: int,
                               inflight_cost: Optional[float] = None) -> float:
        extra = (
            inflight_cost if inflight_cost is not None
            else max(0, in_flight_requests) * self._config.maximum_estimated_usage_per_in_flight_request
        )
        return min(100.0, max(0.0, current_utilization) + extra)

    def decide_for(self, window: Optional[str], current_utilization: float,
                   minutes_to_100: Optional[float], in_flight_requests: int = 0,
                   inflight_cost: Optional[float] = None,
                   metrics_age_s: float = 0.0) -> PauseDecision:
        effective = self._effective_utilization(current_utilization, in_flight_requests, inflight_cost)
        ceiling = self.threshold_for(window)
        if effective >= ceiling:
            return PauseDecision(True, "usage_threshold", effective, minutes_to_100, window)
        if minutes_to_100 is not None and minutes_to_100 <= self.safety_margin_minutes(
                metrics_age_s=metrics_age_s):
            return PauseDecision(True, "predictive", effective, minutes_to_100, window)
        return PauseDecision(False, "ok", effective, minutes_to_100, window)

    def per_window(self, utilizations: dict, minutes: dict,
                   in_flight_requests: int = 0, inflight_cost: Optional[float] = None,
                   metrics_age_s: float = 0.0) -> dict:
        return {
            name: self.decide_for(name, utilization, minutes.get(name), in_flight_requests,
                                  inflight_cost=inflight_cost, metrics_age_s=metrics_age_s)
            for name, utilization in utilizations.items()
            if utilization is not None
        }

    def decide_windows(self, utilizations: dict, minutes: dict,
                       in_flight_requests: int = 0, inflight_cost: Optional[float] = None,
                       metrics_age_s: float = 0.0) -> PauseDecision:
        """The governing decision: the most urgent window wins.

        Urgency is the projection first, then how far past its own ceiling a window sits —
        a window two points over a 92 ceiling is more urgent than one one point over 97.
        """
        decisions = self.per_window(utilizations, minutes, in_flight_requests,
                                    inflight_cost=inflight_cost, metrics_age_s=metrics_age_s)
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
                           in_flight_requests: int = 0,
                           inflight_cost: Optional[float] = None) -> bool:
        """Every window must clear. One window resetting is not capacity while another is
        exhausted — resuming there would release execution straight into the other limit.

        `inflight_cost` must be the same figure the pause used. Pausing on the burn-rate cost
        and resuming on the flat 1% let the same raw usage pause at 99.6 and resume at 84."""
        if not utilizations:
            return False
        return all(
            self.may_resume(reason, utilization, minutes.get(name), in_flight_requests,
                            window=name, inflight_cost=inflight_cost)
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
                   window: Optional[str] = None,
                   inflight_cost: Optional[float] = None) -> bool:
        """Whether the condition that caused ``reason`` has cleared, with hysteresis.

        Leaving must be harder than entering. Resuming on the same criterion oscillates
        around the threshold — pause, rate falls, resume, rate climbs, pause — and resuming
        on an unrelated criterion is worse: the monitor used to lift any pause the moment
        ``100 - utilization`` cleared a static 50%, so a predictive pause taken at 40% was
        cancelled on the very next cycle, whatever the trend was doing.
        """
        effective = self._effective_utilization(current_utilization, in_flight_requests,
                                                inflight_cost)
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
