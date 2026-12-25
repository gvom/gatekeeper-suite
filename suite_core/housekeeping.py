"""Limpeza diária do que a própria suíte deixa para trás. Só remove o que reconhece como seu."""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Iterator

from .paths import atomic_write_json, config_base_dir, load_json, suite_dir

INTERVAL_S = 24 * 3600.0
RUNS_DAYS = 30.0
SESSION_DAYS = 14.0
TEMP_DAYS = 1.0
WARN_BYTES = 300 * 1024 * 1024
_SESSION_TEMP = re.compile(r"gatekeeper_session\.json\.\d+\.tmp")
_CACHE_TEMP = re.compile(r"tmp[a-z0-9_]{8}\.tmp")


def _state_file() -> Path:
    return suite_dir() / "housekeeping.json"


def due(now: float) -> bool:
    ultimo = (load_json(_state_file(), {}) or {}).get("lastRunAt")
    return not isinstance(ultimo, (int, float)) or not 0 <= now - ultimo < INTERVAL_S


def _is_cache_leftover(arquivo: Path) -> bool:
    """Cache de decisões interrompido no meio. O nome é o genérico do Python: o conteúdo é que prova."""
    try:
        with arquivo.open("rb") as entrada:
            return b'"decision"' in entrada.read(4096)
    except OSError:
        return False


def _leftovers(now: float) -> Iterator[Path]:
    base = config_base_dir()
    for arquivo in base.glob("*.tmp"):
        if _SESSION_TEMP.fullmatch(arquivo.name) or (
                _CACHE_TEMP.fullmatch(arquivo.name) and _is_cache_leftover(arquivo)):
            yield from _older_than(arquivo, now, TEMP_DAYS)
    for arquivo in (suite_dir() / "session-actions").glob("*.json"):
        yield from _older_than(arquivo, now, SESSION_DAYS)


def _older_than(arquivo: Path, now: float, dias: float) -> Iterator[Path]:
    try:
        if now - arquivo.stat().st_mtime > dias * 86400:
            yield arquivo
    except OSError:
        return


def run(now: float = 0.0) -> dict:
    """Uma passada. Devolve quantos arquivos saíram, por tipo."""
    from .run_manifest import ManifestStore
    agora = now or time.time()
    atomic_write_json(_state_file(), {"lastRunAt": agora})
    planos = ManifestStore().prune(older_than_days=RUNS_DAYS, include_completed=True,
                                   include_cancelled=True, dry_run=False)
    sobras = 0
    for arquivo in list(_leftovers(agora)):
        try:
            arquivo.unlink()
            sobras += 1
        except OSError:
            continue
    return {"runs": len(planos["removed"]), "leftovers": sobras}


def disk_usage() -> int:
    """Bytes ocupados pela pasta da suíte."""
    total = 0
    for arquivo in suite_dir().rglob("*"):
        try:
            total += arquivo.stat().st_size if arquivo.is_file() else 0
        except OSError:
            continue
    return total
