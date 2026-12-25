"""Redaction helpers used by diagnostics and support bundles."""
from __future__ import annotations

import json
import re
from typing import Any

from .secret_patterns import redact_text

_SECRET_KEY = re.compile(r"(?:token|secret|password|credential|api[_-]?key|access[_-]?key)", re.I)
_TOKEN_VALUE = re.compile(
    r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+|"
    r"\b(?:sk|xox[baprs]|gh[pousr]|AIza)[-_A-Za-z0-9]{8,}\b|"
    r"\b\d{8,12}:[A-Za-z0-9_-]{20,}\b"
)


def redact_value(value: str) -> str:
    def repl(match: re.Match[str]) -> str:
        prefix = match.group(1) or ""
        return prefix + "<redacted>"
    return redact_text(_TOKEN_VALUE.sub(repl, value))


def redact_object(value: Any) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if _SECRET_KEY.search(str(key)):
                result[key] = "<redacted>" if item else item
            else:
                result[key] = redact_object(item)
        return result
    if isinstance(value, list):
        return [redact_object(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_object(item) for item in value)
    if isinstance(value, str):
        return redact_value(value)
    return value


def redacted_json(value: Any) -> str:
    return json.dumps(redact_object(value), ensure_ascii=False, indent=2)
