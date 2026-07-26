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

    def observe(self, window: Optional[UsageWindow]) -> ResetEvent:
        previous = self._prev
        try:
            if window is None or previous is None:
                return ResetEvent(False, "none")
            if (
                window.resets_at is not None and previous.resets_at is not None
                and isinstance(window.resets_at, datetime) and isinstance(previous.resets_at, datetime)
                and window.resets_at > previous.resets_at
            ):
                return ResetEvent(True, "resets_at_advanced")
            if window.utilization is not None and previous.utilization is not None:
                drop = previous.utilization - window.utilization
                if drop >= self._config.reset_min_utilization_drop and self.resource_status(window) == "available":
                    return ResetEvent(True, "utilization_dropped")
            return ResetEvent(False, "none")
        finally:
            self._prev = window
