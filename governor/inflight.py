"""Best-effort FIFO tracker for in-flight tool calls."""
from __future__ import annotations

import os
import time
from typing import Optional

from .config import GovernorConfig, load_config


class InflightTracker:
    def __init__(self, config: Optional[GovernorConfig] = None):
        self._config = config or load_config()
        self._dir = self._config.inflight_dir_path

    def _ensure(self) -> None:
        os.makedirs(self._dir, exist_ok=True)

    def record_start(self) -> Optional[str]:
        try:
            self._ensure()
            timestamp = time.time()
            name = f"{timestamp:018.6f}-{os.getpid()}-{os.urandom(4).hex()}"
            path = os.path.join(self._dir, name)
            with open(path, "x", encoding="utf-8") as handle:
                handle.write(str(timestamp))
            return path
        except Exception:
            return None

    def record_end(self) -> None:
        try:
            names = sorted(os.listdir(self._dir))
        except OSError:
            return
        for name in names:
            try:
                os.remove(os.path.join(self._dir, name))
                return
            except OSError:
                continue

    def total_age_s(self, now: Optional[float] = None) -> float:
        """Somatorio de quanto tempo o trabalho em voo ja esta rodando.

        O nome do arquivo carrega o timestamp de inicio, entao a idade e observavel sem
        estado extra. E o que permite estimar o custo ja comprometido por uma chamada longa
        em vez de contar 1% fixo por chamada.
        """
        try:
            names = os.listdir(self._dir)
        except OSError:
            return 0.0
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

    def count(self) -> int:
        try:
            names = os.listdir(self._dir)
        except OSError:
            return 0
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
