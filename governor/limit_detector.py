"""Detects the block Claude Code already applied, from the session transcript.

Every other mechanism in the governor trusts the usage API: its freshness, its 1% integer
granularity, and the trend arithmetic built on top. This one reads the outcome instead. When
Claude Code refuses to continue it writes a structured record into the transcript, and the
hooks already receive `transcript_path`, so the evidence is free.

The record, verbatim from the incident:

    {"type": "assistant", "isApiErrorMessage": true,
     "message": {"model": "<synthetic>", "stop_reason": "stop_sequence",
                 "content": [{"type": "text",
                              "text": "You've hit your session limit · resets 9pm (America/Sao_Paulo)"}]},
     "timestamp": "2026-07-25T23:51:49.559Z"}

`isApiErrorMessage` together with the synthetic model is what separates the event from text
merely quoting it — this repository's own transcript quotes the sentence seventeen times.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from .config import GovernorConfig, load_config

TAIL_BYTES = 96_000
MAX_AGE_S = 6 * 3600.0
SYNTHETIC_MODEL = "<synthetic>"
REASON = "observed_limit_message"

_LIMIT_TEXT = re.compile(r"hit your (?:session|usage|weekly) limit", re.IGNORECASE)
# "resets 9pm (America/Sao_Paulo)", "resets 2:10am (America/Sao_Paulo)" and the weekly form
# "resets Oct 13, 1pm (America/Sao_Paulo)", which carries the date.
_RESET_TEXT = re.compile(
    r"resets?\s+(?:([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+)?"
    r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?\s*(?:\(([^)]+)\))?",
    re.IGNORECASE,
)
_MONTHS = {name: index for index, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


@dataclass(frozen=True)
class ObservedLimit:
    uuid: str
    at: Optional[str]
    text: str

    def reset_at(self, now: Optional[datetime] = None) -> Optional[datetime]:
        """The reset instant named in the message, resolved to a real datetime.

        The session form carries a wall clock and a zone but no date, so "resets 9pm" means
        the next 9pm after the message was written. The reference is the record's own
        timestamp, not now: resolved against now, a message whose reset already passed moved
        to tomorrow and kept reading as a live block, which re-paused the governor for hours.
        """
        match = _RESET_TEXT.search(self.text)
        if not match:
            return None
        hour = int(match.group(3)) % 12
        minute = int(match.group(4) or 0)
        if match.group(5).lower() == "p":
            hour += 12
        zone = None
        if match.group(6):
            try:
                from zoneinfo import ZoneInfo
                zone = ZoneInfo(match.group(6).strip())
            except Exception:
                zone = None
        reference = _parse_stamp(self.at) or now or datetime.now(timezone.utc)
        local = reference.astimezone(zone) if zone else reference.astimezone()
        month = _MONTHS.get((match.group(1) or "").lower())
        if month and match.group(2):
            try:
                target = local.replace(month=month, day=int(match.group(2)), hour=hour,
                                       minute=minute, second=0, microsecond=0)
            except ValueError:
                return None
            if target < local - timedelta(days=1):
                # "Jan 2" written on Dec 30 is next year's.
                target = target.replace(year=target.year + 1)
            return target
        target = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= local:
            target += timedelta(days=1)
        return target


def _parse_stamp(value: object) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _text_of(message: object) -> str:
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return " ".join(
        str(block.get("text") or "") for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )


def detect_limit(
    transcript_path: Optional[str],
    *,
    tail_bytes: int = TAIL_BYTES,
    max_age_s: float = MAX_AGE_S,
    now: Optional[datetime] = None,
) -> Optional[ObservedLimit]:
    """Most recent limit record in the tail of the transcript, or None.

    Only the tail is read: the live transcript is 9 MB and this runs on every tool call.
    """
    if not transcript_path or not os.path.isfile(transcript_path):
        return None
    try:
        with open(transcript_path, "rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            handle.seek(max(0, size - max(1024, tail_bytes)))
            chunk = handle.read()
    except OSError:
        return None
    reference = now or datetime.now(timezone.utc)
    found: Optional[ObservedLimit] = None
    for raw in chunk.split(b"\n"):
        if b"limit" not in raw:
            continue
        try:
            record = json.loads(raw.decode("utf-8", "replace"))
        except (ValueError, UnicodeDecodeError):
            # The seek lands mid-line, and a half record is expected, not exceptional.
            continue
        if not isinstance(record, dict) or not record.get("isApiErrorMessage"):
            continue
        message = record.get("message")
        if not isinstance(message, dict) or str(message.get("model")) != SYNTHETIC_MODEL:
            continue
        text = _text_of(message)
        if not _LIMIT_TEXT.search(text):
            continue
        stamp = _parse_stamp(record.get("timestamp"))
        if max_age_s and stamp is not None and (reference - stamp).total_seconds() > max_age_s:
            continue
        found = ObservedLimit(str(record.get("uuid") or ""), record.get("timestamp"), text)
    return found


def enforce_observed_limit(
    transcript_path: Optional[str],
    *,
    store=None,
    config: Optional[GovernorConfig] = None,
    now: Optional[datetime] = None,
) -> bool:
    """Forces the pause when Claude Code has already blocked. Returns whether it acted.

    First-hand evidence outranks telemetry: if the API is stale, rounded, rate-limited or
    simply wrong, the block still happened. The watermark is what makes this safe to call on
    every tool call — without it a single message would re-pause immediately after every
    legitimate resume, forever.
    """
    config = config or load_config()
    if store is None:
        from .state_store import GlobalPauseStateStore
        store = GlobalPauseStateStore(config)
    observed = detect_limit(transcript_path, now=now)
    if observed is None:
        return False
    state = store.read()
    if state.override_active():
        # The owner took this decision back explicitly and on the record.
        return False
    marker = observed.uuid or observed.at or ""
    if marker and state.observed_limit_marker == marker:
        return False
    reference = now or datetime.now(timezone.utc)
    reset = observed.reset_at(reference)
    if reset is not None and reset <= reference:
        # The block it announced is already over. Old records stay in the tail for hours.
        return False
    # Time watermark: the marker alone is one uuid, and each concurrent session carries its
    # own copy of the same limit. A record no newer than the last one acted on is that copy.
    stamp = _parse_stamp(observed.at)
    seen = _parse_stamp(state.observed_limit_at)
    if stamp is not None and seen is not None and stamp <= seen:
        return False
    store.mark_observed_limit(
        marker,
        reset_at=reset.astimezone(timezone.utc).isoformat() if reset else None,
        text=observed.text[:200],
        at=observed.at,
    )
    return True
