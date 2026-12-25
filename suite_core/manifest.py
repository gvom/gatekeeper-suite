"""Installed-version manifest and drift detection."""
from __future__ import annotations

import hashlib
import os
import platform
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, Optional, Sequence, TYPE_CHECKING, Union

if TYPE_CHECKING:
    from .transaction import InstallationTransaction

from .constants import MANIFEST_FILENAME, SCHEMA_VERSION, SUITE_VERSION
from .paths import atomic_write_json, load_json, suite_dir


def file_sha256(path: Union[os.PathLike[str], str]) -> Optional[str]:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


@dataclass
class InstallationManifest:
    version: str = SUITE_VERSION
    schema_version: int = SCHEMA_VERSION
    installed_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    origin: str = "python"
    components: Sequence[str] = field(default_factory=tuple)
    python_executable: str = sys.executable
    python_version: str = platform.python_version()
    platform: str = platform.platform()
    files: Dict[str, str] = field(default_factory=dict)
    settings_backup: Optional[str] = None
    active_profile: Optional[str] = None

    @classmethod
    def from_dict(cls, data: dict) -> "InstallationManifest":
        allowed = {field.name for field in __import__("dataclasses").fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in allowed})

    def to_dict(self) -> dict:
        return asdict(self)


class ManifestStore:
    def __init__(self, path: Optional[Union[os.PathLike[str], str]] = None):
        self.path = Path(path) if path else suite_dir() / MANIFEST_FILENAME

    def read(self) -> Optional[InstallationManifest]:
        data = load_json(self.path)
        return InstallationManifest.from_dict(data) if isinstance(data, dict) else None

    def write(self, manifest: InstallationManifest, transaction: Optional["InstallationTransaction"] = None) -> InstallationManifest:
        import json
        manifest.updated_at = datetime.now(timezone.utc).isoformat()
        if transaction is None:
            atomic_write_json(self.path, manifest.to_dict())
        else:
            payload = json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2).encode("utf-8")
            transaction.write_bytes(self.path, payload, mode=0o600)
        return manifest

    def create(
        self,
        components: Iterable[str],
        installed_files: Iterable[Union[os.PathLike[str], str]],
        *,
        origin: str = "python",
        settings_backup: Optional[str] = None,
        active_profile: Optional[str] = None,
        transaction: Optional["InstallationTransaction"] = None,
    ) -> InstallationManifest:
        base = self.path.parent.parent
        file_map: Dict[str, str] = {}
        for item in installed_files:
            path = Path(item)
            checksum = file_sha256(path)
            if checksum:
                try:
                    name = str(path.relative_to(base))
                except ValueError:
                    name = str(path)
                file_map[name] = checksum
        previous = self.read()
        if not file_map and previous:
            file_map = dict(previous.files)  # só a configuração mudou: os arquivos são os mesmos
        manifest = InstallationManifest(
            installed_at=previous.installed_at if previous else datetime.now(timezone.utc).isoformat(),
            origin=origin,
            components=tuple(sorted(set(components))),
            files=file_map,
            settings_backup=settings_backup,
            active_profile=active_profile,
        )
        return self.write(manifest, transaction=transaction)

    def drift(self, manifest: Optional[InstallationManifest] = None) -> dict:
        current = manifest or self.read()
        if not current:
            return {"manifest_missing": True, "missing": [], "modified": []}
        base = self.path.parent.parent
        missing = []
        modified = []
        for relative, expected in current.files.items():
            path = Path(relative)
            if not path.is_absolute():
                path = base / path
            actual = file_sha256(path)
            if actual is None:
                missing.append(relative)
            elif actual != expected:
                modified.append(relative)
        return {"manifest_missing": False, "missing": missing, "modified": modified}
