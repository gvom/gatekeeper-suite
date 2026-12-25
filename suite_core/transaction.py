"""Journaled installation transaction with rollback support."""
from __future__ import annotations

import os
import shutil
import time
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional, Union

from .constants import TRANSACTION_DIRNAME
from .paths import atomic_write_json, load_json, secure_permissions, suite_dir


@dataclass
class JournalEntry:
    action: str
    target: str
    backup: Optional[str] = None
    existed: bool = False


@dataclass
class TransactionJournal:
    transaction_id: str
    status: str = "pending"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None
    entries: List[JournalEntry] = field(default_factory=list)
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "transactionId": self.transaction_id,
            "status": self.status,
            "createdAt": self.created_at,
            "completedAt": self.completed_at,
            "entries": [entry.__dict__ for entry in self.entries],
            "error": self.error,
        }


class InstallationTransaction:
    def __init__(self, root: Optional[Union[os.PathLike[str], str]] = None):
        tx_root = Path(root) if root else suite_dir() / TRANSACTION_DIRNAME
        self.id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        self.directory = tx_root / self.id
        self.backup_dir = self.directory / "backup"
        self.journal_path = self.directory / "journal.json"
        self.journal = TransactionJournal(self.id)
        self._closed = False
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self._persist()

    def _persist(self) -> None:
        atomic_write_json(self.journal_path, self.journal.to_dict())

    def _backup_target(self, target: Path) -> Optional[Path]:
        if not target.exists():
            return None
        slot = self.backup_dir / f"{len(self.journal.entries):04d}-{target.name}"
        if target.is_dir():
            shutil.copytree(target, slot)
        else:
            slot.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, slot)
            secure_permissions(slot)
        return slot

    def copy_file(self, source: Union[os.PathLike[str], str], target: Union[os.PathLike[str], str]) -> Path:
        src = Path(source)
        dst = Path(target)
        backup = self._backup_target(dst)
        entry = JournalEntry("copy_file", str(dst), str(backup) if backup else None, dst.exists())
        self.journal.entries.append(entry)
        self._persist()
        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=str(dst.parent), prefix=f".{dst.name}-", suffix=".tmp")
        os.close(fd)
        temp = Path(temp_name)
        try:
            shutil.copy2(src, temp)
            os.replace(temp, dst)
        finally:
            temp.unlink(missing_ok=True)
        return dst

    def write_bytes(self, target: Union[os.PathLike[str], str], data: bytes, mode: int = 0o600) -> Path:
        dst = Path(target)
        backup = self._backup_target(dst)
        self.journal.entries.append(JournalEntry("write_file", str(dst), str(backup) if backup else None, dst.exists()))
        self._persist()
        dst.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(dir=str(dst.parent), prefix=f".{dst.name}-", suffix=".tmp")
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            secure_permissions(temp, mode)
            os.replace(temp, dst)
            secure_permissions(dst, mode)
        finally:
            temp.unlink(missing_ok=True)
        return dst

    def delete(self, target: Union[os.PathLike[str], str]) -> None:
        dst = Path(target)
        backup = self._backup_target(dst)
        self.journal.entries.append(JournalEntry("delete", str(dst), str(backup) if backup else None, dst.exists()))
        self._persist()
        if dst.is_dir():
            shutil.rmtree(dst)
        else:
            dst.unlink(missing_ok=True)

    def run(self, description: str, action: Callable[[], None], rollback: Optional[Callable[[], None]] = None) -> None:
        self.journal.entries.append(JournalEntry("command", description))
        self._persist()
        try:
            action()
        except BaseException:
            if rollback:
                try:
                    rollback()
                except Exception:
                    pass
            raise

    def commit(self) -> None:
        self.journal.status = "committed"
        self.journal.completed_at = datetime.now(timezone.utc).isoformat()
        self._persist()
        self._closed = True

    def rollback(self, error: Optional[str] = None) -> None:
        for entry in reversed(self.journal.entries):
            if entry.action not in {"copy_file", "write_file", "delete"}:
                continue
            target = Path(entry.target)
            try:
                if entry.backup:
                    backup = Path(entry.backup)
                    if target.is_dir():
                        shutil.rmtree(target, ignore_errors=True)
                    else:
                        target.unlink(missing_ok=True)
                    if backup.is_dir():
                        shutil.copytree(backup, target)
                    elif backup.exists():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(backup, target)
                elif not entry.existed:
                    if target.is_dir():
                        shutil.rmtree(target, ignore_errors=True)
                    else:
                        target.unlink(missing_ok=True)
            except OSError:
                pass
        self.journal.status = "rolled_back"
        self.journal.error = error
        self.journal.completed_at = datetime.now(timezone.utc).isoformat()
        self._persist()
        self._closed = True

    def __enter__(self) -> "InstallationTransaction":
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        if exc is not None and not self._closed:
            self.rollback(str(exc))
        elif not self._closed:
            self.commit()
        return False


