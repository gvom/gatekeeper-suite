"""Idempotent migrations from legacy gatekeeper-suite installations."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from .constants import SCHEMA_VERSION
from .manifest import ManifestStore
from .paths import hooks_dir, load_json, settings_path
from .recovery_journal import RecoveryJournal
from .secrets import SecretStore, is_secret_name
from .transaction import InstallationTransaction


@dataclass
class MigrationResult:
    actions: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.actions)

    def to_dict(self) -> dict:
        return {"changed": self.changed, "actions": list(self.actions), "warnings": list(self.warnings)}


def _enabled_components(settings: dict) -> tuple[str, ...]:
    from .observability import policy_hooks
    # No modo hardened os ganchos ficam na politica gerenciada, nao no settings.json.
    rendered = json.dumps([settings, policy_hooks()])
    components = []
    if "gatekeeper.py" in rendered:
        components.append("gatekeeper")
    if "governor_barrier.py" in rendered:
        components.append("governor")
    return tuple(components)


def _runtime_files(components: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    root = hooks_dir()
    if "gatekeeper" in components:
        files.append(root / "gatekeeper.py")
    if "governor" in components:
        files.extend(root / name for name in (
            "governor_barrier.py", "governor_monitor_start.py", "governor_inflight_end.py",
        ))
        package = root / "governor"
        if package.is_dir():
            files.extend(path for path in package.rglob("*.py") if path.is_file())
    core = root / "suite_core"
    if core.is_dir():
        files.extend(path for path in core.rglob("*.py") if path.is_file())
    return files


def _migrate_secrets(settings: dict, result: MigrationResult, transaction: InstallationTransaction) -> bool:
    env = settings.get("env") if isinstance(settings, dict) else None
    if not isinstance(env, dict):
        return False
    secret_values = {
        str(key): str(value)
        for key, value in env.items()
        if is_secret_name(str(key)) and value is not None and str(value).strip()
    }
    if not secret_values:
        return False
    store = SecretStore()
    current = store.read()
    current.update(secret_values)
    store.write(current, transaction=transaction)
    for key in secret_values:
        env.pop(key, None)
    result.actions.append(f"moved {len(secret_values)} secret value(s) out of settings.json")
    return True


def _migrate_legacy_checkpoint(result: MigrationResult) -> None:
    # Legacy location is inferred by RecoveryJournal through GOVERNOR_CHECKPOINT_PATH;
    # default to the normal governor directory when no override exists.
    from .paths import governor_dir
    legacy = governor_dir() / "checkpoint.json"
    payload = load_json(legacy)
    if not isinstance(payload, dict) or not payload.get("sessionId"):
        return
    journal = RecoveryJournal()
    existing = [record for record in journal.list() if record.session_id == payload.get("sessionId") and record.paused_at == payload.get("pausedAt")]
    if existing:
        return
    record = journal.create(
        session_id=payload.get("sessionId"),
        tool=((payload.get("blockedExecutions") or [{}])[0].get("tool") or "unknown"),
        transcript_path=payload.get("transcriptPath"),
        repository=payload.get("repository") or {},
        pause_reason=str(payload.get("pauseReason") or "usage_limit"),
    )
    status = str(payload.get("status") or "waiting")
    journal.update(record.record_id, status if status in {"waiting", "abandoned", "resumed"} else "waiting")
    result.actions.append("imported the legacy recovery checkpoint into the concurrent journal")


def _needs_migration(settings: dict, components: tuple[str, ...]) -> bool:
    """Falso quando nada mudaria: cada transação aberta deixa uma pasta de registro no disco."""
    env = settings.get("env")
    if isinstance(env, dict) and any(is_secret_name(str(k)) and str(v or "").strip() for k, v in env.items()):
        return True
    manifest = ManifestStore().read()
    return manifest is None or manifest.schema_version < SCHEMA_VERSION or bool(components and not manifest.files)


def migrate_installation(*, origin: str = "python") -> MigrationResult:
    result = MigrationResult()
    path = settings_path()
    settings = load_json(path, {})
    if not isinstance(settings, dict):
        settings = {}
        result.warnings.append("settings.json was not a JSON object; it was not rewritten")

    components = _enabled_components(settings)
    if not _needs_migration(settings, components):
        _migrate_legacy_checkpoint(result)
        return result
    with InstallationTransaction() as transaction:
        changed_settings = _migrate_secrets(settings, result, transaction)
        if changed_settings:
            backup = path.with_suffix(path.suffix + ".pre-v2-migration.bak")
            if path.exists() and not backup.exists():
                transaction.copy_file(path, backup)
            transaction.write_bytes(
                path,
                (json.dumps(settings, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                mode=0o600,
            )

        manifest_store = ManifestStore()
        manifest = manifest_store.read()
        if manifest is None:
            manifest_store.create(
                components, _runtime_files(components), origin=origin, transaction=transaction,
            )
            result.actions.append("created the installation manifest")
        elif manifest.schema_version < SCHEMA_VERSION:
            manifest.schema_version = SCHEMA_VERSION
            manifest_store.write(manifest, transaction=transaction)
            result.actions.append(f"migrated manifest schema to {SCHEMA_VERSION}")
        elif components and not manifest.files:
            manifest_store.create(
                components, _runtime_files(components), origin=manifest.origin,
                transaction=transaction,
            )
            result.actions.append("refreshed manifest file hashes")

    # Journal import is independent and idempotent. Run it only after the filesystem
    # migration commits so a failure cannot leave settings/manifest half-migrated.
    _migrate_legacy_checkpoint(result)
    return result
