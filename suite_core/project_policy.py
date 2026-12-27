"""Per-project Gatekeeper policy overrides.

A project may contain ``.gatekeeper-suite.json``. Only non-secret policy settings are
accepted. Every file from the working directory up to the filesystem root counts, field by field: the
nearest one that sets a field wins, so a nested folder cannot hide a restriction it says nothing about.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

POLICY_FILENAME = ".gatekeeper-suite.json"
VALID_FLOORS = frozenset({"balanced", "open"})
# `strict` saiu em 2026-11-04 (GATE-20261104-03); politicas antigas o leem como balanced.
LEGACY_FLOORS = {"strict": "balanced"}


@dataclass(frozen=True)
class ProjectPolicy:
    path: Path
    floor: Optional[str] = None
    autonomous: Optional[bool] = None
    profile: Optional[str] = None
    # The file exists but does not say what it wants. It then holds the strictest answer:
    # Manual, floor `balanced`. Ignoring it would loosen a project that meant to restrict.
    unreadable: bool = False
    # Content the owner's consent is tied to; empty when the file cannot be read.
    digest: str = ""

    def to_dict(self) -> dict:
        return {
            "schemaVersion": 1,
            "gatekeeper": {
                "floor": self.floor,
                "autonomous": self.autonomous,
                "profile": self.profile,
            },
        }


def _policy_paths(start: Optional[str] = None) -> Iterable[Path]:
    raw = start or os.getenv("GATEKEEPER_PROJECT_CWD") or os.getcwd()
    current = Path(raw).expanduser().resolve()
    if current.is_file():
        current = current.parent
    for directory in (current, *current.parents):
        candidate = directory / POLICY_FILENAME
        if candidate.is_file():
            yield candidate


def find_policy(start: Optional[str] = None) -> Optional[Path]:
    return next(iter(_policy_paths(start)), None)


def load_project_policies(start: Optional[str] = None) -> List[ProjectPolicy]:
    """Every policy that applies to `start`, nearest first."""
    return [read_policy(path) for path in _policy_paths(start)]


def combine(policies: List[ProjectPolicy]) -> Optional[ProjectPolicy]:
    """One policy out of many, nearest first: each field comes from the first file that sets it."""
    if not policies:
        return None
    mode = next((p for p in policies if p.autonomous is not None), None)
    floor = next((p for p in policies if p.floor), None)
    broken = next((p for p in (mode, floor) if p and p.unreadable), None)
    return ProjectPolicy(path=(broken or policies[0]).path, floor=floor.floor if floor else None,
                         autonomous=mode.autonomous if mode else None, unreadable=broken is not None)


def load_project_policy(start: Optional[str] = None) -> Optional[ProjectPolicy]:
    """What the file says. What is in force without the owner's consent: `policy_consent.in_force`."""
    path = find_policy(start)
    return read_policy(path) if path is not None else None


def read_policy(path: Path) -> ProjectPolicy:
    unreadable = ProjectPolicy(path=path, floor="balanced", autonomous=False, unreadable=True)
    try:
        # `utf-8-sig`: PowerShell 5 writes a BOM.
        raw = path.read_bytes()
        payload = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return unreadable
    gatekeeper = payload.get("gatekeeper", payload) if isinstance(payload, dict) else None
    if not isinstance(gatekeeper, dict):
        return unreadable
    floor = str(gatekeeper.get("floor") or "").lower() or None
    floor = LEGACY_FLOORS.get(floor, floor) if floor else None
    autonomous = gatekeeper.get("autonomous")
    if (floor and floor not in VALID_FLOORS) or not isinstance(autonomous, (bool, type(None))):
        return unreadable
    profile = str(gatekeeper.get("profile") or "").strip() or None
    return ProjectPolicy(path=path, floor=floor, autonomous=autonomous, profile=profile,
                         digest=hashlib.sha256(raw).hexdigest())


def project_floor(start: Optional[str] = None) -> Optional[str]:
    from .policy_consent import in_force
    policy = combine([in_force(p) for p in load_project_policies(start)])
    return policy.floor if policy else None


def write_project_policy(directory: str, *, floor: Optional[str], autonomous: Optional[bool], profile: Optional[str]) -> Path:
    root = Path(directory).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    floor = LEGACY_FLOORS.get(floor, floor) if floor else floor
    if floor and floor not in VALID_FLOORS:
        raise ValueError(f"invalid floor: {floor}")
    policy = ProjectPolicy(root / POLICY_FILENAME, floor=floor, autonomous=autonomous, profile=profile)
    policy.path.write_text(json.dumps(policy.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return policy.path
