"""OAuth account-usage metrics provider with bounded retry and cache."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Optional

from .config import GovernorConfig, config_base_dir, load_config

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
ANTHROPIC_BETA = "oauth-2025-04-20"
DEFAULT_USER_AGENT = "claude-code/2.1.204"


class MetricsUnavailable(Exception):
    pass


BACKOFF_CAP_S = 600.0


def backoff_seconds(streak: int, *, base: float, retry_after: Optional[float] = None,
                    jitter=None) -> float:
    """How long to wait after ``streak`` consecutive failures.

    The daemon polls every 30s — 2880 calls a day — and the production log carries 601 `429`
    responses. Retrying at the same cadence through a rate limit only extends it.

    ``Retry-After`` is honoured when it asks for longer, and ignored when it asks for less:
    every 429 in that log carried ``retry-after=0``, and obeying it literally means hammering
    an endpoint that is already refusing. The cap matters too — an unbounded backoff is a
    silent outage of the protection.
    """
    import random
    grow = base * (2 ** max(0, int(streak) - 1))
    wait = min(BACKOFF_CAP_S, max(base * 1.5, grow))
    if retry_after:
        wait = max(wait, float(retry_after))
    spread = (jitter() if jitter is not None else random.random()) * 0.25 * wait
    return min(BACKOFF_CAP_S + 0.25 * BACKOFF_CAP_S, wait + spread)


@dataclass(frozen=True)
class UsageWindow:
    name: str
    utilization: Optional[float]
    resets_at: Optional[datetime]


@dataclass
class UsageSnapshot:
    windows: Dict[str, UsageWindow]
    fetched_at_monotonic: float
    fetched_at_wall: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def window(self, name: Optional[str]) -> Optional[UsageWindow]:
        return self.windows.get(name) if name else None

    @property
    def five_hour(self) -> Optional[UsageWindow]:
        return self.windows.get("five_hour")

    @property
    def seven_day(self) -> Optional[UsageWindow]:
        return self.windows.get("seven_day")

    def max_utilization(self) -> Optional[float]:
        values = [window.utilization for window in self.windows.values() if window.utilization is not None]
        return max(values) if values else None


def _credentials_path() -> str:
    return os.path.join(config_base_dir(), ".credentials.json")


def read_access_token() -> str:
    try:
        with open(_credentials_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise MetricsUnavailable(f"credentials unreadable: {type(exc).__name__}") from exc
    token = ((data.get("claudeAiOauth") or {}).get("accessToken")) if isinstance(data, dict) else None
    if not token:
        raise MetricsUnavailable("accessToken missing")
    return str(token)


def _parse_resets_at(value: object) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


# Backwards-compatible private alias retained for older integrations.
_parse_reset = _parse_resets_at

def _parse_windows(payload: dict) -> Dict[str, UsageWindow]:
    result: Dict[str, UsageWindow] = {}
    if not isinstance(payload, dict):
        return result
    for name, value in payload.items():
        if (
            not isinstance(value, dict)
            or "utilization" not in value
            or "resets_at" not in value
        ):
            continue
        try:
            utilization = float(value.get("utilization")) if value.get("utilization") is not None else None
        except (TypeError, ValueError):
            utilization = None
        result[name] = UsageWindow(name, utilization, _parse_resets_at(value.get("resets_at")))
    return result


# GATE-20261013-01 (C): fonte oficial do uso. O mod `gatekeeper-session` grava aqui o
# `rateLimits` que o proprio Claude Code recebe a cada resposta (evento `session.measure`):
# `{at: ms, rateLimits: [{kind: five_hour|seven_day, percentUsed, resetsAt}]}`. Com sessao ativa,
# isto substitui o `/api/oauth/usage`, endpoint nao documentado que devolve 429 a cada ~6 min.
MOD_USAGE_MAX_AGE_S = 120.0


def mod_usage_path() -> str:
    return os.path.join(config_base_dir(), "gatekeeper-suite", "usage", "mod.json")


def read_mod_usage(*, max_age_s: float = MOD_USAGE_MAX_AGE_S,
                   now: Optional[float] = None) -> Optional[UsageSnapshot]:
    """Leitura do mod se recente e bem formada; None em qualquer duvida (o endpoint assume)."""
    try:
        with open(mod_usage_path(), encoding="utf-8") as handle:
            dados = json.load(handle)
        idade = (time.time() if now is None else now) - float(dados.get("at")) / 1000.0
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if idade < -5 or idade > max_age_s:
        return None
    janelas: Dict[str, UsageWindow] = {}
    for item in dados.get("rateLimits") or []:
        if not isinstance(item, dict) or item.get("kind") not in ("five_hour", "seven_day"):
            continue
        try:
            uso = float(item.get("percentUsed"))
        except (TypeError, ValueError):
            continue
        janelas[item["kind"]] = UsageWindow(item["kind"], uso, _parse_resets_at(item.get("resetsAt")))
    if not janelas:
        return None
    return UsageSnapshot(janelas, time.monotonic(),
                         datetime.fromtimestamp(float(dados["at"]) / 1000.0, timezone.utc))


def _claude_binary() -> Optional[str]:
    found = shutil.which("claude")
    if found:
        return found
    appdata = os.getenv("APPDATA")
    if appdata:
        for name in ("claude.cmd", "claude.exe"):
            candidate = os.path.join(appdata, "npm", name)
            if os.path.exists(candidate):
                return candidate
    return None


class UsageMetricsProvider:
    def __init__(self, config: Optional[GovernorConfig] = None, user_agent: Optional[str] = None):
        self._config = config or load_config()
        self._user_agent = user_agent or os.getenv("GOVERNOR_USER_AGENT", DEFAULT_USER_AGENT)
        self._cache: Optional[UsageSnapshot] = None
        self._failure_streak = 0
        self._retry_after: Optional[float] = None

    @property
    def failure_streak(self) -> int:
        return self._failure_streak

    def note_failure(self, retry_after: Optional[float] = None) -> None:
        self._failure_streak += 1
        self._retry_after = retry_after

    def note_success(self) -> None:
        self._failure_streak = 0
        self._retry_after = None

    def next_wait_s(self, *, base: float) -> float:
        if not self._failure_streak:
            return base
        return backoff_seconds(self._failure_streak, base=base, retry_after=self._retry_after)

    def _request(self, token: str) -> dict:
        request = urllib.request.Request(USAGE_URL, headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": self._user_agent,
            "anthropic-beta": ANTHROPIC_BETA,
        })
        with urllib.request.urlopen(request, timeout=self._config.metrics_http_timeout_ms / 1000.0) as response:
            return json.loads(response.read().decode("utf-8"))

    def _refresh_token(self) -> None:
        binary = _claude_binary()
        if not binary:
            raise MetricsUnavailable("claude binary not found for token refresh")
        try:
            from suite_core.no_window import run_kwargs
            result = subprocess.run([binary, "update"], capture_output=True, timeout=120,
                                    check=False, **run_kwargs())
        except (OSError, subprocess.SubprocessError) as exc:
            raise MetricsUnavailable(f"token refresh failed: {type(exc).__name__}") from exc
        if result.returncode != 0:
            raise MetricsUnavailable(f"token refresh failed: exit {result.returncode}")

    def fetch_usage(self, force: bool = False) -> UsageSnapshot:
        now = time.monotonic()
        if not force and self._cache:
            age = (now - self._cache.fetched_at_monotonic) * 1000.0
            if age < self._config.metrics_cache_ttl_ms:
                return self._cache
        if not force:
            do_mod = read_mod_usage()
            if do_mod is not None:
                self._cache = do_mod
                return do_mod
        token = read_access_token()
        payload = None
        refreshed = False
        for _attempt in range(2):
            try:
                payload = self._request(token)
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and not refreshed:
                    self._refresh_token()
                    token = read_access_token()
                    refreshed = True
                    continue
                retry = exc.headers.get("Retry-After") if exc.code == 429 and exc.headers else None
                raise MetricsUnavailable(f"http {exc.code}" + (f", retry-after={retry}" if retry else "")) from exc
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
                raise MetricsUnavailable(f"request failed: {type(exc).__name__}") from exc
        windows = _parse_windows(payload or {})
        if not windows:
            raise MetricsUnavailable("no usage windows parsed")
        snapshot = UsageSnapshot(windows, time.monotonic())
        self._cache = snapshot
        return snapshot
