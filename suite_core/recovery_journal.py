"""Concurrent recovery journal: one checkpoint per blocked execution."""
from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Union

from .constants import RECOVERY_DIRNAME
from .paths import atomic_write_json, governor_dir, load_json

_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")
TERMINAL_STATUSES = {"resumed", "notified", "dismissed"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe(value: object, fallback: str) -> str:
    rendered = _SAFE.sub("-", str(value or "")).strip("-.")
    return rendered[:80] or fallback


@dataclass
class RecoveryRecord:
    record_id: str
    session_id: Optional[str]
    status: str
    paused_at: str
    updated_at: str
    tool: str
    transcript_path: Optional[str] = None
    repository: Optional[dict] = None
    pause_reason: str = "usage_limit"
    command_hint: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "recordId": self.record_id,
            "sessionId": self.session_id,
            "status": self.status,
            "pausedAt": self.paused_at,
            "updatedAt": self.updated_at,
            "tool": self.tool,
            "transcriptPath": self.transcript_path,
            "repository": self.repository or {},
            "pauseReason": self.pause_reason,
            "commandHint": self.command_hint,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RecoveryRecord":
        return cls(
            record_id=str(data["recordId"]),
            session_id=data.get("sessionId"),
            status=str(data.get("status", "waiting")),
            paused_at=str(data.get("pausedAt") or _now()),
            updated_at=str(data.get("updatedAt") or _now()),
            tool=str(data.get("tool") or "unknown"),
            transcript_path=data.get("transcriptPath"),
            repository=data.get("repository") or {},
            pause_reason=str(data.get("pauseReason") or "usage_limit"),
            command_hint=data.get("commandHint"),
        )


class RecoveryJournal:
    def __init__(self, directory: Optional[Union[os.PathLike[str], str]] = None):
        if directory is not None:
            self.directory = Path(directory)
        elif os.getenv("GOVERNOR_RECOVERY_DIR_PATH"):
            self.directory = Path(os.path.expanduser(os.environ["GOVERNOR_RECOVERY_DIR_PATH"])).resolve()
        elif os.getenv("GOVERNOR_CHECKPOINT_PATH"):
            self.directory = Path(os.path.expanduser(os.environ["GOVERNOR_CHECKPOINT_PATH"])).resolve().parent / RECOVERY_DIRNAME
        else:
            self.directory = governor_dir() / RECOVERY_DIRNAME

    def create(
        self,
        *,
        session_id: Optional[str],
        tool: str,
        transcript_path: Optional[str] = None,
        repository: Optional[dict] = None,
        pause_reason: str = "usage_limit",
    ) -> RecoveryRecord:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        record_id = f"{stamp}-{_safe(session_id, 'session')}-{secrets.token_hex(3)}"
        record = RecoveryRecord(
            record_id=record_id,
            session_id=session_id,
            status="waiting",
            paused_at=_now(),
            updated_at=_now(),
            tool=tool,
            transcript_path=transcript_path,
            repository=repository or {},
            pause_reason=pause_reason,
        )
        self.write(record)
        return record

    def path(self, record_id: str) -> Path:
        return self.directory / f"{_safe(record_id, 'record')}.json"

    def write(self, record: RecoveryRecord) -> RecoveryRecord:
        record.updated_at = _now()
        atomic_write_json(self.path(record.record_id), record.to_dict())
        return record

    def read(self, record_id: str) -> Optional[RecoveryRecord]:
        data = load_json(self.path(record_id))
        return RecoveryRecord.from_dict(data) if isinstance(data, dict) else None

    def update(self, record_id: str, status: str, command_hint: Optional[str] = None) -> Optional[RecoveryRecord]:
        record = self.read(record_id)
        if not record:
            return None
        record.status = status
        if command_hint is not None:
            record.command_hint = command_hint
        return self.write(record)

    def list(self, statuses: Optional[Iterable[str]] = None) -> list[RecoveryRecord]:
        if not self.directory.is_dir():
            return []
        accepted = set(statuses or ())
        records = []
        for path in sorted(self.directory.glob("*.json")):
            data = load_json(path)
            if not isinstance(data, dict):
                continue
            try:
                record = RecoveryRecord.from_dict(data)
            except (KeyError, TypeError, ValueError):
                continue
            if not accepted or record.status in accepted:
                records.append(record)
        return records

    def pending(self) -> list[RecoveryRecord]:
        return self.list({"waiting", "abandoned"})

    def mark_all_abandoned(self) -> list[RecoveryRecord]:
        updated = []
        for record in self.list({"waiting"}):
            changed = self.update(record.record_id, "abandoned")
            if changed:
                updated.append(changed)
        return updated

    def prune(self, keep: int = 100) -> int:
        terminal = self.list(TERMINAL_STATUSES)
        removable = terminal[:-keep] if keep >= 0 else terminal
        removed = 0
        for record in removable:
            try:
                self.path(record.record_id).unlink()
                removed += 1
            except OSError:
                pass
        return removed
