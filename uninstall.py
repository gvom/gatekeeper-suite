#!/usr/bin/env python3
"""Remove gatekeeper-suite hooks with explicit preservation controls."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
from pathlib import Path

from installer_wizard import MANAGED_ENV_KEYS
from suite_core.paths import atomic_write_json, config_base_dir, hooks_dir, load_json, suite_dir

SCRIPTS = (
    "gatekeeper.py", "run_gatekeeper.py", "governor_barrier.py", "governor_monitor_start.py", "governor_inflight_end.py",
    "stop_verifier.py", "manifest_bootstrap.py", "plan_gate.py", "plan_mutation_gate.py",
)


def remove_managed_settings(prompt=None) -> bool:
    """Remove so o fragmento da suite. Politica de outro produto nao e nossa para apagar."""
    try:
        from suite_core import managed_settings
        return managed_settings.remove_fragment()
    except Exception:
        return False


def _strip_blocks(hooks: dict) -> int:
    removed = 0
    for event, blocks in list(hooks.items()):
        if not isinstance(blocks, list):
            continue
        kept = []
        for block in blocks:
            items = block.get("hooks", []) if isinstance(block, dict) else []
            commands = " ".join(str(item.get("command", "")) for item in items if isinstance(item, dict))
            if any(script in commands for script in SCRIPTS):
                removed += 1
            else:
                kept.append(block)
        hooks[event] = kept
    return removed


def _stop_monitor(cfg: Path) -> None:
    lock = cfg / "governor" / "monitor.lock"
    try:
        pid = int(lock.read_text(encoding="utf-8").strip())
        os.kill(pid, signal.SIGTERM)
        print(f"  stopped Governor monitor pid {pid}")
    except (OSError, ValueError, ProcessLookupError):
        pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Uninstall gatekeeper-suite managed runtime and hooks.")
    parser.add_argument("--purge-state", action="store_true", help="also remove Governor/runtime state, profiles, logs, and recovery records")
    parser.add_argument("--purge-config", action="store_true", help="also remove suite-managed environment values from settings.json")
    parser.add_argument("-y", "--yes", action="store_true", help="do not ask before purge operations")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    cfg = config_base_dir()
    hooks = hooks_dir()
    if (args.purge_state or args.purge_config) and not args.yes and sys.stdin.isatty():
        answer = input("Purge requested data in addition to runtime hooks? [y/N]: ").strip().lower()
        if answer not in {"y", "yes", "s", "sim"}:
            print("Uninstall cancelled.")
            return 0

    _stop_monitor(cfg)
    for script in SCRIPTS:
        path = hooks / script
        if path.exists():
            path.unlink()
            print(f"  removed: {script}")
    for directory in (hooks / "governor", hooks / "suite_core"):
        if directory.is_dir():
            shutil.rmtree(directory, ignore_errors=True)
            print(f"  removed: {directory.name}/")
    try:
        from suite_core.session_mod import uninstall as _uninstall_mod
        _ok_mod, _detalhe_mod = _uninstall_mod()
        print(f"  session mod: {_detalhe_mod}")
    except Exception as exc:
        print(f"  session mod: not removed ({exc})")

    settings = cfg / "settings.json"
    if settings.exists():
        data = load_json(settings)
        if isinstance(data, dict):
            backup = settings.with_suffix(settings.suffix + ".bak")
            shutil.copy2(settings, backup)
            removed = _strip_blocks(data.get("hooks", {})) if isinstance(data.get("hooks"), dict) else 0
            removed_env = 0
            if args.purge_config and isinstance(data.get("env"), dict):
                for key in list(data["env"]):
                    if key in MANAGED_ENV_KEYS:
                        del data["env"][key]
                        removed_env += 1
            atomic_write_json(settings, data)
            print(f"settings.json cleaned ({removed} hook block(s), {removed_env} env value(s); backup saved).")
        else:
            print("  WARNING: settings.json is unreadable and was not modified.")

    admin = suite_dir()
    for path in (
        admin / "suite_cli.py", admin / "install.py", admin / "installer_wizard.py",
        admin / "uninstall.py", admin / "requirements.txt", admin / "requirements-ui.txt",
        admin / "suite_core", admin / "scripts", admin / "gatekeeper", admin / "governor",
        admin / "governor_barrier.py", admin / "governor_monitor_start.py", admin / "governor_inflight_end.py",
        admin / "stop_verifier.py", admin / "manifest_bootstrap.py", admin / "plan_gate.py",
        admin / "plan_mutation_gate.py",
        admin / "plan_review",
        admin / "installation.json",
    ):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    if args.purge_state:
        shutil.rmtree(cfg / "governor", ignore_errors=True)
        shutil.rmtree(admin, ignore_errors=True)
        for name in (
            # The HMAC key is `gatekeeper_secret.key`; the previous `.json` name never
            # existed, so the secret survived every purge.
            "gatekeeper.log", "gatekeeper_session.json", "gatekeeper_secret.key",
            "gatekeeper_cb.json", "gatekeeper_failopen.json", "gatekeeper_cache.json",
            "gatekeeper_http_cache.json", "gatekeeper_remote_asks.json",
        ):
            (cfg / name).unlink(missing_ok=True)
        print("  purged runtime state, logs, profiles, transactions, and recovery records")

    print("\n[OK] Uninstalled. Secrets and profiles were preserved unless purge flags were used.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
