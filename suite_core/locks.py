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


def pid_reused(pid: int, written_file) -> bool:
    """True quando o processo `pid` nasceu DEPOIS de `written_file` ser gravado: o pid anotado ali
    ja e de outro programa (GATE-20261222-02, comum apos um reboot).

    Na duvida, False: quem chama continua valendo-se so de `pid_alive`. Fora do Windows tambem e
    False, porque o instante de criacao nao e lido la.
    """
    if os.name != "nt":
        return False
    try:
        from .session_registry import _windows_creation_filetime
        criado = _windows_creation_filetime(pid)
        if not criado:
            return False
        nasceu = criado / 10_000_000 - 11_644_473_600  # FILETIME (1601, 100 ns) -> epoch
        return nasceu > os.stat(written_file).st_mtime + 5.0
    except Exception:
        return False


def just_created(path) -> bool:
    """Lock sem dono legivel, mas novo: quem o criou ainda vai gravar o pid."""
    try:
        return time.time() - os.stat(path).st_mtime < 5.0
    except OSError:
        return False


def take_over(path, still_stale: Callable[[], bool]) -> bool:
    """Removes an abandoned lock file. Only one process at a time, and only after checking again.

    Two processes that both saw the old lock used to unlink it one after the other, and the second
    unlink removed the lock the first one had just created: both ended up holding it.
    """
    guard = f"{path}.steal"
    try:
        os.close(os.open(guard, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    except FileExistsError:
        if not just_created(guard):  # who was taking it over died half way
            try:
                os.unlink(guard)
            except OSError:
                pass
        return False
    except OSError:
        return False
    try:
        if not still_stale():
            return False
        os.unlink(path)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False
    finally:
        try:
            os.unlink(guard)
        except OSError:
            pass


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
            return not just_created(self.path)
        return (self.clock() - created) >= self.stale_after or not _pid_alive(pid)

    def _try_once(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            if self._stale() and take_over(self.path, self._stale):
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

    def renew(self) -> bool:
        """Reestampa ``createdAt`` do lease que ESTE processo detém. Devolve se renovou.

        Existe para portadores de vida longa (ETAPA-B Fase 3: o broker segura ``telegram-poll``
        pela vida inteira): ``_stale()`` considera idade >= ``stale_after`` mesmo com o dono
        vivo, então sem renovação um portador saudável de dez minutos teria o lease roubado por
        um poller legado — exatamente o 409 que o lease existe para impedir. A cadência de
        renovação tem de ser menor que ``stale_after``.

        Só renova o que é nosso: pid diferente no arquivo significa que o lease foi considerado
        stale e tomado por outro processo — reestampar o arquivo alheio seria tomá-lo de volta à
        força, e o estado local passa a refletir a perda. A troca é atômica (``os.replace``) com
        retentativa curta: um leitor de ``_stale()`` com o arquivo aberto não pode fazer a
        renovação falhar à toa no Windows, nem ler JSON pela metade.
        """
        if not self.acquired:
            return False
        try:
            current = json.loads(self.path.read_text(encoding="utf-8"))
            if int(current.get("pid", 0) or 0) != os.getpid():
                self.acquired = False
                return False
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return False
        temp = self.path.with_suffix(".lock.tmp")
        try:
            temp.write_text(json.dumps(self._payload()), encoding="utf-8")
            for tentativa in range(3):
                try:
                    os.replace(temp, self.path)
                    return True
                except OSError:
                    if tentativa == 2:
                        raise
                    self.sleep(0.02)
        except OSError:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            return False
        return False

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
