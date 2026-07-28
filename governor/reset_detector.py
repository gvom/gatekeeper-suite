"""Positive-evidence reset detection.

Missing data is UNKNOWN, never equivalent to available capacity.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from .config import GovernorConfig, load_config
from .metrics import UsageWindow


@dataclass(frozen=True)
class ResetEvent:
    detected: bool
    reason: str


class ResetDetector:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()
        self._prev: Optional[UsageWindow] = None

    @property
    def previous(self) -> Optional[UsageWindow]:
        return self._prev

    def resource_status(self, window: Optional[UsageWindow]) -> str:
        if window is None or window.utilization is None:
            return "unknown"
        available = 100.0 - window.utilization
        return "available" if available >= self._config.minimum_available_percentage_to_resume else "exhausted"

    def is_resource_available(self, window: Optional[UsageWindow]) -> bool:
        """Legacy fail-open compatibility helper.

        New pause/resume code must use ``resource_status`` so unknown metrics remain
        distinguishable from confirmed capacity. Older callers historically treated
        missing utilization as available, which is preserved here.
        """
        return self.resource_status(window) != "exhausted"

    def _advanced_materially(self, window: UsageWindow, previous: UsageWindow) -> bool:
        """True only for a reset instant that moved further than the API's own jitter.

        The comparison used to be `window.resets_at > previous.resets_at`. Measured across
        three consecutive polls of the live API, the reset instant stayed at 01:19:59 while
        the microseconds walked +0.424s then -0.585s, so a strict `>` reported a reset on
        roughly half of all cycles. In production that produced 1736 pauses and 1723 resumes
        in five days: the pause never outlived one 30s cycle.
        """
        if not (isinstance(window.resets_at, datetime) and isinstance(previous.resets_at, datetime)):
            return False
        advance_ms = (window.resets_at - previous.resets_at).total_seconds() * 1000.0
        return advance_ms >= self._config.reset_min_advance_ms

    def observe(self, window: Optional[UsageWindow]) -> ResetEvent:
        previous = self._prev
        try:
            if window is None or previous is None:
                return ResetEvent(False, "none")
            if self._advanced_materially(window, previous):
                # A window that rolled cannot come back fuller than it was. The log carries
                # the counter-example this rejects: PAUSE at 95.0 then RESUME at 96.0, both
                # called a reset.
                if (
                    window.utilization is None or previous.utilization is None
                    or window.utilization <= previous.utilization
                ):
                    return ResetEvent(True, "resets_at_advanced")
            if window.utilization is not None and previous.utilization is not None:
                drop = previous.utilization - window.utilization
                if drop >= self._config.reset_min_utilization_drop and self.resource_status(window) == "available":
                    return ResetEvent(True, "utilization_dropped")
            return ResetEvent(False, "none")
        finally:
            # A cycle with no sample is not an observation. Overwriting the reference with
            # None left the next real sample nothing to compare against, so the first genuine
            # reset after any metrics blip went unnoticed.
            if window is not None:
                self._prev = window
