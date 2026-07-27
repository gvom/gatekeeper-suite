#!/usr/bin/env python3
"""Administrative CLI for gatekeeper-suite.

All commands are dependency-free and safe to run before the visual UI is installed.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional, Sequence

from suite_core.constants import SCHEMA_VERSION, SUITE_VERSION
from suite_core.health import build_health_report, render_health
from suite_core.manifest import ManifestStore
from suite_core.migrations import migrate_installation
from suite_core.paths import config_base_dir, hooks_dir, load_json, settings_path, suite_dir
from suite_core.policy import explain_command
from suite_core.project_policy import load_project_policy, write_project_policy
from suite_core.providers import configured_chain, probe_chain, probe_provider
from suite_core.profiles import ProfileStore
from suite_core.recovery_journal import RecoveryJournal
from suite_core.redaction import redact_object
from suite_core.remote_health import RemoteUnconfigured, confirm_receipt, probe_remote
from suite_core.notifications import NotificationPreferences, NotificationPreferenceStore
from suite_core.support import create_support_bundle, rotate_log
from suite_core.secrets import SecretStore
from suite_core.transaction import latest_committed_transaction, rollback_transaction
from suite_core.telemetry import read_events, summarize
from suite_core.update import check_npm_latest

ROOT = Path(__file__).resolve().parent


def _print_json(value: object) -> None:
    print(json.dumps(redact_object(value), ensure_ascii=False, indent=2))


def command_status(args: argparse.Namespace) -> int:
    report = build_health_report()
    if getattr(args, "json", False):
        _print_json(report.to_dict())
    else:
        print(render_health(report, color=not args.no_color))
    return 0 if report.overall == "ok" else (1 if report.overall == "warning" else 2)


def command_doctor(args: argparse.Namespace) -> int:
    report = build_health_report()
    print(render_health(report, color=not args.no_color))
    if args.repair and report.overall != "ok":
        print("\nRunning safe configuration repair...")
        components = _enabled_components()
        component_arg = "both" if set(components) == {"gatekeeper", "governor"} else (components[0] if components else "both")
        command = [
            sys.executable, str(ROOT / "install.py"), "--non-interactive",
            "--no-config", "--force", "--components", component_arg,
        ]
        result = subprocess.run(command, check=False)
        if result.returncode != 0:
            print("Repair failed. No destructive cleanup was attempted.", file=sys.stderr)
            return result.returncode
        print("Repair completed. Re-running diagnostics...\n")
        post = build_health_report()
        print(render_health(post, color=not args.no_color))
        repairable = {"config_dir", "hooks", "manifest", "gatekeeper_backends", "telegram"}
        unresolved = [item for item in post.items if item.status == "error" or (item.key in repairable and item.status != "ok")]
        return 1 if unresolved else 0
    return 0 if report.overall == "ok" else 1


def command_repair(args: argparse.Namespace) -> int:
    args.repair = True
    return command_doctor(args)


def command_rollback(args: argparse.Namespace) -> int:
    transaction = Path(args.transaction).resolve() if args.transaction else latest_committed_transaction()
    if not transaction:
        print("No committed installation transaction is available.", file=sys.stderr)
        return 1
    if not args.yes:
        print(f"Rollback candidate: {transaction}")
        try:
            answer = input("Restore the previous filesystem state? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 130
        if answer not in {"y", "yes", "s", "sim"}:
            print("Rollback cancelled.")
            return 0
    if not rollback_transaction(transaction):
        print("Rollback could not be completed.", file=sys.stderr)
        return 2
    print(f"Rolled back transaction {transaction.name}.")
    return 0


def _settings_env() -> dict[str, str]:
    data = load_json(settings_path(), {})
    env = data.get("env", {}) if isinstance(data, dict) else {}
    values = {str(key): str(value) for key, value in env.items()} if isinstance(env, dict) else {}
    values.update(SecretStore().read())
    return values


def _enabled_components() -> tuple[str, ...]:
    commands = json.dumps(load_json(settings_path(), {}))
    components = []
    if "gatekeeper.py" in commands:
        components.append("gatekeeper")
    if "governor_barrier.py" in commands:
        components.append("governor")
    return tuple(components)


def command_profile(args: argparse.Namespace) -> int:
    store = ProfileStore()
    if args.profile_command == "list":
        profiles = store.list()
        if args.json:
            _print_json([profile.to_dict() for profile in profiles])
        elif profiles:
            for profile in profiles:
                print(f"{profile.name}: {', '.join(profile.components)} ({len(profile.env)} non-secret values)")
        else:
            print("No saved profiles.")
        return 0
    if args.profile_command == "save":
        profile = store.save(args.name, _enabled_components(), _settings_env())
        print(f"Saved profile {profile.name!r}; secrets were intentionally excluded.")
        return 0
    if args.profile_command == "show":
        profile = store.load(args.name)
        if not profile:
            print(f"Profile {args.name!r} not found.", file=sys.stderr)
            return 1
        _print_json(profile.to_dict())
        return 0
    if args.profile_command == "delete":
        if not store.delete(args.name):
            print(f"Profile {args.name!r} not found.", file=sys.stderr)
            return 1
        print(f"Deleted profile {args.name!r}.")
        return 0
    if args.profile_command == "export":
        destination = store.export(args.name, args.path)
        print(destination)
        return 0
    if args.profile_command == "import":
        profile = store.import_file(args.path, args.name)
        print(f"Imported profile {profile.name!r}.")
        return 0
    if args.profile_command == "apply":
        profile = store.load(args.name)
        if not profile:
            print(f"Profile {args.name!r} not found.", file=sys.stderr)
            return 1
        temp = suite_dir() / "profile-apply.json"
        temp.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(json.dumps(profile.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        command = [sys.executable, str(ROOT / "install.py"), "--profile", args.name, "--yes"]
        return subprocess.run(command, check=False).returncode
    return 2


def command_recovery(args: argparse.Namespace) -> int:
    journal = RecoveryJournal()
    if args.recovery_command == "list":
        records = journal.list()
        if args.json:
            _print_json([record.to_dict() for record in records])
        elif records:
            for record in records:
                sid = (record.session_id or "-")[:12]
                print(f"{record.record_id}  {record.status:10} session={sid} tool={record.tool}")
                if record.status == "abandoned" and record.session_id:
                    print(f"  resume: claude --resume {record.session_id}")
        else:
            print("No recovery records.")
        return 0
    if args.recovery_command == "dismiss-all":
        statuses = set(args.status or ("waiting", "abandoned"))
        changed = 0
        for candidate in journal.list(statuses):
            if journal.update(candidate.record_id, "dismissed"):
                changed += 1
        print(f"Dismissed {changed} recovery record(s).")
        return 0
    if args.recovery_command == "prune":
        removed = journal.prune(keep=args.keep)
        print(f"Pruned {removed} completed recovery record(s).")
        return 0
    if args.recovery_command == "commands":
        records = journal.list({"abandoned"})
        for candidate in records:
            if candidate.session_id:
                print(f"{candidate.record_id}: claude --resume {candidate.session_id}")
        if not records:
            print("No abandoned sessions need manual resume.")
        return 0
    record = journal.read(args.record_id)
    if not record:
        print("Recovery record not found.", file=sys.stderr)
        return 1
    if args.recovery_command == "show":
        _print_json(record.to_dict())
        return 0
    if args.recovery_command == "dismiss":
        journal.update(record.record_id, "dismissed")
        print(f"Dismissed {record.record_id}.")
        return 0
    if args.recovery_command == "resume":
        if not record.session_id:
            print("The record has no session ID.", file=sys.stderr)
            return 1
        command = ["claude", "--resume", record.session_id, *args.extra]
        print("Executing:", " ".join(command))
        result = subprocess.run(command, check=False)
        if result.returncode == 0:
            journal.update(record.record_id, "resumed")
        return result.returncode
    return 2


def command_logs(args: argparse.Namespace) -> int:
    paths = {
        "gatekeeper": config_base_dir() / "gatekeeper.log",
        "governor": config_base_dir() / "governor" / "governor.log",
    }
    selected = paths[args.component]
    rotate_log(selected, args.max_bytes, args.backups)
    if not selected.exists():
        print(f"Log does not exist: {selected}", file=sys.stderr)
        return 1
    if args.follow:
        command = ["powershell", "-NoProfile", "-Command", f"Get-Content -Wait -Tail {args.lines} '{selected}'"] if os.name == "nt" else ["tail", "-n", str(args.lines), "-f", str(selected)]
        return subprocess.run(command, check=False).returncode
    lines = selected.read_text(encoding="utf-8", errors="replace").splitlines()[-args.lines:]
    print("\n".join(lines))
    return 0


def command_support_bundle(args: argparse.Namespace) -> int:
    destination = create_support_bundle(args.output, include_logs=args.include_logs)
    print(destination)
    return 0


def command_explain(args: argparse.Namespace) -> int:
    env = _settings_env()
    chain = [value.strip() for value in env.get("GATEKEEPER_BACKEND_CHAIN", "").split(",") if value.strip()]
    explanation = explain_command(args.command, floor=args.floor or env.get("GATEKEEPER_AUTO_FLOOR", "strict"), backend_chain=chain)
    if args.json:
        _print_json(explanation.to_dict())
    else:
        print(f"Risk: {explanation.risk}")
        print(f"Floor: {explanation.floor}")
        print(f"Deterministic stop: {'yes' if explanation.deterministic_stop else 'no'}")
        print("Categories:", ", ".join(explanation.categories) or "none")
        print("Backend chain:", ", ".join(explanation.backend_chain) or "none")
        for note in explanation.notes:
            print("Note:", note)
    return 0


def command_policy(args: argparse.Namespace) -> int:
    directory = args.directory or os.getcwd()
    if args.policy_command == "show":
        policy = load_project_policy(directory)
        if not policy:
            print("No project policy was found.")
            return 1
        _print_json({**policy.to_dict(), "path": str(policy.path)})
        return 0
    if args.policy_command == "set":
        path = write_project_policy(
            directory, floor=args.floor, autonomous=args.autonomous, profile=args.profile,
        )
        print(path)
        return 0
    if args.policy_command == "clear":
        policy = load_project_policy(directory)
        if not policy:
            print("No project policy was found.")
            return 0
        policy.path.unlink(missing_ok=True)
        print(f"Removed {policy.path}")
        return 0
    return 2


def command_notifications(args: argparse.Namespace) -> int:
    store = NotificationPreferenceStore()
    if args.notification_command == "show":
        _print_json(store.load().to_dict())
        return 0
    current = store.load()
    values = current.to_dict()
    if args.notification_command == "set":
        for name in ("pause", "resume", "recovery", "heartbeat"):
            value = getattr(args, name)
            if value is not None:
                values[name] = value
        if args.quiet_start is not None:
            values["quietStart"] = args.quiet_start
        if args.quiet_end is not None:
            values["quietEnd"] = args.quiet_end
        preferences = NotificationPreferences.from_dict(values)
        store.save(preferences)
        _print_json(preferences.to_dict())
        return 0
    if args.notification_command == "reset":
        store.save(NotificationPreferences())
        print("Notification preferences reset.")
        return 0
    return 2


def command_secrets(args: argparse.Namespace) -> int:
    store = SecretStore()
    if args.secret_command == "list":
        values = store.read()
        for key in sorted(values):
            print(f"{key}=<configured>")
        if not values:
            print("No secrets are stored by gatekeeper-suite.")
        return 0
    if args.secret_command == "remove":
        values = store.read()
        if args.name not in values:
            print(f"Secret {args.name!r} is not configured.", file=sys.stderr)
            return 1
        values.pop(args.name)
        store.write(values)
        print(f"Removed {args.name}.")
        return 0
    return 2


def command_metrics(args: argparse.Namespace) -> int:
    events = read_events(limit=args.limit)
    summary = summarize(events)
    if args.json:
        _print_json(summary)
    else:
        print(f"Local privacy-safe events: {summary['events']}")
        print("Event counts:")
        for key, value in sorted(summary["eventCounts"].items()):
            print(f"  {key}: {value}")
        if summary["decisionCounts"]:
            print("Gatekeeper decisions:")
            for key, value in sorted(summary["decisionCounts"].items()):
                print(f"  {key}: {value}")
        if summary["averagePauseDurationMs"] is not None:
            print(f"Average pause duration: {summary['averagePauseDurationMs'] / 1000.0:.1f}s")
        if summary.get("averageSetupDurationMs") is not None:
            print(f"Average setup duration: {summary['averageSetupDurationMs'] / 1000.0:.1f}s")
        if summary.get("backendLatencies"):
            print("Backend latency:")
            for backend, stats in sorted(summary["backendLatencies"].items()):
                print(f"  {backend}: avg {stats['averageMs']:.0f} ms, max {stats['maxMs']:.0f} ms ({stats['samples']} samples)")
    return 0


def command_providers(args: argparse.Namespace) -> int:
    env = _settings_env()
    if getattr(args, "provider_command", None) in (None, "list"):
        chain = configured_chain(env)
        if getattr(args, "json", False):
            _print_json({"chain": list(chain)})
        else:
            print("Configured provider chain:", ", ".join(chain) or "none")
        return 0 if chain else 1
    if args.provider_command == "check":
        probes = probe_chain(env, timeout=args.timeout)
        if args.json:
            _print_json([probe.to_dict() for probe in probes])
        else:
            if not probes:
                print("No provider chain is configured.")
                return 1
            for probe in probes:
                status = "OK" if probe.reachable and probe.selected_available is not False else "WARN"
                latency = "" if probe.latency_ms is None else f" ({probe.latency_ms:.0f} ms)"
                print(f"[{status:4}] {probe.backend}: {probe.detail}{latency}")
                if probe.remediation:
                    print("       ->", probe.remediation)
        return 0 if probes and all(probe.reachable and probe.selected_available is not False for probe in probes) else 1
    if args.provider_command == "models":
        probe = probe_provider(args.backend, env, timeout=args.timeout)
        if args.json:
            _print_json(probe.to_dict())
        else:
            print(f"Provider: {probe.backend}")
            print(f"Status: {'reachable' if probe.reachable else 'unavailable'}")
            if probe.models:
                for model in probe.models:
                    marker = "*" if model == probe.selected_model else " "
                    print(f" {marker} {model}")
            else:
                print(probe.detail)
            if probe.remediation:
                print("Remediation:", probe.remediation)
        return 0 if probe.reachable else 1
    return 2


def command_remote(args: argparse.Namespace) -> int:
    env = _settings_env()
    # O token nao fica no settings.json; vem do cofre, como o guardiao faz no import.
    env = {**SecretStore().read(), **env}
    if getattr(args, "remote_command", None) in (None, "check"):
        probe = probe_remote(env, timeout=getattr(args, "timeout", 20.0))
        if getattr(args, "json", False):
            _print_json(probe.to_dict())
        else:
            for step in probe.steps:
                latency = "" if step.latency_ms is None else f" ({step.latency_ms:.0f} ms)"
                print(f"[{'OK  ' if step.ok else 'FAIL'}] {step.name}: {step.detail}{latency}")
            print()
            print(("OK: " if probe.ok else "FALHA: ") + probe.detail)
            if probe.remediation:
                print("  ->", probe.remediation)
            if probe.ok:
                print("  O clique do dono nao e verificavel sem interacao; para cobri-lo, "
                      "rode `gatekeeper-suite remote confirm`.")
        return 0 if probe.ok else 1
    if args.remote_command == "confirm":
        try:
            result = confirm_receipt(env, timeout=args.timeout)
        except RemoteUnconfigured as exc:
            print("FALHA:", exc)
            return 1
        if getattr(args, "json", False):
            _print_json(result.to_dict())
        else:
            for step in result.steps:
                print(f"[{'OK  ' if step.ok else 'FAIL'}] {step.name}: {step.detail}")
            print()
            print(("OK: " if result.confirmed else "FALHA: ") + result.detail)
        return 0 if result.confirmed else 1
    return 2


def command_migrate(args: argparse.Namespace) -> int:
    result = migrate_installation(origin=os.getenv("GATEKEEPER_SUITE_LAUNCHED_BY", "python"))
    if args.json:
        _print_json(result.to_dict())
    elif result.actions:
        print("Migration completed:")
        for action in result.actions:
            print("  -", action)
        for warning in result.warnings:
            print("Warning:", warning)
    else:
        print(f"Installation is already at schema {SCHEMA_VERSION}.")
    return 0


def command_update(args: argparse.Namespace) -> int:
    manifest = ManifestStore().read()
    origin = manifest.origin if manifest else os.getenv("GATEKEEPER_SUITE_LAUNCHED_BY", "python")
    installed = manifest.version if manifest else SUITE_VERSION
    info = check_npm_latest(installed, timeout=args.timeout)
    if args.json:
        _print_json({**info.to_dict(), "origin": origin, "bundledCli": SUITE_VERSION})
        if not args.apply:
            return 0 if not info.error else 1
    elif info.error:
        print(f"Installed version: {installed}; bundled CLI: {SUITE_VERSION}; origin: {origin}")
        print("Update check unavailable:", info.error)
    else:
        print(f"Installed version: {installed}; latest npm version: {info.latest}; origin: {origin}")
        print("Update available." if info.update_available else "Already up to date.")
    if not args.apply:
        return 0 if not info.error else 1
    if origin == "npm" or os.getenv("GATEKEEPER_SUITE_LAUNCHED_BY") == "npm":
        command = [
            "npx", "--yes", "@gvom/gatekeeper-suite@latest", "install",
            "--non-interactive", "--no-config",
        ]
        return subprocess.run(command, check=False).returncode
    print("Automatic remote update is only available for npm installations. Download a release or run the repository installer.", file=sys.stderr)
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gatekeeper-suite", description="Operate and diagnose gatekeeper-suite.")
    parser.add_argument("--version", action="version", version=SUITE_VERSION)
    parser.add_argument("--no-color", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", help="show unified runtime and installation status")
    status.add_argument("--json", action="store_true")
    status.set_defaults(func=command_status)

    doctor = sub.add_parser("doctor", help="diagnose installation and runtime health")
    doctor.add_argument("--repair", action="store_true")
    doctor.set_defaults(func=command_doctor)
    repair = sub.add_parser("repair", help="repair managed hooks and configuration")
    repair.set_defaults(func=command_repair, repair=True)

    rollback = sub.add_parser("rollback", help="restore the previous installation transaction")
    rollback.add_argument("--transaction")
    rollback.add_argument("-y", "--yes", action="store_true")
    rollback.set_defaults(func=command_rollback)

    profile = sub.add_parser("profile", help="save and reuse non-secret configuration profiles")
    psub = profile.add_subparsers(dest="profile_command", required=True)
    plist = psub.add_parser("list"); plist.add_argument("--json", action="store_true")
    for name in ("save", "show", "delete", "apply"):
        item = psub.add_parser(name); item.add_argument("name")
    export = psub.add_parser("export"); export.add_argument("name"); export.add_argument("path")
    imp = psub.add_parser("import"); imp.add_argument("path"); imp.add_argument("--name")
    profile.set_defaults(func=command_profile)

    recovery = sub.add_parser("recovery", help="list and resume concurrent recovery records")
    rsub = recovery.add_subparsers(dest="recovery_command", required=True)
    rlist = rsub.add_parser("list"); rlist.add_argument("--json", action="store_true")
    rsub.add_parser("commands")
    dismiss_all = rsub.add_parser("dismiss-all"); dismiss_all.add_argument("--status", action="append", choices=("waiting", "abandoned", "resumed", "notified", "dismissed"))
    prune = rsub.add_parser("prune"); prune.add_argument("--keep", type=int, default=100)
    for name in ("show", "dismiss"):
        item = rsub.add_parser(name); item.add_argument("record_id")
    resume = rsub.add_parser("resume"); resume.add_argument("record_id"); resume.add_argument("extra", nargs=argparse.REMAINDER)
    recovery.set_defaults(func=command_recovery)

    logs = sub.add_parser("logs", help="show or follow runtime logs")
    logs.add_argument(
        "component", nargs="?", choices=("gatekeeper", "governor"),
        default="gatekeeper", help="log to read (default: gatekeeper)",
    )
    logs.add_argument("--lines", "--tail", dest="lines", type=int, default=100)
    logs.add_argument("--follow", action="store_true")
    logs.add_argument("--max-bytes", type=int, default=2_000_000)
    logs.add_argument("--backups", type=int, default=3)
    logs.set_defaults(func=command_logs)

    bundle = sub.add_parser("support-bundle", help="create a redacted diagnostic bundle")
    bundle.add_argument("--output")
    bundle.add_argument("--include-logs", action="store_true", help="include full redacted logs; may contain operational details")
    bundle.set_defaults(func=command_support_bundle)

    explain = sub.add_parser("explain", help="simulate and explain a Bash policy decision")
    explain.add_argument("command")
    explain.add_argument("--floor", choices=("strict", "balanced", "open"))
    explain.add_argument("--json", action="store_true")
    explain.set_defaults(func=command_explain)

    policy = sub.add_parser("policy", help="manage per-project policy overrides")
    policy.add_argument("--directory")
    polsub = policy.add_subparsers(dest="policy_command", required=True)
    polsub.add_parser("show")
    pset = polsub.add_parser("set")
    pset.add_argument("--floor", choices=("strict", "balanced", "open"))
    auto = pset.add_mutually_exclusive_group()
    auto.add_argument("--autonomous", dest="autonomous", action="store_true")
    auto.add_argument("--no-autonomous", dest="autonomous", action="store_false")
    pset.set_defaults(autonomous=None)
    pset.add_argument("--profile")
    polsub.add_parser("clear")
    policy.set_defaults(func=command_policy)

    notifications = sub.add_parser("notifications", help="configure pause/resume notification preferences")
    nsub = notifications.add_subparsers(dest="notification_command", required=True)
    nsub.add_parser("show")
    nset = nsub.add_parser("set")
    for name in ("pause", "resume", "recovery", "heartbeat"):
        group = nset.add_mutually_exclusive_group()
        group.add_argument(f"--{name}", dest=name, action="store_true")
        group.add_argument(f"--no-{name}", dest=name, action="store_false")
        nset.set_defaults(**{name: None})
    nset.add_argument("--quiet-start", type=int, choices=range(0, 24))
    nset.add_argument("--quiet-end", type=int, choices=range(0, 24))
    nsub.add_parser("reset")
    notifications.set_defaults(func=command_notifications)

    secrets = sub.add_parser("secrets", help="inspect or remove securely stored secret names")
    ssub = secrets.add_subparsers(dest="secret_command", required=True)
    ssub.add_parser("list")
    sremove = ssub.add_parser("remove"); sremove.add_argument("name")
    secrets.set_defaults(func=command_secrets)

    providers = sub.add_parser("providers", help="validate provider credentials and discover available models")
    provsub = providers.add_subparsers(dest="provider_command")
    provlist = provsub.add_parser("list"); provlist.add_argument("--json", action="store_true")
    provcheck = provsub.add_parser("check"); provcheck.add_argument("--timeout", type=float, default=12.0); provcheck.add_argument("--json", action="store_true")
    provmodels = provsub.add_parser("models"); provmodels.add_argument("backend"); provmodels.add_argument("--timeout", type=float, default=12.0); provmodels.add_argument("--json", action="store_true")
    providers.set_defaults(func=command_providers, provider_command="list", json=False)

    remote = sub.add_parser("remote", help="verify the Telegram approval path end to end")
    remsub = remote.add_subparsers(dest="remote_command")
    remcheck = remsub.add_parser(
        "check", help="unattended: creates, edits and deletes a real message in the chat")
    remcheck.add_argument("--timeout", type=float, default=20.0)
    remcheck.add_argument("--json", action="store_true")
    remconfirm = remsub.add_parser(
        "confirm", help="one tap: proves the click round-trip the unattended check cannot")
    remconfirm.add_argument("--timeout", type=float, default=300.0,
                            help="segundos de espera pelo toque (default 300 = 5 min)")
    remconfirm.add_argument("--json", action="store_true")
    remote.set_defaults(func=command_remote, remote_command="check", timeout=20.0, json=False)

    metrics = sub.add_parser("metrics", help="show local privacy-safe usage and reliability metrics")
    metrics.add_argument("--limit", type=int, default=5000)
    metrics.add_argument("--json", action="store_true")
    metrics.set_defaults(func=command_metrics)

    migrate = sub.add_parser("migrate", help="migrate legacy settings, secrets, recovery, and metadata")
    migrate.add_argument("--json", action="store_true")
    migrate.set_defaults(func=command_migrate)
    update = sub.add_parser("update", help="check or apply package update")
    update.add_argument("--apply", action="store_true")
    update.add_argument("--timeout", type=float, default=8.0)
    update.add_argument("--json", action="store_true")
    update.set_defaults(func=command_update)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"[gatekeeper-suite] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
