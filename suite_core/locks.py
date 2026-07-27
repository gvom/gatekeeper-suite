"""Small cross-process lease files for serialized external interactions."""
from __future__ import annotations

import json
import os
import time
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Callable, Optional

from .paths import suite_dir


_STILL_ACTIVE = 259
_WAIT_OBJECT_0 = 0
_SYNCHRONIZE = 0x00100000
_QUERY_LIMITED_INFORMATION = 0x1000
_ERROR_ACCESS_DENIED = 5

_kernel32 = None


def _load_kernel32():
    """Prototyped kernel32, built once. HANDLE must not be narrowed to a C int."""
    global _kernel32
    if _kernel32 is None:
        import ctypes
        from ctypes import wintypes
        library = ctypes.WinDLL("kernel32", use_last_error=True)
        library.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        library.OpenProcess.restype = wintypes.HANDLE
        library.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        library.GetExitCodeProcess.restype = wintypes.BOOL
        library.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        library.WaitForSingleObject.restype = wintypes.DWORD
        library.CloseHandle.argtypes = (wintypes.HANDLE,)
        library.CloseHandle.restype = wintypes.BOOL
        _kernel32 = library
    return _kernel32


def _pid_alive_nt(pid: int) -> bool:
    """Liveness on Windows, where an exited process stays openable.

    ``OpenProcess`` succeeds against a process that has already terminated — the kernel keeps
    the process object queryable — so a successful open proves nothing on its own. The exit
    code settles it, except that a running process and one that exited with 259 report the
    same value; a zero-timeout wait disambiguates those, which is why ``SYNCHRONIZE`` is
    requested first.
    """
    import ctypes
    from ctypes import wintypes
    kernel32 = _load_kernel32()
    handle = None
    for access in (_SYNCHRONIZE | _QUERY_LIMITED_INFORMATION, _QUERY_LIMITED_INFORMATION):
        handle = kernel32.OpenProcess(access, False, pid)
        if handle:
            break
        # The process exists but is out of reach (higher integrity, other session). Report it
        # alive rather than stealing its lease. Any other error — notably
        # ERROR_INVALID_PARAMETER — means there is no such process.
        if ctypes.get_last_error() == _ERROR_ACCESS_DENIED:
            return True
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        if code.value != _STILL_ACTIVE:
            return False
        # WAIT_FAILED lands here too when SYNCHRONIZE was not granted, keeping the
        # conservative answer that GetExitCodeProcess already implied.
        return kernel32.WaitForSingleObject(handle, 0) != _WAIT_OBJECT_0
    finally:
        kernel32.CloseHandle(handle)


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            return _pid_alive_nt(pid)
        except Exception:
            # An unknown state must not license stealing the lease, so this keeps the
            # pre-fix behaviour: the holder is honoured until its age window elapses.
            return True
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


_pid_alive = pid_alive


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