KEEP_TRANSACTIONS = 5
_UNFINISHED_GRACE_S = 7 * 86400


def prune_transactions(root: Optional[Union[os.PathLike[str], str]] = None, *,
                       keep: int = KEEP_TRANSACTIONS) -> int:
    """Drop old installation backups; `rollback` needs only the newest committed one.

    The newest `keep` committed transactions stay, and so does an unfinished one from the last week.
    A folder without a readable journal is not ours to delete."""
    tx_root = Path(root) if root else suite_dir() / TRANSACTION_DIRNAME
    committed, removable = [], []
    try:
        folders = sorted((d for d in tx_root.iterdir() if d.is_dir() and not d.is_symlink()), reverse=True)
    except OSError:
        return 0
    for folder in folders:
        data = load_json(folder / "journal.json", {})
        status = data.get("status") if isinstance(data, dict) else None
        if status == "committed":
            committed.append(folder)
        elif status == "rolled_back":
            removable.append(folder)
        elif status == "pending":
            try:
                if time.time() - (folder / "journal.json").stat().st_mtime > _UNFINISHED_GRACE_S:
                    removable.append(folder)
            except OSError:
                pass
    removed = 0
    for folder in committed[max(1, keep):] + removable:
        shutil.rmtree(folder, ignore_errors=True)
        removed += not folder.exists()
    return removed


def latest_committed_transaction(root: Optional[Union[os.PathLike[str], str]] = None) -> Optional[Path]:
    tx_root = Path(root) if root else suite_dir() / TRANSACTION_DIRNAME
    candidates = []
    if tx_root.is_dir():
        for directory in tx_root.iterdir():
            data = load_json(directory / "journal.json", {})
            if data.get("status") == "committed":
                candidates.append(directory)
    return sorted(candidates)[-1] if candidates else None


def rollback_transaction(directory: Union[os.PathLike[str], str]) -> bool:
    """Restore filesystem entries from a persisted committed transaction."""
    root = Path(directory)
    data = load_json(root / "journal.json", {})
    if not isinstance(data, dict) or data.get("status") not in {"committed", "pending"}:
        return False
    entries = [JournalEntry(**entry) for entry in data.get("entries", []) if isinstance(entry, dict)]
    for entry in reversed(entries):
        if entry.action not in {"copy_file", "write_file", "delete"}:
            continue
        target = Path(entry.target)
        try:
            if entry.backup:
                backup = Path(entry.backup)
                if target.is_dir():
                    shutil.rmtree(target, ignore_errors=True)
                else:
                    target.unlink(missing_ok=True)
                if backup.is_dir():
                    shutil.copytree(backup, target)
                elif backup.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backup, target)
            elif not entry.existed:
                if target.is_dir():
                    shutil.rmtree(target, ignore_errors=True)
                else:
                    target.unlink(missing_ok=True)
        except OSError:
            return False
    data["status"] = "rolled_back"
    data["completedAt"] = datetime.now(timezone.utc).isoformat()
    atomic_write_json(root / "journal.json", data)
    return True
