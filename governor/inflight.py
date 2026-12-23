"""Best-effort FIFO tracker for in-flight tool calls."""
from __future__ import annotations

import hashlib
import os
import time
from typing import Optional, Sequence

from .config import GovernorConfig, load_config


def _tag(session_id: str) -> str:
    """Rotulo da sessao no nome do marcador; vazio quando a chamada nao diz de quem e."""
    texto = str(session_id or "")
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:12] if texto else ""


def _of_session(names: Sequence[str], session_id: str) -> list:
    tag = _tag(session_id)
    # `<inicio>-<pid>-<aleatorio>[-<sessao>]`
    return [n for n in names if (n.split("-")[3:] or [""])[0] == tag]


class InflightTracker:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()
        self._dir = self._config.inflight_dir_path

    def _ensure(self) -> None:
        os.makedirs(self._dir, exist_ok=True)

    def record_start(self, session_id: str = "") -> Optional[str]:
        try:
            self._ensure()
            timestamp = time.time()
            name = f"{timestamp:018.6f}-{os.getpid()}-{os.urandom(4).hex()}"
            if session_id:
                name = f"{name}-{_tag(session_id)}"
            path = os.path.join(self._dir, name)
            with open(path, "x", encoding="utf-8") as handle:
                handle.write(str(timestamp))
            return path
        except Exception:
            return None

    def record_end(self, session_id: str = "") -> None:
        """Encerra a chamada mais antiga DESTA sessao; sem par, a mais antiga sem sessao."""
        try:
            names = sorted(os.listdir(self._dir))
        except OSError:
            return
        for name in _of_session(names, session_id) or _of_session(names, ""):
            try:
                os.remove(os.path.join(self._dir, name))
                return
            except OSError:
                continue

    def total_age_s(self, now: Optional[float] = None, session_id: Optional[str] = None) -> float:
        """Somatorio de quanto tempo o trabalho em voo ja esta rodando.

        O nome do arquivo carrega o timestamp de inicio, entao a idade e observavel sem
        estado extra. E o que permite estimar o custo ja comprometido por uma chamada longa
        em vez de contar 1% fixo por chamada.
        """
        try:
            names = os.listdir(self._dir)
        except OSError:
            return 0.0
        if session_id is not None:
            names = _of_session(names, session_id)
        reference = time.time() if now is None else now
        ttl = self._config.inflight_ttl_ms / 1000.0
        total = 0.0
        for name in names:
            try:
                started = float(name.split("-", 1)[0])
            except (ValueError, IndexError):
                continue
            age = reference - started
            if 0.0 <= age <= ttl:
                total += age
        return total

    def count(self, session_id: Optional[str] = None) -> int:
        """Chamadas em voo: de todas as sessoes, ou so da pedida."""
        try:
            names = os.listdir(self._dir)
        except OSError:
            return 0
        if session_id is not None:
            names = _of_session(names, session_id)
        now = time.time()
        ttl = self._config.inflight_ttl_ms / 1000.0
        count = 0
        for name in names:
            path = os.path.join(self._dir, name)
            try:
                timestamp = float(name.split("-", 1)[0])
            except (TypeError, ValueError, IndexError):
                try:
                    timestamp = os.path.getmtime(path)
                except OSError:
                    continue
            if now - timestamp > ttl:
                try:
                    os.remove(path)
                except OSError:
                    pass
            else:
                count += 1
        return count

    def clear(self) -> None:
        try:
            for name in os.listdir(self._dir):
                try:
                    os.remove(os.path.join(self._dir, name))
                except OSError:
                    pass
        except OSError:
            pass
