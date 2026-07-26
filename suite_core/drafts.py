"""Non-secret setup draft persistence."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional, Sequence

from .constants import DRAFT_FILENAME, SCHEMA_VERSION
from .paths import atomic_write_json, load_json, suite_dir
from .profiles import ProfileStore


@dataclass
class SetupDraft:
    step: str = "start"
    mode: str = "custom"
    components: Sequence[str] = field(default_factory=tuple)
    env: Dict[str, str] = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        data = asdict(self)
        data["env"] = ProfileStore.sanitized_env(self.env)
        return data


class DraftStore:
    def __init__(self, path: Optional[Path] = None):
        self.path = path or suite_dir() / DRAFT_FILENAME

    def save(self, draft: SetupDraft) -> SetupDraft:
        draft.updated_at = datetime.now(timezone.utc).isoformat()
        atomic_write_json(self.path, draft.to_dict())
        return draft

    def load(self) -> Optional[SetupDraft]:
        data = load_json(self.path)
        if not isinstance(data, dict):
            return None
        return SetupDraft(
            step=str(data.get("step", "start")),
            mode=str(data.get("mode", "custom")),
            components=tuple(data.get("components") or ()),
            env={str(k): str(v) for k, v in (data.get("env") or {}).items()},
            schema_version=int(data.get("schema_version", data.get("schemaVersion", 1))),
            updated_at=str(data.get("updated_at", data.get("updatedAt", ""))),
        )

    def clear(self) -> bool:
        try:
            self.path.unlink()
            return True
        except FileNotFoundError:
            return False
