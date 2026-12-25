"""Notification preferences shared by runtime, installer, and administrative CLI."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from .paths import atomic_write_json, load_json, suite_dir


OFF, SOUND, SILENT, HOLD = "off", "sound", "silent", "hold"
SUGGESTIONS_EVENT = "suggestions"


@dataclass(frozen=True)
class NotificationPreferences:
    pause: bool = True
    resume: bool = True
    recovery: bool = True
    heartbeat: bool = True
    completion: bool = True
    quiet_start: Optional[int] = None
    quiet_end: Optional[int] = None

    @classmethod
    def from_env(cls) -> "NotificationPreferences":
        def flag(name: str, default: bool) -> bool:
            raw = os.getenv(name)
            return default if raw is None else raw.strip().lower() in {"1", "true", "yes", "on"}
        def hour(name: str) -> Optional[int]:
            try:
                value = int(os.getenv(name, ""))
                return value if 0 <= value <= 23 else None
            except ValueError:
                return None
        return cls(
            pause=flag("GATEKEEPER_NOTIFY_PAUSE", True),
            resume=flag("GATEKEEPER_NOTIFY_RESUME", True),
            recovery=flag("GATEKEEPER_NOTIFY_RECOVERY", True),
            heartbeat=flag("GATEKEEPER_NOTIFY_HEARTBEAT", True),
            completion=flag("GATEKEEPER_NOTIFY_COMPLETION", True),
            quiet_start=hour("GATEKEEPER_NOTIFY_QUIET_START"),
            quiet_end=hour("GATEKEEPER_NOTIFY_QUIET_END"),
        )

    @classmethod
    def from_dict(cls, payload: dict) -> "NotificationPreferences":
        def optional_hour(name: str) -> Optional[int]:
            value = payload.get(name)
            if value is None or value == "":
                return None
            try:
                parsed = int(value)
            except (TypeError, ValueError):
                return None
            return parsed if 0 <= parsed <= 23 else None
        return cls(
            pause=bool(payload.get("pause", True)),
            resume=bool(payload.get("resume", True)),
            recovery=bool(payload.get("recovery", True)),
            heartbeat=bool(payload.get("heartbeat", True)),
            completion=bool(payload.get("completion", True)),
            quiet_start=optional_hour("quietStart"),
            quiet_end=optional_hour("quietEnd"),
        )

    def to_dict(self) -> dict:
        return {
            "pause": self.pause,
            "resume": self.resume,
            "recovery": self.recovery,
            "heartbeat": self.heartbeat,
            "completion": self.completion,
            "quietStart": self.quiet_start,
            "quietEnd": self.quiet_end,
        }

    def in_quiet_hours(self, now: Optional[datetime] = None) -> bool:
        if self.quiet_start is None or self.quiet_end is None:
            return False
        hour = (now or datetime.now()).hour
        if self.quiet_start == self.quiet_end:
            return True
        if self.quiet_start < self.quiet_end:
            return self.quiet_start <= hour < self.quiet_end
        return hour >= self.quiet_start or hour < self.quiet_end

    def allows(self, event: str, *, critical: bool = False) -> bool:
        """O dono quer este aviso? O horário é outra pergunta: ver `delivery`."""
        return critical or bool(getattr(self, event, True))

    def delivery(self, event: str, *, critical: bool = False, now: Optional[datetime] = None) -> str:
        """Como entregar: OFF, SOUND, SILENT ou HOLD (guardar para o resumo).

        O que espera resposta (`critical`) nunca é guardado. Silêncio o dia inteiro não tem hora de
        entregar o resumo, então ali o aviso sai na hora, sem som.
        """
        if not self.allows(event, critical=critical):
            return OFF
        if not self.in_quiet_hours(now):
            return SOUND
        return SILENT if critical or self.quiet_start == self.quiet_end else HOLD


_FIELD_OF = {"GATEKEEPER_NOTIFY_QUIET_START": "quietStart", "GATEKEEPER_NOTIFY_QUIET_END": "quietEnd"}


def field_of(key: str) -> str:
    """Campo do `notifications.json` que guarda a chave de configuração."""
    return _FIELD_OF.get(key) or key.removeprefix("GATEKEEPER_NOTIFY_").lower()


def stored_text(value: object) -> str:
    """Valor do arquivo no formato de texto da configuração (hora ausente = vazio)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return "" if value is None else str(value)


class NotificationPreferenceStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else suite_dir() / "notifications.json"

    def load(self) -> NotificationPreferences:
        payload = load_json(self.path, {})
        if isinstance(payload, dict) and payload:
            return NotificationPreferences.from_dict(payload)
        return NotificationPreferences.from_env()

    def save(self, preferences: NotificationPreferences) -> None:
        atomic_write_json(self.path, preferences.to_dict(), mode=0o600)


def quiet_now() -> bool:
    try:
        return NotificationPreferenceStore().load().in_quiet_hours()
    except Exception:
        return False
