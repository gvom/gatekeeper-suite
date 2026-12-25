"""Privacy-preserving local product telemetry.

This is an on-device event journal used for diagnostics and success metrics. It never
contains source code, prompts, commands, API responses, tokens, or file contents.
"""
from __future__ import annotations

import json
import math
import os
from collections import Counter
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, Optional

from .paths import secure_permissions, suite_dir
from .redaction import redact_object


def telemetry_path() -> Path:
    return suite_dir() / "telemetry.jsonl"


MAX_BYTES = 8 * 1024 * 1024
_CHUNK = 256 * 1024


def rotated_path(path: Path) -> Path:
    """The previous file. Only one is kept: two files hold months of decisions."""
    return path.with_name(path.name + ".1")


def _rotate(target: Path) -> None:
    """Move a full file aside, one process at a time. A failure leaves it to the next event."""
    try:
        if target.stat().st_size < MAX_BYTES:
            return
    except OSError:
        return
    from .locks import FileLease
    lease = FileLease("telemetry-rotate", directory=target.parent, stale_after=30.0)
    if not lease.acquire(timeout=0):
        return
    try:
        if target.stat().st_size >= MAX_BYTES:
            os.replace(target, rotated_path(target))
    except OSError:
        pass
    finally:
        lease.release()


def _lines_backwards(target: Path) -> Iterator[str]:
    """Lines of the current file and then of the rotated one, newest first, read in chunks."""
    for path in (target, rotated_path(target)):
        try:
            with open(path, "rb") as handle:
                position, rest = handle.seek(0, os.SEEK_END), b""
                while position > 0:
                    step = min(_CHUNK, position)
                    position -= step
                    handle.seek(position)
                    lines = (handle.read(step) + rest).split(b"\n")
                    rest = lines[0]
                    for line in reversed(lines[1:]):
                        if line.strip():
                            yield line.decode("utf-8", errors="replace")
                if rest.strip():
                    yield rest.decode("utf-8", errors="replace")
        except OSError:
            continue


def last_event(event: str, where: Optional[Callable[[dict], bool]] = None, *,
               path: Optional[Path] = None) -> Optional[dict]:
    """The newest event of one kind, however old. Rare events sit behind thousands of decisions."""
    needle = f'"event":"{event}"'
    for line in _lines_backwards(Path(path) if path else telemetry_path()):
        if needle not in line:
            continue
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("event") == event and (where is None or where(value)):
            return value
    return None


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
        _rotate(target)
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
        secure_permissions(target, 0o600)
    except OSError:
        pass


def read_events(*, limit: int = 5000, path: Optional[Path] = None) -> list[dict]:
    target = Path(path) if path else telemetry_path()
    events = []
    for line in reversed(list(islice(_lines_backwards(target), max(1, limit)))):
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            events.append(value)
    return events


def record_headless(origin: str, envelope: dict) -> None:
    """Custo e tokens de uma chamada `claude -p`: sai do limite da conta e nao aparecia em lugar nenhum."""
    # "Count" e não "Tokens": o mascarador trata campo com "token" no nome como segredo.
    uso = envelope.get("usage") if isinstance(envelope.get("usage"), dict) else {}
    record_event("headless_call", {
        "origin": origin, "costUsd": envelope.get("total_cost_usd"),
        "inputCount": sum(int(uso.get(c) or 0) for c in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
        "outputCount": int(uso.get("output_tokens") or 0)})


def _percentile(samples: list, fraction: float) -> float:
    """Valor observado (posto mais proximo): poucas amostras nao viram um numero inventado."""
    ordenadas = sorted(samples)
    return ordenadas[max(0, math.ceil(fraction * len(ordenadas)) - 1)]


def summarize(events: Optional[Iterable[dict]] = None) -> dict:
    values = list(events) if events is not None else read_events()
    event_counts = Counter(str(item.get("event") or "unknown") for item in values)
    decision_counts: Counter[str] = Counter()
    backend_counts: Counter[str] = Counter()
    pause_durations = []
    backend_latencies: Dict[str, list[float]] = {}
    setup_durations = []
    headless = {"calls": 0, "costUsd": 0.0, "tokens": 0}
    for item in values:
        props = item.get("properties") or {}
        if not isinstance(props, dict):
            continue
        if props.get("decision"):
            decision_counts[str(props["decision"])] += 1
        if props.get("backend"):
            backend_counts[str(props["backend"])] += 1
        try:
            if item.get("event") == "headless_call":
                headless["calls"] += 1
                headless["costUsd"] += float(props.get("costUsd") or 0)
                headless["tokens"] += int(props.get("inputCount") or 0) + int(props.get("outputCount") or 0)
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
            "p50Ms": _percentile(samples, 0.50),
            "p95Ms": _percentile(samples, 0.95),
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
        "headless": headless,
    }
