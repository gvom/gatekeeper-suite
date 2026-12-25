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
from suite_core.config_registry import SETTINGS
from suite_core.locks import pid_alive, pid_reused
from suite_core.paths import atomic_write_json, config_base_dir, hooks_dir, suite_dir

SCRIPTS = (
    "gatekeeper.py", "run_gatekeeper.py", "governor_barrier.py", "governor_monitor_start.py", "governor_inflight_end.py",
    "stop_verifier.py", "manifest_bootstrap.py", "plan_gate.py", "plan_mutation_gate.py",
)


def remove_managed_settings(prompt=None) -> bool:
    """Remove so o fragmento da suite. Politica de outro produto nao e nossa para apagar.

    Levanta `ManagedSettingsError` sem permissao: a politica continuaria chamando scripts apagados."""
    from suite_core import managed_settings
    return managed_settings.remove_fragment()


def _strip_blocks(hooks: dict) -> int:
    removed = 0
    for event, blocks in list(hooks.items()):
        if not isinstance(blocks, list):
            continue
        kept = []
        for block in blocks:
            items = block.get("hooks", []) if isinstance(block, dict) else []
            # A block may also hold a hook that belongs to the user: that one stays.
            others = [item for item in items if not (isinstance(item, dict) and any(
                script in str(item.get("command", "")) for script in SCRIPTS))]
            if len(others) == len(items):
                kept.append(block)
                continue
            removed += 1
            if others:
                kept.append({**block, "hooks": others})
        hooks[event] = kept
    return removed


def _reset_menu_button() -> None:
    """The bot keeps the Mini App button after the suite is gone; it would open a page with nothing behind."""
    previous = os.environ.get("GATEKEEPER_MINIAPP_ENABLED")
    os.environ["GATEKEEPER_MINIAPP_ENABLED"] = "false"
    try:
        from governor.config_trigger import register_menu_button
        if register_menu_button():
            print("  Telegram menu button: back to the default")
    except Exception as exc:
        print(f"  Telegram menu button: not reset ({type(exc).__name__})")
    finally:
        os.environ.pop("GATEKEEPER_MINIAPP_ENABLED", None)
        if previous is not None:
            os.environ["GATEKEEPER_MINIAPP_ENABLED"] = previous


def _remove_compiled(hooks: Path) -> None:
    """Python leaves the compiled copy of our hooks next to them; other people's copies stay."""
    cache = hooks / "__pycache__"
    for script in SCRIPTS:
        for compiled in cache.glob(f"{Path(script).stem}.*.pyc"):
            compiled.unlink(missing_ok=True)
    try:
        cache.rmdir()
    except OSError:
        pass  # not empty, or absent


def _stop_monitor(cfg: Path) -> None:
    lock = cfg / "governor" / "monitor.lock"
    try:
        pid = int(lock.read_text(encoding="utf-8").strip())
        # The lock survives a crash and the pid may belong to another program by now.
        if not pid_alive(pid) or pid_reused(pid, lock):
            return
        os.kill(pid, signal.SIGTERM)
        print(f"  stopped Governor monitor pid {pid}")
    except (OSError, ValueError, ProcessLookupError):
        pass


