"""Per-project Gatekeeper policy overrides.

A project may contain ``.gatekeeper-suite.json``. Only non-secret policy settings are
accepted; the nearest file from the working directory to the filesystem root wins.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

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

    def to_dict(self) -> dict:
        return {
            "schemaVersion": 1,
            "gatekeeper": {
                "floor": self.floor,
                "autonomous": self.autonomous,
                "profile": self.profile,
            },
        }


def find_policy(start: Optional[str] = None) -> Optional[Path]:
    raw = start or os.getenv("GATEKEEPER_PROJECT_CWD") or os.getcwd()
    current = Path(raw).expanduser().resolve()
    if current.is_file():
        current = current.parent
    for directory in (current, *current.parents):
        candidate = directory / POLICY_FILENAME
        if candidate.is_file():
            return candidate
    return None


def load_project_policy(start: Optional[str] = None) -> Optional[ProjectPolicy]:
    path = find_policy(start)
    if path is None:
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    gatekeeper = payload.get("gatekeeper", payload) if isinstance(payload, dict) else {}
    if not isinstance(gatekeeper, dict):
        return None
    floor = str(gatekeeper.get("floor") or "").lower() or None
    floor = LEGACY_FLOORS.get(floor, floor) if floor else None
    if floor not in VALID_FLOORS:
        floor = None
    autonomous = gatekeeper.get("autonomous")
    if not isinstance(autonomous, bool):
        autonomous = None
    profile = str(gatekeeper.get("profile") or "").strip() or None
    return ProjectPolicy(path=path, floor=floor, autonomous=autonomous, profile=profile)


def project_floor(start: Optional[str] = None) -> Optional[str]:
    policy = load_project_policy(start)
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
