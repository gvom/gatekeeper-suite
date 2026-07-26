"""Secure secret storage for gatekeeper-suite.

Secrets are kept outside Claude's settings.json so backups and support bundles do not
silently duplicate API keys. The installed Gatekeeper and Governor load this file into
``os.environ`` before reading their configuration.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Mapping, MutableMapping, Optional, Tuple

from .paths import atomic_write_json, load_json, suite_dir

SECRET_NAMES = frozenset({
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "GATEKEEPER_CEREBRAS_API_KEY",
    "GATEKEEPER_GEMINI_API_KEY",
    "GATEKEEPER_CUSTOM_API_KEY",
    "GATEKEEPER_REMOTE_TOKEN",
})


def is_secret_name(name: str) -> bool:
    upper = str(name).upper()
    return upper in SECRET_NAMES or any(token in upper for token in ("API_KEY", "TOKEN", "PASSWORD", "SECRET"))


class SecretStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else suite_dir() / "secrets.json"

    def read(self) -> Dict[str, str]:
        payload = load_json(self.path, {})
        if not isinstance(payload, dict):
            return {}
        return {
            str(key): str(value)
            for key, value in payload.items()
            if is_secret_name(str(key)) and value is not None and str(value).strip()
        }

    def write(self, values: Mapping[str, str], transaction=None) -> None:
        filtered = {
            str(key): str(value).strip()
            for key, value in values.items()
            if is_secret_name(str(key)) and value is not None and str(value).strip()
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if transaction is not None:
            import json
            transaction.write_bytes(
                str(self.path),
                (json.dumps(filtered, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                mode=0o600,
            )
        else:
            atomic_write_json(self.path, filtered, mode=0o600)

    def merge(self, updates: Mapping[str, str], *, replace_managed: bool = False, transaction=None) -> Dict[str, str]:
        current = {} if replace_managed else self.read()
        if replace_managed:
            # Preserve secrets that are not mentioned by the managed plan only when the
            # caller intentionally passes them back (the wizard does this for configured keys).
            current = {}
        for key, value in updates.items():
            if not is_secret_name(key):
                continue
            normalized = str(value or "").strip()
            if normalized:
                current[key] = normalized
            else:
                current.pop(key, None)
        self.write(current, transaction=transaction)
        return current

    def clear(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def split_secret_env(values: Mapping[str, str]) -> Tuple[Dict[str, str], Dict[str, str]]:
    public: Dict[str, str] = {}
    secret: Dict[str, str] = {}
    for key, value in values.items():
        (secret if is_secret_name(key) else public)[str(key)] = str(value)
    return public, secret


def load_secrets_into_environ(environ: Optional[MutableMapping[str, str]] = None) -> Dict[str, str]:
    target = os.environ if environ is None else environ
    values = SecretStore().read()
    for key, value in values.items():
        target.setdefault(key, value)
    return values
