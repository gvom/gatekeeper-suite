"""Small cross-process lease files for serialized external interactions."""
from __future__ import annotations

import json
import os
import time
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Callable, Optional

from .paths import suite_dir


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


class FileLease(AbstractContextManager):
    """Exclusive, stale-recoverable lock implemented with O_EXCL.

    It is intended for low-frequency setup and Telegram polling operations, not for
    high-throughput synchronization.
    """

    def __init__(
        self,
        name: str,
        *,
        directory: Optional[Path] = None,
        stale_after: float = 600.0,
        poll_interval: float = 0.1,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.path = (directory or suite_dir()) / f"{name}.lock"
        self.stale_after = max(1.0, float(stale_after))
        self.poll_interval = max(0.01, float(poll_interval))
        self.clock = clock
        self.sleep = sleep
        self.acquired = False

    def _payload(self) -> dict:
        return {"pid": os.getpid(), "createdAt": self.clock()}

    def _stale(self) -> bool:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            pid = int(data.get("pid", 0) or 0)
            created = float(data.get("createdAt", 0) or 0)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return True
        return (self.clock() - created) >= self.stale_after or not _pid_alive(pid)

    def _try_once(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            if self._stale():
                try:
                    self.path.unlink()
                except OSError:
                    return False
                return self._try_once()
            return False
        try:
            os.write(fd, json.dumps(self._payload()).encode("utf-8"))
        finally:
            os.close(fd)
        self.acquired = True
        return True

    def acquire(self, timeout: float = 0.0) -> bool:
        deadline = self.clock() + max(0.0, float(timeout))
        while True:
            if self._try_once():
                return True
            if self.clock() >= deadline:
                return False
            self.sleep(min(self.poll_interval, max(0.0, deadline - self.clock())))

    def release(self) -> None:
        if not self.acquired:
            return
        try:
            current = json.loads(self.path.read_text(encoding="utf-8"))
            if int(current.get("pid", 0) or 0) == os.getpid():
                self.path.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        self.acquired = False

    def __enter__(self) -> "FileLease":
        if not self.acquire():
            raise TimeoutError(f"could not acquire lease {self.path}")
        return self

    def __exit__(self, *_exc) -> None:
        self.release()
