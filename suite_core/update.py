"""Update discovery for npm-distributed gatekeeper-suite."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional, Tuple


@dataclass(frozen=True)
class UpdateInfo:
    current: str
    latest: Optional[str]
    update_available: bool
    source: str
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "current": self.current,
            "latest": self.latest,
            "updateAvailable": self.update_available,
            "source": self.source,
            "error": self.error,
        }


def _numeric(version: str) -> Tuple[int, int, int, Tuple[str, ...]]:
    raw = str(version or "0").strip().lstrip("v")
    main, _, suffix = raw.partition("-")
    parts = main.split(".")
    numbers = []
    for item in parts[:3]:
        digits = "".join(ch for ch in item if ch.isdigit())
        numbers.append(int(digits or 0))
    while len(numbers) < 3:
        numbers.append(0)
    return numbers[0], numbers[1], numbers[2], tuple(suffix.split(".")) if suffix else ()


def is_newer(candidate: str, current: str) -> bool:
    c = _numeric(candidate)
    a = _numeric(current)
    if c[:3] != a[:3]:
        return c[:3] > a[:3]
    # A stable version is newer than a prerelease at the same numeric version.
    if not c[3] and a[3]:
        return True
    if c[3] and not a[3]:
        return False
    return c[3] > a[3]


def check_npm_latest(
    current: str,
    *,
    package: str = "@gvom/gatekeeper-suite",
    timeout: float = 8.0,
    opener: Callable[..., object] = urllib.request.urlopen,
) -> UpdateInfo:
    encoded = urllib.parse.quote(package, safe="")
    url = f"https://registry.npmjs.org/{encoded}/latest"
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "gatekeeper-suite/2 update-check"})
    try:
        with opener(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        latest = str(payload.get("version") or "").strip() if isinstance(payload, dict) else ""
        if not latest:
            raise ValueError("registry response had no version")
        return UpdateInfo(current, latest, is_newer(latest, current), "npm")
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        return UpdateInfo(current, None, False, "npm", f"{type(exc).__name__}: update check unavailable")
