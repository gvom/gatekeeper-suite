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
        if not self.has_enough_samples():
            return None
        first_t, first_v = self._samples[0]
        last_t, last_v = self._samples[-1]
        elapsed_min = (last_t - first_t) / 60.0
        if elapsed_min <= 0:
            return None
        return (last_v - first_v) / elapsed_min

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
