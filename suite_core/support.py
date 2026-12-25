"""Log rotation and privacy-safe support bundle generation."""
from __future__ import annotations

import json
import os
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union

from .health import build_health_report
from .manifest import ManifestStore
from .paths import config_base_dir, load_json, settings_path
from .redaction import redact_object, redact_value
from .recovery_journal import RecoveryJournal
from .telemetry import read_events, summarize


def rotate_log(path: Union[os.PathLike[str], str], max_bytes: int = 2_000_000, backups: int = 3) -> bool:
    target = Path(path)
    try:
        if target.stat().st_size <= max_bytes:
            return False
    except OSError:
        return False
    for index in range(backups, 0, -1):
        source = target.with_suffix(target.suffix + ("" if index == 1 else f".{index - 1}"))
        destination = target.with_suffix(target.suffix + f".{index}")
        if source.exists():
            destination.unlink(missing_ok=True)
            source.replace(destination)
    target.touch()
    return True


def append_log(path: Union[os.PathLike[str], str], line: str, *, max_bytes: int = 1_000_000) -> None:
    """Append one line and rotate first when the file is large. Logging never breaks the caller."""
    try:
        rotate_log(path, max_bytes=max_bytes, backups=2)
    except OSError:
        pass  # another process holds the file: rotate on a later line
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError:
        pass


def _safe_read(path: Path, max_chars: int = 200_000) -> Optional[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        return redact_value(text[-max_chars:])
    except OSError:
        return None


def _diagnostic_log_summary(path: Path, max_lines: int = 400) -> dict:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {"exists": False, "lineCount": 0, "diagnosticLines": []}
    markers = (
        "[CONFIG]", "[FAIL-OPEN]", "[CHAIN]", "[HTTP]", "ERRO", "ERROR",
        "AVISO", "WARN", "PAUSE", "RESUME", "metrics unavailable",
        "monitor started", "monitor stopped", "circuit", "recovery",
    )
    selected = []
    for line in lines:
        lowered = line.lower()
        if " raw" in lowered or "prompt" in lowered or "command=" in lowered:
            continue
        if any(marker.lower() in lowered for marker in markers):
            selected.append(redact_value(line[:2000]))
    return {
        "exists": True,
        "lineCount": len(lines),
        "diagnosticLines": selected[-max_lines:],
    }


def create_support_bundle(
    target: Optional[Union[os.PathLike[str], str]] = None,
    *,
    include_logs: bool = False,
) -> Path:
    cfg = config_base_dir()
    destination = Path(target) if target else Path.cwd() / (
        "gatekeeper-suite-support-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".zip"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gk-support-") as temp_dir:
        root = Path(temp_dir)
        (root / "health.json").write_text(
            json.dumps(redact_object(build_health_report().to_dict()), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        manifest = ManifestStore().read()
        if manifest:
            (root / "manifest.json").write_text(
                json.dumps(redact_object(manifest.to_dict()), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        settings = load_json(settings_path(), {})
        (root / "settings-redacted.json").write_text(
            json.dumps(redact_object(settings), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        events = read_events(limit=5000)
        (root / "telemetry-summary.json").write_text(
            json.dumps(redact_object(summarize(events)), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        recovery_counts = {}
        for record in RecoveryJournal().list():
            recovery_counts[record.status] = recovery_counts.get(record.status, 0) + 1
        (root / "recovery-summary.json").write_text(
            json.dumps({"statusCounts": recovery_counts}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        for source, name in (
            (cfg / "gatekeeper.log", "gatekeeper-log-summary.json"),
            (cfg / "governor" / "governor.log", "governor-log-summary.json"),
        ):
            (root / name).write_text(
                json.dumps(_diagnostic_log_summary(source), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        state = load_json(cfg / "governor" / "state.json", {})
        if state:
            (root / "governor-state.json").write_text(
                json.dumps(redact_object(state), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        if include_logs:
            for source, name in (
                (cfg / "gatekeeper.log", "gatekeeper-full-redacted.log"),
                (cfg / "governor" / "governor.log", "governor-full-redacted.log"),
            ):
                content = _safe_read(source)
                if content is not None:
                    (root / name).write_text(content, encoding="utf-8")
        (root / "privacy.txt").write_text(
            "Raw logs, prompts, source code, command history, tokens, and API keys are excluded by default.\n"
            + ("Full redacted logs were explicitly requested for this bundle.\n" if include_logs else ""),
            encoding="utf-8",
        )
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(root.iterdir()):
                archive.write(path, path.name)
    return destination
