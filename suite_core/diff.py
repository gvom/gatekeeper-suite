"""Pure installation diff computation used by visual/plain UI and dry-run."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, Sequence

_SECRET_MARKERS = ("TOKEN", "SECRET", "PASSWORD", "API_KEY", "CREDENTIAL")


@dataclass
class InstallationDiff:
    hooks_added: list[str] = field(default_factory=list)
    hooks_removed: list[str] = field(default_factory=list)
    env_added: list[str] = field(default_factory=list)
    env_changed: list[str] = field(default_factory=list)
    env_removed: list[str] = field(default_factory=list)
    files_written: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def compute_env_diff(existing: Dict[str, str], desired: Dict[str, str], managed_keys: Iterable[str], replace: bool) -> tuple[list[str], list[str], list[str]]:
    managed = set(managed_keys)
    added, changed, removed = [], [], []
    for key, value in desired.items():
        if key not in managed or not str(value).strip():
            continue
        if key not in existing:
            added.append(key)
        elif str(existing[key]) != str(value):
            changed.append(key)
    if replace:
        removed.extend(sorted(key for key in existing if key in managed and key not in desired))
    return sorted(added), sorted(changed), sorted(removed)
