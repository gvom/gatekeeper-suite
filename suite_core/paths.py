"""Canonical paths and secure atomic filesystem helpers."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any, Optional, Union


def config_base_dir(env: Optional[dict] = None) -> Path:
    source = os.environ if env is None else env
    override = source.get("CLAUDE_CONFIG_DIR")
    base = Path(os.path.expanduser(override)) if override else Path.home() / ".claude"
    return base.resolve()


def hooks_dir(env: Optional[dict] = None) -> Path:
    return config_base_dir(env) / "hooks"


def suite_dir(env: Optional[dict] = None) -> Path:
    return config_base_dir(env) / "gatekeeper-suite"


def governor_dir(env: Optional[dict] = None) -> Path:
    return config_base_dir(env) / "governor"


def settings_path(env: Optional[dict] = None) -> Path:
    return config_base_dir(env) / "settings.json"


def secure_permissions(path: Union[os.PathLike[str], str], mode: int = 0o600) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def atomic_write_text(path: Union[os.PathLike[str], str], text: str, mode: int = 0o600) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}-", suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        secure_permissions(temp, mode)
        os.replace(temp, target)
        secure_permissions(target, mode)
        return target
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def atomic_write_json(path: Union[os.PathLike[str], str], payload: Any, mode: int = 0o600) -> Path:
    return atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n", mode)


def load_json(path: Union[os.PathLike[str], str], default: Any = None) -> Any:
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return default


def relative_to_config(path: Union[os.PathLike[str], str], env: Optional[dict] = None) -> str:
    target = Path(path)
    try:
        return str(target.relative_to(config_base_dir(env)))
    except ValueError:
        return str(target)
