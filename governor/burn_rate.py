"""Sliding-window burn-rate calculation and time-to-limit prediction."""
from __future__ import annotations

import time
from collections import deque
from typing import Callable, Deque, Optional, Tuple

from .config import GovernorConfig, load_config


class UsageBurnRateCalculator:
    def __init__(self, config: Optional[GovernorConfig] = None, clock: Callable[[], float] = time.monotonic):
        self._config = config or load_config()
        self._clock = clock
        self._samples: Deque[Tuple[float, float]] = deque()

    def add_sample(self, utilization: Optional[float]) -> None:
        if utilization is None:
            return
        now = self._clock()
        self._samples.append((now, float(utilization)))
        cutoff = now - self._config.burn_rate_window_ms / 1000.0
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

    def sample_count(self) -> int:
        return len(self._samples)

    def has_enough_samples(self) -> bool:
        return self.sample_count() >= self._config.minimum_samples_for_prediction

    def burn_rate_per_min(self) -> Optional[float]:
        """Least-squares slope over the window, in percent per minute.

        It used to be `(last - first) / elapsed`, which is entirely determined by the two end
        samples. Utilization arrives as an integer percent, so a steady 0.5 %/min is observed
        as 10,10,11,11,12 — a staircase whose endpoint reading depends on where the window
        happens to start and end, and where one bad final sample sets the whole rate.
        """
        if not self.has_enough_samples():
            return None
        times = [t / 60.0 for t, _ in self._samples]
        values = [v for _, v in self._samples]
        count = len(times)
        mean_t = sum(times) / count
        mean_v = sum(values) / count
        variance = sum((t - mean_t) ** 2 for t in times)
        if variance <= 0:
            # Every sample landed on the same instant: no elapsed time, so no rate.
            return None
        covariance = sum((t - mean_t) * (v - mean_v) for t, v in zip(times, values))
        return covariance / variance

    def reset(self) -> None:
        self._samples.clear()


class UsageLimitPredictor:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()

    def minutes_to_100(self, utilization: float, burn_rate_per_min: Optional[float]) -> Optional[float]:
        if burn_rate_per_min is None:
            return None
        if burn_rate_per_min <= 0:
            return float("inf")
        return max(0.0, (100.0 - float(utilization)) / burn_rate_per_min)
