"""Privacy-preserving local product telemetry.

This is an on-device event journal used for diagnostics and success metrics. It never
contains source code, prompts, commands, API responses, tokens, or file contents.
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from .paths import secure_permissions, suite_dir
from .redaction import redact_object


def telemetry_path() -> Path:
    return suite_dir() / "telemetry.jsonl"


def record_event(event: str, properties: Optional[Dict[str, Any]] = None, *, path: Optional[Path] = None) -> None:
    target = Path(path) if path else telemetry_path()
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": str(event)[:80],
        "properties": redact_object(properties or {}),
    }
    # Defensive field allowlist: text payloads are never accepted accidentally.
    forbidden = {"command", "prompt", "content", "source", "token", "secret", "apiKey", "body"}
    payload["properties"] = {
        str(key): value for key, value in payload["properties"].items()
        if str(key) not in forbidden and not any(word in str(key).lower() for word in ("token", "secret", "password", "content"))
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
        secure_permissions(target, 0o600)
    except OSError:
        pass


def read_events(*, limit: int = 5000, path: Optional[Path] = None) -> list[dict]:
    target = Path(path) if path else telemetry_path()
    try:
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()[-max(1, limit):]
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def summarize(events: Optional[Iterable[dict]] = None) -> dict:
    values = list(events) if events is not None else read_events()
    event_counts = Counter(str(item.get("event") or "unknown") for item in values)
    decision_counts: Counter[str] = Counter()
    backend_counts: Counter[str] = Counter()
    pause_durations = []
    backend_latencies: Dict[str, list[float]] = {}
    setup_durations = []
    for item in values:
        props = item.get("properties") or {}
        if not isinstance(props, dict):
            continue
        if props.get("decision"):
            decision_counts[str(props["decision"])] += 1
        if props.get("backend"):
            backend_counts[str(props["backend"])] += 1
        try:
            duration = props.get("durationMs")
            if duration is not None and item.get("event") == "governor_resume":
                pause_durations.append(float(duration))
            if duration is not None and item.get("event") in {"setup_completed", "setup_cancelled", "setup_dry_run"}:
                setup_durations.append(float(duration))
            latency = props.get("latencyMs")
            backend = props.get("backend")
            if latency is not None and backend:
                backend_latencies.setdefault(str(backend), []).append(float(latency))
        except (TypeError, ValueError):
            pass
    backend_latency_summary = {
        backend: {
            "samples": len(samples),
            "averageMs": sum(samples) / len(samples),
            "maxMs": max(samples),
        }
        for backend, samples in backend_latencies.items() if samples
    }
    return {
        "events": len(values),
        "eventCounts": dict(event_counts),
        "decisionCounts": dict(decision_counts),
        "backendCounts": dict(backend_counts),
        "averagePauseDurationMs": (sum(pause_durations) / len(pause_durations)) if pause_durations else None,
        "averageSetupDurationMs": (sum(setup_durations) / len(setup_durations)) if setup_durations else None,
        "backendLatencies": backend_latency_summary,
    }