def _stop_services() -> None:
    """Tunnel, Mini App API and broker. Runs after the monitor, which would start them again."""
    from suite_core.miniapp import api_process, tunnel
    from suite_core.remote import broker_process
    for name, stop in (
        ("Mini App tunnel", tunnel.stop_tunnel),
        ("Mini App API", api_process.stop_miniapp),
        ("Telegram broker", lambda: broker_process.stop_broker(retry_for_s=10.0)),
    ):
        try:
            stopped = stop()
        except Exception as exc:
            print(f"  {name}: not stopped ({exc})")
            continue
        if not stopped:
            print(f"  {name}: still running; close it manually")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Uninstall gatekeeper-suite managed runtime and hooks.")
    parser.add_argument("--purge-state", action="store_true", help="also remove Governor/runtime state, profiles, logs, and recovery records")
    parser.add_argument("--purge-config", action="store_true", help="also remove every suite setting from settings.json and restore the Telegram menu button")
    parser.add_argument("--everything", action="store_true", help="leave nothing behind: --purge-state and --purge-config together, including saved credentials")
    parser.add_argument("-y", "--yes", action="store_true", help="do not ask before purge operations")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.everything:
        args.purge_state = args.purge_config = True
    cfg = config_base_dir()
    hooks = hooks_dir()
    if (args.purge_state or args.purge_config) and not args.yes and sys.stdin.isatty():
        answer = input("Purge requested data in addition to runtime hooks? [y/N]: ").strip().lower()
        if answer not in {"y", "yes", "s", "sim"}:
            print("Uninstall cancelled.")
            return 0

    # Hook registrations go first: a hook that points to a deleted script blocks every tool.
    settings = cfg / "settings.json"
    data = None
    if settings.exists():
        try:
            data = json.loads(settings.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            print(f"[ERROR] settings.json is unreadable ({exc}). Nothing was removed; fix it and try again.")
            return 1
        if not isinstance(data, dict):
            print("[ERROR] settings.json is not a JSON object. Nothing was removed; fix it and try again.")
            return 1
    try:
        if remove_managed_settings():
            print("  removed: managed policy fragment")
    except Exception as exc:
        print(f"[ERROR] {exc}\nNothing was removed. Run the uninstaller as administrator/root.")
        return 1
    if args.purge_config:
        _reset_menu_button()
    if data is not None:
        backup = settings.with_suffix(settings.suffix + ".bak")
        shutil.copy2(settings, backup)
        removed = _strip_blocks(data.get("hooks", {})) if isinstance(data.get("hooks"), dict) else 0
        if removed:
            data["hooks"] = {event: blocks for event, blocks in data["hooks"].items() if blocks}
        removed_env = 0
        if args.purge_config and isinstance(data.get("env"), dict):
            for key in list(data["env"]):
                # The prefixes also catch keys of older versions, no longer in the registry.
                if key in MANAGED_ENV_KEYS or key in SETTINGS or key.startswith(
                        ("GATEKEEPER_", "GOVERNOR_", "QWEN_GUARDIAN_")):
                    del data["env"][key]
                    removed_env += 1
        atomic_write_json(settings, data)
        print(f"settings.json cleaned ({removed} hook block(s), {removed_env} env value(s); backup saved).")

    _stop_monitor(cfg)
    _stop_services()
    for script in SCRIPTS:
        path = hooks / script
        if path.exists():
            path.unlink()
            print(f"  removed: {script}")
    _remove_compiled(hooks)
    for directory in (hooks / "governor", hooks / "suite_core", hooks / "plan_review"):
        if directory.is_dir():
            shutil.rmtree(directory, ignore_errors=True)
            print(f"  removed: {directory.name}/")
    try:
        from suite_core.session_mod import uninstall as _uninstall_mod
        _ok_mod, _detalhe_mod = _uninstall_mod()
        print(f"  session mod: {_detalhe_mod}")
    except Exception as exc:
        print(f"  session mod: not removed ({exc})")

    admin = suite_dir()
    for path in (
        admin / "suite_cli.py", admin / "install.py", admin / "installer_wizard.py",
        admin / "uninstall.py", admin / "requirements.txt", admin / "requirements-ui.txt",
        admin / "suite_core", admin / "scripts", admin / "gatekeeper", admin / "governor",
        admin / "governor_barrier.py", admin / "governor_monitor_start.py", admin / "governor_inflight_end.py",
        admin / "stop_verifier.py", admin / "manifest_bootstrap.py", admin / "plan_gate.py",
        admin / "plan_mutation_gate.py",
        admin / "plan_review", admin / "venv",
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
            "gatekeeper_config_warned.json", "gatekeeper_plan_notify.json",
            "gatekeeper_question_answers.json", "gatekeeper_terminal_wait.json",
        ):
            (cfg / name).unlink(missing_ok=True)
        print("  purged runtime state, logs, profiles, transactions, and recovery records")

    if args.purge_state and args.purge_config:
        print("\n[OK] Uninstalled. Nothing of the suite was left, except the settings.json backup.")
    else:
        print("\n[OK] Uninstalled. What was not purged was kept; use --everything to remove it too.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
