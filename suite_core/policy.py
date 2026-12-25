"""Policy simulation/explanation without executing a tool."""
from __future__ import annotations

import importlib.util
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from .paths import hooks_dir


@dataclass
class PolicyExplanation:
    command: str
    risk: str
    categories: list[str]
    floor: str
    deterministic_stop: bool
    backend_chain: list[str]
    notes: list[str]
    stops_by_mode: dict[str, bool] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _static_fallback(command: str, floor: str, chain: list[str]) -> PolicyExplanation:
    lowered = command.lower()
    categories = []
    if re.search(r"\b(?:curl|wget|scp|nc|ssh)\b", lowered):
        categories.append("network_or_exfiltration")
    if re.search(r"\bsudo\b|\b(?:rm|del)\s+-[^\n]*r", lowered):
        categories.append("privilege_or_destruction")
    if re.search(r"\.env|credential|token|secret|id_rsa", lowered):
        categories.append("secrets")
    if re.search(r"\beval\b|\bexec\b|\|\s*(?:sh|bash|powershell)", lowered):
        categories.append("dynamic_execution")
    risk = "veto" if categories else "low"
    # `guard_state` in both mirrors the installed classifier: no floor resolves a change
    # to the guard's own state. This fallback runs only when that classifier is unavailable,
    # so keeping the sets aligned prevents `policy explain` from reporting stopped=False for
    # something the hook will actually stop.
    blocks = {
        "balanced": {"network_or_exfiltration", "privilege_or_destruction", "guard_state"},
        "open": {"guard_state"},
    }
    # `strict` was removed on 2026-11-04 and reads as `balanced`, like in the hook.
    floor = "open" if floor == "open" else "balanced"
    stopped = bool(set(categories) & blocks[floor])
    stops = {name: bool(set(categories) & blocks[name]) for name in blocks}
    return PolicyExplanation(command, risk, categories, floor, stopped, chain, ["fallback explainer used"], stops)


def explain_command(command: str, *, floor: str = "balanced", backend_chain: Optional[list[str]] = None) -> PolicyExplanation:
    chain = backend_chain or []
    gatekeeper_path = hooks_dir() / "gatekeeper.py"
    temporary_path: Optional[Path] = None
    if not gatekeeper_path.is_file():
        local = Path(__file__).resolve().parent.parent / "gatekeeper" / "gatekeeper.py"
        if local.is_file():
            # The repository keeps a portable single-file source. Import only a hardened
            # temporary copy so policy explanation can never trigger dependency installation.
            from scripts.harden_gatekeeper import harden_text
            handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix="-gatekeeper.py", delete=False)
            try:
                handle.write(harden_text(local.read_text(encoding="utf-8")))
                temporary_path = Path(handle.name)
            finally:
                handle.close()
            gatekeeper_path = temporary_path
    try:
        spec = importlib.util.spec_from_file_location("gatekeeper_explain", gatekeeper_path)
        if not spec or not spec.loader:
            raise ImportError("loader unavailable")
        module = importlib.util.module_from_spec(spec)
        os.environ.setdefault("GATEKEEPER_USE_HTTPX", "false")
        spec.loader.exec_module(module)
        risk = module._command_risk_tier(command)
        event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": os.getcwd()}
        categories = sorted(module._floor_categories(event)) if hasattr(module, "_floor_categories") else []
        stops = {name: bool(module._floor_hard_stop(event, name)) for name in ("balanced", "open")}
        return PolicyExplanation(command, risk, categories, floor, stops["open" if floor == "open" else "balanced"],
                                 chain, ["using installed Gatekeeper classifier"], stops)
    except Exception as exc:
        result = _static_fallback(command, floor, chain)
        result.notes.append(f"Gatekeeper classifier unavailable: {type(exc).__name__}")
        return result
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
