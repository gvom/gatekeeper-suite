"""Versioned reusable configuration profiles without secrets."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Optional, Union

from .constants import PROFILE_DIRNAME, SCHEMA_VERSION
from .paths import atomic_write_json, load_json, suite_dir

_SECRET = re.compile(r"(?:TOKEN|SECRET|PASSWORD|API_KEY|ACCESS_KEY|CREDENTIAL)", re.I)
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


@dataclass
class Profile:
    name: str
    components: tuple[str, ...]
    env: Dict[str, str]
    schema_version: int = SCHEMA_VERSION
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "schemaVersion": self.schema_version,
            "components": list(self.components),
            "env": self.env,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Profile":
        return cls(
            name=str(data["name"]),
            components=tuple(data.get("components") or ()),
            env={str(k): str(v) for k, v in (data.get("env") or {}).items()},
            schema_version=int(data.get("schemaVersion", 1)),
            created_at=str(data.get("createdAt") or datetime.now(timezone.utc).isoformat()),
            updated_at=str(data.get("updatedAt") or datetime.now(timezone.utc).isoformat()),
        )


class ProfileStore:
    def __init__(self, directory: Optional[Union[os.PathLike[str], str]] = None):
        self.directory = Path(directory) if directory else suite_dir() / PROFILE_DIRNAME

    @staticmethod
    def sanitized_env(env: Dict[str, str]) -> Dict[str, str]:
        return {key: value for key, value in env.items() if not _SECRET.search(key)}

    def _path(self, name: str) -> Path:
        if not _NAME.match(name):
            raise ValueError("profile name may contain letters, numbers, dot, dash, and underscore")
        return self.directory / f"{name}.json"

    def save(self, name: str, components: Iterable[str], env: Dict[str, str]) -> Profile:
        path = self._path(name)
        previous = self.load(name)
        now = datetime.now(timezone.utc).isoformat()
        profile = Profile(
            name=name,
            components=tuple(components),
            env=self.sanitized_env(env),
            created_at=previous.created_at if previous else now,
            updated_at=now,
        )
        atomic_write_json(path, profile.to_dict())
        return profile

    def load(self, name: str) -> Optional[Profile]:
        data = load_json(self._path(name))
        return Profile.from_dict(data) if isinstance(data, dict) else None

    def list(self) -> list[Profile]:
        if not self.directory.is_dir():
            return []
        profiles = []
        for path in sorted(self.directory.glob("*.json")):
            data = load_json(path)
            if isinstance(data, dict):
                try:
                    profiles.append(Profile.from_dict(data))
                except (KeyError, TypeError, ValueError):
                    continue
        return profiles

    def delete(self, name: str) -> bool:
        path = self._path(name)
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return False

    def export(self, name: str, target: Union[os.PathLike[str], str]) -> Path:
        profile = self.load(name)
        if not profile:
            raise FileNotFoundError(name)
        destination = Path(target)
        atomic_write_json(destination, profile.to_dict(), mode=0o644)
        return destination

    def import_file(self, source: Union[os.PathLike[str], str], name: Optional[str] = None) -> Profile:
        data = load_json(source)
        if not isinstance(data, dict):
            raise ValueError("invalid profile file")
        profile = Profile.from_dict(data)
        return self.save(name or profile.name, profile.components, profile.env)
