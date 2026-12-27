#!/usr/bin/env python3
"""Administrative CLI for gatekeeper-suite.

All commands are dependency-free and safe to run before the visual UI is installed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional, Sequence

from suite_core.constants import SCHEMA_VERSION, SUITE_VERSION
from suite_core.health import build_health_report, print_health, render_health
from suite_core.manifest import ManifestStore
from suite_core.migrations import migrate_installation
from suite_core.run_manifest import PHASE_STATUSES
from suite_core.paths import config_base_dir, load_json, settings_path, suite_dir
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


def _ui_lang() -> str:
    """Idioma da interface (fase 4 do plano 2026-08-20); padrão do produto quando incerto."""
    try:
        from suite_core.i18n import DEFAULT, language
        return language() or DEFAULT
    except Exception:
        return "en"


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
    print_health(report, color=not args.no_color)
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
        print_health(post, color=not args.no_color)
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
    from suite_core.secrets import settings_env_with_secrets
    return settings_env_with_secrets()


def _enabled_components() -> tuple[str, ...]:
    from suite_core.observability import policy_hooks
    commands = json.dumps([load_json(settings_path(), {}), policy_hooks()])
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
        command = [shutil.which("claude") or "claude", "--resume", record.session_id, *args.extra]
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


def _configure_route(key: str, value: str, *, advanced: bool) -> tuple[bool, str]:
    """Grava UMA chave pelo canal certo: cofre para segredo, settings para o resto.

    Contrato de 2026-08-18 preservado: escrita cirurgica (`set_key`/`unset_key`
    tocam so a chave pedida; `SecretStore.merge` — vazio REMOVE, nao mencionado FICA).
    """
    from suite_core import config_registry as reg
    from suite_core import settings_writer
    from suite_core.secrets import SecretStore

    setting = reg.SETTINGS.get(key)
    if setting is None:
        return False, f"unknown key: {key} (see configure --advanced --list)"
    if setting.sensitivity == "sensitive":
        SecretStore().merge({key: value})
        return True, ("secret stored in the vault" if value.strip()
                      else "secret removed from the vault")
    if not advanced and not setting.remote_editable:
        return False, (f"{key} is outside the basic set "
                       f"(sensitivity '{setting.sensitivity}'); use --advanced")
    if value == "":
        res = settings_writer.unset_key(key)
        return res.ok, res.detail
    if advanced and setting.sensitivity == "critical":
        print(f"[warning] {key} is CRITICAL: a wrong value can lock you out of the "
              "remote channel or change the guardian's behavior. Applying anyway.")
    res = settings_writer.set_key(key, value, require_editable=not advanced)
    return res.ok, res.detail


def _configure_list(group: str, *, advanced: bool, show_all: bool = False,
                    find: str = "") -> int:
    """Listagem em camadas (plano 2026-08-20): essenciais → --all → --advanced.

    Default = só a curadoria essencial (a dor era despejar ~84 linhas); `--all`
    restaura o comportamento antigo (editáveis); `--advanced` segue mostrando tudo;
    `--find` busca por nome/descrição sem navegar.
    """
    from suite_core import config_registry as reg
    from suite_core.config_groups import subcategory_for

    if find:
        selecao = {s.key for s in reg.search(find)}
        vazio_msg = f"no keys matching {find!r}"
    elif advanced:
        selecao = set(reg.SETTINGS)
        vazio_msg = f"no keys in group {group!r}"
    elif show_all:
        selecao = {s.key for s in reg.editable()}
        vazio_msg = f"no editable keys in group {group!r}; try --advanced"
    else:
        selecao = {s.key for s in reg.essentials()}
        vazio_msg = (f"no essential keys in group {group!r}; "
                     "try --all or --advanced")

    linhas = []
    for key, setting in sorted(reg.SETTINGS.items()):
        if key not in selecao:
            continue
        if setting.deprecated and not advanced:
            # Fase 3 do plano: deprecada some das listas básicas; --advanced mostra
            # com a tag. A chave continua lida e gravável (alias) — só sai da vitrine.
            continue
        if group and setting.category != group and \
                subcategory_for(key, setting.category) != group:
            continue
        atual, origem = reg.effective(key)
        marcado = reg.mask(key, atual)
        sub = subcategory_for(key, setting.category)
        tag = f" [DEPRECATED -> {setting.deprecated}]" if setting.deprecated else ""
        linhas.append(f"{setting.category}/{sub:14} {key:42} "
                      f"{marcado or '(default)':24} [{origem}] "
                      f"{reg.describe(key, _ui_lang())}{tag}")
    if not linhas:
        print(vazio_msg)
        return 1
    print("\n".join(linhas))
    if not (advanced or show_all or find):
        print(f"\n({len(linhas)} essential keys; --all = editable, "
              "--advanced = everything, --find TERM = search)")
    return 0


def _configure_interactive(*, advanced: bool) -> int:
    """Menu por grupos: categoria → chave → valor. Sem TTY, oriente e saia."""
    from suite_core import config_registry as reg

    if not sys.stdin.isatty():
        print("no interactive terminal; use --list, --set K=V or --unset K",
              file=sys.stderr)
        return 2
    categorias = sorted({s.category for s in reg.SETTINGS.values()
                         if advanced or s.remote_editable})
    while True:
        print("\nGroups:")
        for i, c in enumerate(categorias, start=1):
            print(f"  {i}. {c}")
        escolha = input("group (number, empty exits): ").strip()
        if not escolha:
            return 0
        try:
            categoria = categorias[int(escolha) - 1]
        except (ValueError, IndexError):
            continue
        chaves = sorted(k for k, s in reg.SETTINGS.items()
                        if s.category == categoria and (advanced or s.remote_editable))
        for i, k in enumerate(chaves, start=1):
            atual, origem = reg.effective(k)
            print(f"  {i}. {k} = {reg.mask(k, atual) or '(default)'} [{origem}]")
        escolha = input("key (number, empty goes back): ").strip()
        if not escolha:
            continue
        try:
            chave = chaves[int(escolha) - 1]
        except (ValueError, IndexError):
            continue
        setting = reg.SETTINGS[chave]
        atual, origem = reg.effective(chave)
        print(f"\n{chave}\n  {reg.describe(chave, _ui_lang())}\n  current: "
              f"{reg.mask(chave, atual) or '(default)'} [{origem}] | default: "
              f"{setting.default!r} | kind: {setting.kind}")
        novo = input("new value (empty removes / back to default): ")
        ok, detalhe = _configure_route(chave, novo.strip(), advanced=advanced)
        print(("[ok] " if ok else "[error] ") + detalhe)


def _configure_preset(mode: str, *, dry_run: bool) -> int:
    """Reaplica um perfil do installer SEM o wizard (plano 2026-08-20, fase 2).

    Reusa `recommended_plan` (installer_wizard) — puro, já testado — e aplica pela
    escrita cirúrgica: público via `set_key(require_editable=False)` chave a chave
    (lease+backup+auditoria por chave), segredo via `SecretStore.merge`. O preset só
    toca o que menciona; valor vazio remove (contrato de 2026-08-18).
    """
    from installer_wizard import recommended_plan
    from suite_core import config_registry as reg
    from suite_core import settings_writer
    from suite_core.secrets import SecretStore, split_secret_env

    plan = recommended_plan(mode, existing_env=_settings_env(),
                            components=_enabled_components())
    publico, segredo = split_secret_env(plan.env)

    def _gravado(key: str) -> str:
        # Compara com o que esta GRAVADO no alvo, nao com o valor efetivo: o efetivo
        # cai no default do registry e esconderia "ainda nao gravado" — o preset
        # existe justamente para explicitar o perfil no disco.
        setting = reg.SETTINGS.get(key)
        if setting is not None and setting.target == "notification-store":
            return settings_writer._read_target(setting)
        if setting is not None and setting.sensitivity == "sensitive":
            return SecretStore().read().get(key, "")
        return str(_settings_env().get(key, ""))

    mudancas = []
    for key in sorted(plan.env):
        novo = str(plan.env[key])
        atual = _gravado(key)
        if atual == novo:
            continue
        mudancas.append((key, atual, novo))
    if not mudancas:
        print(f"preset {mode!r}: nothing to change; settings already match.")
        return 0
    for key, de, para in mudancas:
        seta = "->"
        print(f"{key}: {reg.mask(key, de) or '(default)'} {seta} {reg.mask(key, para)}")
    if dry_run:
        print(f"\n(dry run: {len(mudancas)} change(s) NOT applied)")
        return 0
    rc = 0
    alteradas = {k for k, _de, _para in mudancas}
    # Só segredos que MUDARAM (ressalva do painel): merge idêntico não tem efeito
    # lógico, mas reescreve o cofre — simétrico ao filtro do caminho público.
    segredo_mudou = {k: v for k, v in segredo.items() if k in alteradas}
    if segredo_mudou:
        SecretStore().merge(segredo_mudou)
    for key, valor in sorted(publico.items()):
        if key not in alteradas:
            continue
        if valor == "":
            res = settings_writer.unset_key(key)
        else:
            res = settings_writer.set_key(key, valor, require_editable=False)
        print(("[ok] " if res.ok else "[error] ") + f"{key}: {res.detail}")
        rc = rc if res.ok else 1
    print(f"\npreset {mode!r} applied ({len(mudancas)} change(s)).")
    return rc


def command_configure(args: argparse.Namespace) -> int:
    """Configuracao standalone (P07): muda a suite instalada sem passar pelo wizard."""
    advanced = bool(args.advanced)
    if getattr(args, "preset", None):
        return _configure_preset(args.preset, dry_run=bool(getattr(args, "dry_run", False)))
    if getattr(args, "find", None):
        return _configure_list(args.group or "", advanced=advanced,
                               show_all=bool(getattr(args, "all", False)),
                               find=args.find)
    if args.list or args.group or getattr(args, "all", False):
        return _configure_list(args.group or "", advanced=advanced,
                               show_all=bool(getattr(args, "all", False)))
    if args.set or args.unset:
        rc = 0
        for item in (args.set or []):
            if "=" not in item:
                print(f"[error] expected KEY=value, got {item!r}", file=sys.stderr)
                return 2
            chave, valor = item.split("=", 1)
            ok, detalhe = _configure_route(chave.strip(), valor.strip(), advanced=advanced)
            print(("[ok] " if ok else "[error] ") + f"{chave.strip()}: {detalhe}")
            rc = rc if ok else 1
        for chave in (args.unset or []):
            ok, detalhe = _configure_route(chave.strip(), "", advanced=advanced)
            print(("[ok] " if ok else "[error] ") + f"{chave.strip()}: {detalhe}")
            rc = rc if ok else 1
        return rc
    return _configure_interactive(advanced=advanced)


def command_disable(args: argparse.Namespace) -> int:
    """Desliga a suite inteira: todo hook vira passthrough imediato (P07)."""
    from suite_core import settings_writer
    res = settings_writer.set_key("GATEKEEPER_SUITE_DISABLED", "true",
                                  require_editable=False)
    if not res.ok:
        print(f"[error] {res.detail}", file=sys.stderr)
        return 1
    print("suite DISABLED: hooks now pass through immediately (guardian, governor, gates).")
    print("Re-enable with: suite_cli.py enable. Real hook removal: uninstall.py.")
    return 0


def command_enable(args: argparse.Namespace) -> int:
    from suite_core import settings_writer
    res = settings_writer.set_key("GATEKEEPER_SUITE_DISABLED", "false",
                                  require_editable=False)
    if not res.ok:
        print(f"[error] {res.detail}", file=sys.stderr)
        return 1
    print("suite ENABLED again.")
    print("Note: if GATEKEEPER_SUITE_DISABLED is exported in your shell, it wins over "
          "settings until the variable leaves the environment.")
    return 0


def command_decisions(args: argparse.Namespace) -> int:
    """Exibe o log diário de decisões de permissão (P05).

    Gravação e exibição são sempre-on. `--date` é validado com `re.fullmatch` (não `$`, que aceita `\\n`
    final) antes de compor o caminho — anti-traversal.
    """
    if getattr(args, "recent", False) or getattr(args, "all", False):
        return _recent_decisions(getattr(args, "all", False))
    date = args.date or time.strftime("%Y-%m-%d")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        print(f"Invalid date: {date!r} (expected YYYY-MM-DD)", file=sys.stderr)
        return 2
    path = config_base_dir() / "gatekeeper-suite" / "decisions" / f"DECISIONS-{date}.jsonl"
    if not path.exists():
        print(f"No record for {date}: {path}", file=sys.stderr)
        return 1
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if args.tail and args.tail > 0:
        lines = lines[-args.tail:]
    print("\n".join(lines))
    return 0


def _recent_decisions(everything: bool) -> int:
    from suite_core import decision_log, project_rules
    from suite_core.i18n import tr
    marcados = decision_log.marked_ids()
    lembrados = {rule["exact"] for rule in project_rules.active()}
    itens = decision_log.recent(blocked_only=not everything)
    for item in itens:
        notas = [nota for nota, vale in (
            (tr("marcada como erro", "marked wrong"), item["id"] in marcados),
            (tr("lembrada", "remembered"), item["exact"] in lembrados),
            (tr("pode ser lembrada", "can be remembered"), item["exact"] and item["exact"] not in lembrados),
        ) if vale]
        hora = time.strftime("%d/%m %H:%M", time.localtime(item["ts"]))
        print(f"{item['id']}  {hora}  {item['decision']:<5} {item['project']}  "
              f"{(item['command'] or item['tool'])[:300]}" + (f"  [{', '.join(notas)}]" if notas else ""))
    if not itens:
        print(tr("Nenhuma decisão para mostrar.", "No decision to show."))
    return 0


def command_rules(args: argparse.Namespace) -> int:
    from suite_core import decision_log, project_rules
    from suite_core.i18n import tr
    if args.rules_command == "allow":
        item = decision_log.find(args.id)
        if item is None:
            print(tr("Decisão não encontrada. Veja os códigos em `decisions --recent`.",
                     "Decision not found. See the ids in `decisions --recent`."), file=sys.stderr)
            return 1
        rule = project_rules.allow(item, args.days)
        if rule is None:
            print(tr("Esta decisão não pode ser lembrada. Só vale para um comando simples de teste ou "
                     "tarefa do projeto, como `npm test` ou `python script.py`.",
                     "This decision cannot be remembered. Only a simple test or task command of the project "
                     "can, such as `npm test` or `python script.py`."), file=sys.stderr)
            return 1
        print(f"[ok] {rule['id']}")
        return 0
    if args.rules_command == "revoke":
        ok = project_rules.revoke(args.id)
        print("[ok]" if ok else tr("Regra não encontrada.", "Rule not found."))
        return 0 if ok else 1
    regras = project_rules.active()
    for rule in regras:
        ate = time.strftime("%d/%m/%Y %H:%M", time.localtime(rule["expires"]))
        print(f"{rule['id']}  {tr('até', 'until')} {ate}  {rule['project']}  {rule['command'][:300]}")
    if not regras:
        print(tr("Nenhuma permissão lembrada.", "No remembered permission."))
    return 0


def command_eval(args: argparse.Namespace) -> int:
    from suite_core import decision_log, model_eval
    from suite_core.i18n import tr
    if args.mark or args.unmark:
        ok = decision_log.mark_wrong(args.mark or args.unmark, wrong=bool(args.mark))
        print("[ok]" if ok else tr("Decisão não encontrada.", "Decision not found."))
        return 0 if ok else 1
    linhas, fora = model_eval.run(args.backend, _settings_env(), args.limit)
    if args.json:
        _print_json({"results": linhas, "skipped": fora})
        return 0 if linhas else 1
    if not linhas:
        print(tr("Nenhum modelo configurado.", "No model configured."), file=sys.stderr)
        return 1
    print(tr("modelo          casos  liberou errado  bloqueou errado  sem resposta  tempo médio",
             "model           cases  wrong allow     wrong block      no answer     average"))
    for linha in linhas:
        media = "-" if linha["avgMs"] is None else f"{linha['avgMs']} ms"
        print(f"{linha['backend']:<15} {linha['cases']:<6} {linha['wrongAllow']:<15} "
              f"{linha['wrongBlock']:<16} {linha['failed']:<13} {media}")
    if fora:
        print(tr("{n} caso(s) marcado(s) ficaram de fora: comando cortado no registro ou edição de arquivo.",
                 "{n} marked case(s) left out: command cut in the log, or a file edit.", n=fora))
    return 0


def command_support_bundle(args: argparse.Namespace) -> int:
    destination = create_support_bundle(args.output, include_logs=args.include_logs)
    print(destination)
    return 0


def _floor_arg(floor: Optional[str]) -> Optional[str]:
    """`strict` was removed on 2026-11-04 and reads as `balanced`; warn instead of failing."""
    if floor == "strict":
        print("Warning: the 'strict' floor was removed; using 'balanced' (Autonomous).", file=sys.stderr)
        return "balanced"
    return floor


def command_explain(args: argparse.Namespace) -> int:
    env = _settings_env()
    chain = [value.strip() for value in env.get("GATEKEEPER_BACKEND_CHAIN", "").split(",") if value.strip()]
    explanation = explain_command(args.command, floor=_floor_arg(args.floor or env.get("GATEKEEPER_AUTO_FLOOR", "balanced")), backend_chain=chain)
    if args.json:
        _print_json(explanation.to_dict())
    else:
        print(f"Risk: {explanation.risk}")
        print(f"Floor: {explanation.floor}")
        print(f"Deterministic stop: {'yes' if explanation.deterministic_stop else 'no'}")
        print("Categories:", ", ".join(explanation.categories) or "none")
        print("Backend chain:", ", ".join(explanation.backend_chain) or "none")
        from suite_core.i18n import tr
        for floor, label in (("balanced", tr("Autônomo", "Autonomous")),
                             ("open", tr("Autônomo total", "Fully autonomous"))):
            print(f"{label}:", tr("parado por regra; nenhum modelo libera",
                                  "stopped by a rule; no model can clear it")
                  if explanation.stops_by_mode.get(floor)
                  else tr("sem parada por regra; segue para a análise",
                          "no rule stops it; goes to the analysis"))
        for note in explanation.notes:
            print("Note:", note)
    return 0


def command_policy(args: argparse.Namespace) -> int:
    directory = args.directory or os.getcwd()
    from suite_core import policy_consent
    from suite_core.i18n import tr
    if args.policy_command == "show":
        policy = load_project_policy(directory)
        if not policy:
            print("No project policy was found.")
            return 1
        _print_json({**policy.to_dict(), "path": str(policy.path), "unreadable": policy.unreadable,
                     "consent": policy_consent.state(policy) or "none"} if policy_consent.loosens(policy) else
                    {**policy.to_dict(), "path": str(policy.path), "unreadable": policy.unreadable})
        return 0
    if args.policy_command == "set":
        path = write_project_policy(
            directory, floor=_floor_arg(args.floor), autonomous=args.autonomous, profile=args.profile,
        )
        print(path)
        if policy_consent.loosens(load_project_policy(directory)):
            print(tr("Para afrouxar o modo, falta o seu aval. O pedido chega na próxima mensagem de uma sessão deste projeto.",
                     "To loosen the mode it still needs your consent. You are asked on the next message of a session in this "
                     "project."), file=sys.stderr)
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
        if summary["headless"]["calls"]:
            h = summary["headless"]
            print(f"claude -p calls: {h['calls']} (US$ {h['costUsd']:.4f} at list price, {h['tokens']} tokens)")
        if summary.get("backendLatencies"):
            print("Backend latency:")
            for backend, stats in sorted(summary["backendLatencies"].items()):
                print(f"  {backend}: p50 {stats['p50Ms']:.0f} ms, p95 {stats['p95Ms']:.0f} ms, max {stats['maxMs']:.0f} ms ({stats['samples']} samples)")
    return 0


def _backend_roster(env: dict) -> list[dict]:
    """Rodada 6: os 8 backends conhecidos (nao so os que estao na cadeia), cada um com o estado
    ativado/desativado -- pra `providers list` mostrar o quadro completo, nao so quem esta
    participando agora."""
    from suite_core import config_registry as reg
    desativados = reg.disabled_backends()
    conhecidos = reg.SETTINGS["GATEKEEPER_BACKEND"].choices
    return [{"backend": nome, "enabled": nome not in desativados} for nome in conhecidos]


def command_providers(args: argparse.Namespace) -> int:
    env = _settings_env()
    if getattr(args, "provider_command", None) in (None, "list"):
        chain = configured_chain(env)
        roster = _backend_roster(env)
        if getattr(args, "json", False):
            _print_json({"chain": list(chain), "backends": roster})
        else:
            print("Configured provider chain:", ", ".join(chain) or "none")
            print("Backends:")
            for item in roster:
                marca = "on " if item["enabled"] else "OFF"
                print(f"  [{marca}] {item['backend']}")
        return 0 if chain else 1
    if args.provider_command in ("enable", "disable"):
        from suite_core import config_registry as reg
        nome = str(args.backend).strip().lower()
        conhecidos = reg.SETTINGS["GATEKEEPER_BACKEND"].choices
        if nome not in conhecidos:
            msg = f"unknown backend: {nome} (accepted: {' | '.join(conhecidos)})"
            if getattr(args, "json", False):
                _print_json({"ok": False, "detail": msg})
            else:
                print(msg)
            return 2
        atuais = set(reg.disabled_backends())
        if args.provider_command == "disable":
            atuais.add(nome)
        else:
            atuais.discard(nome)
        novo_csv = ",".join(sorted(atuais))
        ok, detalhe = _configure_route("GATEKEEPER_BACKEND_DISABLED", novo_csv, advanced=False)
        if getattr(args, "json", False):
            _print_json({"ok": ok, "detail": detalhe, "backend": nome,
                        "enabled": args.provider_command == "enable"})
        else:
            print(detalhe if not ok else
                 f"{nome}: {'enabled' if args.provider_command == 'enable' else 'disabled'}")
        return 0 if ok else 1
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
            print(("OK: " if probe.ok else "FAILED: ") + probe.detail)
            if probe.remediation:
                print("  ->", probe.remediation)
            if probe.ok:
                print("  The owner's tap cannot be checked without interaction; to cover it, "
                      "run `gatekeeper-suite remote confirm`.")
        return 0 if probe.ok else 1
    if args.remote_command == "confirm":
        try:
            result = confirm_receipt(env, timeout=args.timeout)
        except RemoteUnconfigured as exc:
            print("FAILED:", exc)
            return 1
        if getattr(args, "json", False):
            _print_json(result.to_dict())
        else:
            for step in result.steps:
                print(f"[{'OK  ' if step.ok else 'FAIL'}] {step.name}: {step.detail}")
            print()
            print(("OK: " if result.confirmed else "FAILED: ") + result.detail)
        return 0 if result.confirmed else 1
    return 2


def _local(stamp: Optional[str]) -> str:
    """ISO UTC rendered in the machine's zone. Claude Code says '9pm'; the state file said
    `2026-07-28T15:59:59+00:00`, and reconciling the two by hand is how a reset gets
    misread."""
    if not stamp:
        return "-"
    from suite_core.datetime_format import to_local
    local = to_local(stamp)
    if local is None:
        return str(stamp)
    # `%Z` on Windows expands to "Hora oficial do Brasil"; the numeric offset is compact and
    # unambiguous, which is what matters when comparing against Claude Code's "9pm".
    offset = local.strftime("%z")
    return local.strftime("%d/%m %H:%M") + (f" UTC{offset[:3]}:{offset[3:]}" if offset else "")


def _parse_until(raw: str) -> str:
    """Accepts `90m`, `2h`, or a wall clock `23:00` in the local zone."""
    from datetime import datetime, timedelta
    text = str(raw).strip().lower()
    if text.endswith(("m", "h")) and text[:-1].replace(".", "", 1).isdigit():
        minutes = float(text[:-1]) * (60.0 if text.endswith("h") else 1.0)
        return (datetime.now().astimezone() + timedelta(minutes=minutes)).isoformat()
    parsed = datetime.strptime(text, "%H:%M").time()
    now = datetime.now().astimezone()
    target = now.replace(hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0)
    if target <= now:                      # um horario ja passado significa amanha
        target += timedelta(days=1)
    return target.isoformat()


def command_broker(args: argparse.Namespace) -> int:
    """`broker status|stop [--hold MIN]|resume` — a CLI do SUB-08.

    `stop --hold` derruba o transporte remoto por N minutos: pede confirmação e imprime o
    prazo ANTES de agir (mesmo padrão do repair/rollback). Sem `--hold`, o daemon do governor
    ressuscita o broker em segundos (medido no gate: ~11s) — o aviso diz isso.
    """
    import time as _time

    from suite_core.remote import broker_process as bp

    if args.broker_command == "status":
        estado = bp.broker_status()
        held = estado.get("held_until")
        linhas = [
            f"announced:   {'yes' if estado['announced'] else 'no'}",
            f"pid:         {estado['pid'] or '-'} ({'alive' if estado['pid_alive'] else 'dead/absent'})",
            f"health:      {'OK' if estado['healthy'] else 'no answer'}",
            f"lease poll:  {('pid ' + str(estado['poll_lease_other_pid'])) if estado['poll_lease_other_pid'] else 'free/own'}",
            f"pause:       {('until ' + _time.strftime('%H:%M', _time.localtime(held))) if held else 'none'}",
        ]
        print("\n".join(linhas))
        return 0

    if args.broker_command == "resume":
        ok = bp.resume_broker()
        if ok:
            print("Pause removed; the governor daemon can bring the broker back on the next cycle.")
            return 0
        print("Could not remove the pause file.", file=sys.stderr)
        return 1

    # stop [--hold MIN]
    hold_min = getattr(args, "hold", None)
    hold_s: Optional[float] = None
    if hold_min is not None:
        try:
            hold_s = max(1.0, float(hold_min) * 60.0)
        except (TypeError, ValueError):
            print(f"Invalid --hold {hold_min!r}. Use minutes, e.g. --hold 10.")
            return 2
        ate = _time.strftime("%H:%M", _time.localtime(_time.time() + min(hold_s, bp.HOLD_MAX_S)))
        print(f"The broker will stop and the daemon will NOT bring it back until {ate} — "
              "remote permissions and questions are UNAVAILABLE during that time.")
    else:
        print("The broker will stop, but WITHOUT --hold the governor daemon brings it back in "
              "seconds (measured: ~11s). Use --hold N for a real pause.")
    if not getattr(args, "yes", False):
        try:
            resposta = input("Continue? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 130
        if resposta not in {"y", "yes", "s", "sim"}:
            print("Cancelled.")
            return 0
    ok = bp.stop_broker(hold_for_s=hold_s)
    if ok:
        print("Broker stopped." + (" Pause recorded." if hold_s is not None else ""))
        return 0
    print("Stop NOT confirmed (announced broker alive and unreachable, or the drain "
          "did not finish in time).", file=sys.stderr)
    return 1


def _apply_env(env: dict[str, str]) -> bool:
    """Grava as chaves pelo canal certo e diz o que falhou."""
    falhas = []
    for key, value in env.items():
        ok, detail = _configure_route(key, value, advanced=True)
        if not ok:
            falhas.append(f"{key}: {detail}")
    for falha in falhas:
        print(f"[error] {falha}", file=sys.stderr)
    return not falhas


def _setup_prompt():
    """O mesmo prompt do instalador; None fora de um terminal."""
    from suite_core.i18n import tr
    if not (sys.stdin.isatty() and sys.stdout.isatty()):  # no Windows, NUL diz que é terminal
        print(tr("Este comando faz perguntas: rode num terminal.",
                 "This command asks questions: run it in a terminal."), file=sys.stderr)
        return None
    from installer_wizard import Prompt
    return Prompt()


def command_telegram(args: argparse.Namespace) -> int:
    from installer_wizard import UserCancelled, configure_telegram, telegram_diagnostic
    from suite_core.i18n import tr
    prompt = _setup_prompt()
    if prompt is None:
        return 2
    try:
        env = configure_telegram(prompt, _settings_env(), ask=False)
        if not _apply_env(env):
            return 1
        check = telegram_diagnostic(_settings_env())
        if not check.ok:
            prompt.error(f"{check.detail}. {check.remediation}")
            return 1
        prompt.success(tr("Telegram conectado.", "Telegram connected."))
        if prompt.confirm(tr("Enviar uma permissão de teste para você tocar agora?",
                             "Send a test permission for you to tap now?")):
            args.remote_command, args.timeout, args.json = "confirm", 300.0, False
            return command_remote(args)
    except UserCancelled:
        return 130
    return 0


def _restart_daemon() -> bool:
    try:
        from governor.monitor import spawn_detached, stop_running_monitor
    except ImportError:
        return False
    stop_running_monitor()
    return bool(spawn_detached())


def _miniapp_setup(args: argparse.Namespace) -> int:
    from installer_wizard import UserCancelled
    from suite_core import connect
    from suite_core.i18n import tr
    from suite_core.miniapp import tunnel
    if _settings_env().get("GATEKEEPER_REMOTE") != "telegram":
        print(tr("Conecte o Telegram primeiro: gatekeeper-suite telegram setup",
                 "Connect Telegram first: gatekeeper-suite telegram setup"), file=sys.stderr)
        return 1
    prompt = _setup_prompt()
    if prompt is None:
        return 2
    try:
        env = connect.plan(prompt, page_url=args.page_url or "", api_url=args.api_url or "")
    except UserCancelled:
        return 130
    except ValueError as erro:
        print(tr("Endereço inválido, use https: {u}", "Invalid address, use https: {u}", u=erro), file=sys.stderr)
        return 2
    if not _apply_env(env):
        return 1
    if not _restart_daemon():
        prompt.warning(tr("O serviço em segundo plano não subiu agora; ele sobe na próxima sessão do Claude Code.",
                          "The background service did not start now; it starts with the next Claude Code session."))
        return 1
    prompt.info(tr("Esperando a Mini App ficar no ar (até 90 s)...", "Waiting for the Mini App to come up (up to 90 s)..."))
    if connect.wait_public(tunnel.public_url, tunnel.probe_public):
        prompt.success(tr("Pronto. Abra o chat do seu bot e toque no botão de menu.",
                          "Done. Open the chat with your bot and tap the menu button."))
        return 0
    prompt.warning(tr("Gravado, mas o endereço público ainda não respondeu. Confira com: gatekeeper-suite miniapp status",
                      "Saved, but the public address has not answered yet. Check with: gatekeeper-suite miniapp status"))
    return 1


def _miniapp_export(args: argparse.Namespace) -> int:
    from suite_core import connect
    from suite_core.i18n import tr
    try:
        total = connect.export_page(args.directory, Path(__file__).resolve().parent)
    except FileExistsError as erro:
        print(tr("A pasta não está vazia: {p}", "The folder is not empty: {p}", p=erro), file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(tr("A página não acompanha esta cópia. Use: npx @gvom/gatekeeper-suite miniapp export <pasta>",
                 "This copy does not carry the page. Use: npx @gvom/gatekeeper-suite miniapp export <folder>"),
              file=sys.stderr)
        return 1
    print(f"[ok] {total} -> {args.directory}")
    return 0


def command_miniapp(args: argparse.Namespace) -> int:
    """`miniapp status|stop` — Arco C. Sem --hold: o daemon ressuscita a API no ciclo seguinte
    enquanto GATEKEEPER_MINIAPP_ENABLED=true; para parar de verdade, desligue a chave."""
    if args.miniapp_command == "setup":
        return _miniapp_setup(args)
    if args.miniapp_command == "export":
        return _miniapp_export(args)
    from suite_core.miniapp import api_process as ap
    from suite_core.miniapp import tunnel as tn

    if args.miniapp_command == "status":
        estado = ap.miniapp_status()
        url = tn.public_url()
        # O health local sozinho escondeu por dias um tunel com hostname ja inexistente.
        publico = ("OK" if tn.probe_public(url) else "no answer") if url else "-"
        print("\n".join([
            f"announced:   {'yes' if estado['announced'] else 'no'}",
            f"pid:         {estado['pid'] or '-'} ({'alive' if estado['pid_alive'] else 'dead/absent'})",
            f"port:        {estado['port'] or '-'}",
            f"health:      {'OK' if estado['healthy'] else 'no answer'}",
            f"public url:  {url or '-'}",
            f"public:      {publico}",
        ]))
        return 0
    print("The Mini App API will stop. With GATEKEEPER_MINIAPP_ENABLED=true the daemon brings it "
          "back on the next cycle; turn the key off to stop it for good.")
    if not getattr(args, "yes", False):
        try:
            resposta = input("Continue? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 130
        if resposta not in {"y", "yes", "s", "sim"}:
            print("Cancelled.")
            return 0
    if ap.stop_miniapp():
        print("Mini App API stopped.")
        return 0
    print("Stop NOT confirmed.", file=sys.stderr)
    return 1


def command_governor(args: argparse.Namespace) -> int:
    from governor.config import load_config
    from governor.metrics import MetricsUnavailable, UsageMetricsProvider
    from governor.monitor import monitor_is_stale, package_version
    from governor.state_store import GlobalPauseStateStore
    config = load_config()
    store = GlobalPauseStateStore(config)
    state = store.read()

    if args.governor_command == "restart":
        from governor.monitor import spawn_detached, stop_running_monitor
        stopped = stop_running_monitor()
        print(f"Previous daemon: {'stopped pid=' + str(stopped) if stopped else 'none alive'}")
        started = spawn_detached()
        print(f"New daemon: {'started' if started else 'did NOT start'} "
              f"(build {package_version()})")
        return 0 if started else 1

    if args.governor_command in ("on", "off"):
        from suite_core import settings_writer
        ligar = args.governor_command == "on"
        res = settings_writer.set_key("GOVERNOR_ENABLED", "true" if ligar else "false", require_editable=False)
        if not res.ok:
            print(f"[error] {res.detail}", file=sys.stderr)
            return 1
        print("governor ON: sessions pause before the usage limit is hit." if ligar else
              "governor OFF: nothing pauses because of usage. Per-session pauses, Telegram and the Mini App keep working.")
        return 0

    if args.governor_command == "override":
        if getattr(args, "clear", False):
            store.clear_override()
            print("Override removed; the pause applies again right away.")
            return 0
        if not getattr(args, "until", None):
            print("Provide --until (e.g. 90m, 2h, 23:00) or --clear.")
            return 2
        try:
            until = _parse_until(args.until)
        except ValueError:
            print(f"Invalid --until {args.until!r}. Use 90m, 2h or 23:00.")
            return 2
        store.set_override(until, reason=getattr(args, "reason", None) or "no reason given")
        print(f"Pause suspended until {_local(until)} (reason: "
              f"{getattr(args, 'reason', None) or 'no reason given'}).")
        print("  The pause stays on record; only the barrier stops blocking.")
        return 0

    windows = {}
    try:
        snapshot = UsageMetricsProvider(config).fetch_usage(force=True)
        windows = {name: window for name, window in snapshot.windows.items()}
    except MetricsUnavailable as error:
        windows = {}
        metrics_error = str(error)
    else:
        metrics_error = None

    # The monitor records threshold, trend and projection per window; a live snapshot only has
    # utilization and reset. Merge, or the richer half is thrown away — which is exactly the
    # observability this command exists to show.
    merged = {name: dict(values) for name, values in (state.windows or {}).items()
              if isinstance(values, dict)}
    for name, window in windows.items():
        entry = merged.setdefault(name, {})
        entry["utilization"] = window.utilization
        entry["resetsAt"] = window.resets_at.isoformat() if window.resets_at else None
    payload = {
        **state.to_dict(),
        "enabled": state.enforced,
        "monitorStale": monitor_is_stale(state, config),
        "installedMonitorVersion": package_version(),
        "overrideActive": state.override_active(),
        "windows": merged,
        "metricsError": metrics_error,
    }
    if getattr(args, "json", False):
        _print_json(payload)
        return 0 if not payload["monitorStale"] else 1

    if not state.enforced:
        print("Governor: OFF (turn on with `gatekeeper-suite governor on`)")
    print(f"State: {state.state}" + ("  [OVERRIDE ACTIVE]" if state.override_active() else ""))
    print(f"Reason: {state.reason or '-'}   |   blocking: "
          f"{'no' if state.allows_execution() else 'yes'}")
    if state.override_active():
        print(f"Override until {_local(state.override_until)} — {state.override_reason or '-'}")
    print()
    if merged:
        for name, entry in sorted(merged.items()):
            ceiling = entry.get("threshold")
            rate = entry.get("burnRatePerMin")
            projection = entry.get("minutesTo100")
            print(f"  {name:11} usage={str(entry.get('utilization')):>6}%"
                  f"  limit={'-' if ceiling is None else f'{ceiling:.0f}%'}"
                  f"  rate={'-' if rate is None else f'{rate:+.2f}%/min'}"
                  f"  to 100%={'-' if projection is None else ('never' if projection == float('inf') else f'{projection:.0f} min')}"
                  f"  reset={_local(entry.get('resetsAt'))}")
    else:
        print(f"  metrics unavailable: {metrics_error}")
    print()
    print(f"Monitor: version in state={state.monitor_version or '-'} "
          f"installed={package_version()} pid={state.monitor_pid or '-'}")
    print(f"         last heartbeat={_local(state.monitor_heartbeat_at)}")
    if monitor_is_stale(state, config):
        print("  [!] no live monitor stamped the state; run `gatekeeper-suite governor restart`")
        return 1
    if state.monitor_version and state.monitor_version != package_version():
        print("  [!] the daemon runs a different build from the installed one; restart it")
        return 1
    return 0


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
            shutil.which("npx") or "npx", "--yes", "@gvom/gatekeeper-suite@latest", "install",
            "--non-interactive", "--no-config",
        ]
        return subprocess.run(command, check=False).returncode
    print("Automatic remote update is only available for npm installations. Download a release or run the repository installer.", file=sys.stderr)
    return 2


def command_manifest(args: argparse.Namespace) -> int:
    """Inspects and prunes run manifests.

    `prune` simulates by default. A cleanup routine that deletes unless told otherwise is exactly
    how live work disappears, and a manifest is the only record of what a run had left to do.
    """
    from suite_core.run_manifest import ManifestStore

    store = ManifestStore()
    session = os.environ.get("CLAUDE_SESSION_ID", "")

    if args.manifest_command == "phase":
        # O buraco que este comando fecha: `manifest_bootstrap.py` abre o manifesto sozinho
        # (hook em ExitPlanMode), mas nada instalado jamais chamava `record_phase()` — o Stop
        # verifier ficava vendo toda fase como "planned" para sempre, e a unica forma de fechar
        # uma fase era ler o codigo-fonte dos tres modulos e chamar a API Python direto. Medido
        # em sessao real: 58 turnos de Stop bloqueando por isso.
        sessao_alvo = args.session or session
        if not sessao_alvo:
            print("error: no session id — pass --session or set CLAUDE_SESSION_ID",
                  file=sys.stderr)
            return 2
        if args.status == "skipped" and not args.reason.strip():
            print("error: skipping an item needs --reason", file=sys.stderr)
            return 2
        if args.status == "done" and not args.evidence:
            print("error: done needs --evidence: a changed file, a commit or a command you ran",
                  file=sys.stderr)
            return 2
        try:
            manifesto = store.record_phase(sessao_alvo, args.phase_id, args.status,
                                           evidence=args.evidence, error=args.error, note=args.reason)
        except (KeyError, ValueError) as erro:
            print(f"error: {erro}", file=sys.stderr)
            return 2
        fase = manifesto.phase(args.phase_id)
        if args.json:
            print(json.dumps(fase.to_dict(), ensure_ascii=False, indent=2))
            return 0
        rotulo = f"{fase.id}: {fase.status}"
        if fase.evidence:
            rotulo += f" (evidence: {', '.join(fase.evidence)})"
        print(rotulo)
        pendentes = manifesto.pending()
        if pendentes:
            print(f"phases still open: {', '.join(p.id for p in pendentes)}")
        else:
            print("phases still open: none")
        return 0

    if args.manifest_command == "suggest":
        from suite_core import suggestions
        alvo = args.session or session
        if not alvo:
            print("error: no session id — pass --session or set CLAUDE_SESSION_ID", file=sys.stderr)
            return 2
        try:
            nova = suggestions.add(alvo, title=args.title, why=args.why, impact=args.impact, risk=args.risk,
                                   priority=args.priority, effort=args.effort, group=args.group)
        except (ValueError, OSError, RuntimeError) as erro:
            print(f"error: {erro}", file=sys.stderr)
            return 2
        print(json.dumps(nova.to_dict(), ensure_ascii=False, indent=2) if args.json
              else f"suggestion {nova.status}: {nova.title}")
        return 0

    if args.manifest_command == "sweep":
        report = store.sweep_abandoned(idle_days=args.idle_days, current_session=session,
                                       dry_run=not args.apply)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        verb = "would mark" if report["dryRun"] else "marked"
        print(f"{verb} ABANDONED: {len(report['marked'])} (idle > {args.idle_days:g}d)")
        for item in report["marked"]:
            print(f"  - {item['file']}  {item['openPhases']} open phase(s)")
        if report["dryRun"]:
            print("simulation only; pass --apply to close them")
        return 0

    if args.manifest_command == "prune":
        report = store.prune(older_than_days=args.older_than, current_session=session,
                             include_completed=args.include_completed,
                             include_cancelled=args.include_cancelled,
                             dry_run=not args.apply)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        verb = "would remove" if report["dryRun"] else "removed"
        print(f"{verb}: {len(report['removed'])} | kept: {len(report['kept'])} "
              f"(retention {args.older_than:g}d)")
        for item in report["removed"]:
            print(f"  - {item['file']}  {item['lifecycle']}  closed {item['closedAt']}")
        for item in report["kept"][:20]:
            print(f"  = {item['file']}: {item['reason']}")
        if len(report["kept"]) > 20:
            print(f"  = ... {len(report['kept']) - 20} more kept")
        if report["dryRun"]:
            print("simulation only; pass --apply to remove")
        return 0

    from suite_core.run_manifest import RunManifest, runs_dir
    from suite_core.paths import load_json

    linhas = []
    for caminho in sorted(runs_dir().glob("*.json")):
        dados = load_json(caminho, None)
        if not isinstance(dados, dict) or not dados.get("sessionId"):
            continue
        try:
            manifesto = RunManifest.from_dict(dados)
        except Exception:
            continue
        bloqueio = store.protected(manifesto, current_session=session)
        linhas.append({
            "session": manifesto.session_id, "goal": manifesto.goal[:60],
            "lifecycle": manifesto.lifecycle, "state": manifesto.state,
            "closedAt": manifesto.closed_at, "openPhases": len(manifesto.pending()),
            "pendingInteraction": manifesto.pending_interaction,
            "openInteractions": [f"{i.type}:{i.id} ({i.status})"
                                 for i in manifesto.open_interactions()],
            "protected": bloqueio,
        })
    if args.json:
        print(json.dumps(linhas, ensure_ascii=False, indent=2))
        return 0
    if not linhas:
        print("no run manifests")
        return 0
    for item in linhas:
        marca = "*" if item["session"] == session else " "
        print(f"{marca} {item['session'][:12]}  {item['lifecycle']:<9} {item['state']:<22} "
              f"open={item['openPhases']}  {item['goal']}")
        if item["protected"]:
            print(f"    protected: {item['protected']}")
        for interacao in item["openInteractions"]:
            print(f"    awaiting: {interacao}")
    print("* = current session" if session else "(CLAUDE_SESSION_ID unset: no session is protected "
          "as current)")
    return 0


def command_sessions(args) -> int:
    from suite_core import session_commands as sc
    try:
        if args.sessions_command == "list":
            rows = sc.sessions()
            if args.json:
                print(json.dumps(rows, ensure_ascii=False, indent=2))
                return 0
            for row in rows:
                print(f"{row['id'][:8]}  {row['mode']:<6}  {'paused' if row['paused'] else 'active':<6}  "
                      f"live={'on' if row['live'] else 'off'}  {row['cwd']}")
            if not rows:
                print("no open session")
            return 0
        session = sc.resolve(args.session)
        if args.sessions_command == "pause":
            sc.pause(session)
            print(f"paused: {session[:8]}")
        elif args.sessions_command == "resume":
            print(f"resumed: {session[:8]}" + (" (sent \"continue\")" if sc.resume(session) else ""))
        elif args.sessions_command == "mode":
            sc.set_mode(session, args.mode)
            print(f"mode {args.mode}: {session[:8]}")
        else:
            sc.set_live(session, args.state == "on")
            print(f"live {args.state}: {session[:8]}")
    except sc.CommandError as exc:
        print(f"[gatekeeper-suite] {exc}", file=sys.stderr)
        return 1
    return 0


def _print_link(row: dict) -> None:
    from suite_core.link_roles import members
    roles = row.get("roles") or {}
    sides = " <-> ".join(f"{sid[:8]} ({roles.get(sid, 'free')})" for sid in members(row))
    print(f"{row['id']}  {row['kind']}  {sides}" + (f"  goal: {row['goal']}" if row.get("goal") else ""))


def command_link(args) -> int:
    from suite_core import session_commands as sc
    try:
        if args.link_command == "list":
            rows = sc.links()
            if args.json:
                print(json.dumps(rows, ensure_ascii=False, indent=2))
                return 0
            for row in rows:
                _print_link(row)
            if not rows:
                print("no active link")
        elif args.link_command == "remove":
            sc.unlink(args.link)
            print("link closed")
        elif args.link_command == "invite":
            print(sc.invite(args.session))
        elif args.link_command == "add":
            _print_link(sc.link(args.a, args.b))
        elif args.link_command == "accept":
            _print_link(sc.accept(args.code, args.session))
        else:
            _print_link(sc.set_roles(args.link, args.first, args.second, goal=args.goal))
    except sc.CommandError as exc:
        print(f"[gatekeeper-suite] {exc}", file=sys.stderr)
        return 1
    return 0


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

    configure = sub.add_parser(
        "configure",
        help="change any installed setting without the install wizard")
    configure.add_argument("--set", action="append", metavar="KEY=VALUE",
                           help="write one key surgically (repeatable)")
    configure.add_argument("--unset", action="append", metavar="KEY",
                           help="remove the key from settings; back to the registry default")
    configure.add_argument("--list", action="store_true",
                           help="print current x default x description (essentials only)")
    configure.add_argument("--all", action="store_true",
                           help="with --list: every editable key, not just essentials")
    configure.add_argument("--find", metavar="TERM",
                           help="search keys by name or description")
    configure.add_argument("--group", help="restrict to a category or subgroup")
    configure.add_argument("--advanced", action="store_true",
                           help="expose EVERY registry key, with warnings on critical ones")
    configure.add_argument("--preset", choices=("recommended", "private"),
                           help="re-apply an installer profile without the wizard")
    configure.add_argument("--dry-run", action="store_true",
                           help="with --preset: show the diff without writing")
    configure.set_defaults(func=command_configure)

    disable = sub.add_parser("disable", help="turn the whole suite into an immediate passthrough")
    disable.set_defaults(func=command_disable)
    enable = sub.add_parser("enable", help="turn the suite back on")
    enable.set_defaults(func=command_enable)

    decisions = sub.add_parser("decisions", help="show the daily permission-decision audit log")
    decisions.add_argument("--date", help="day to read (YYYY-MM-DD; default: today)")
    decisions.add_argument("--tail", type=int, default=50, help="show only the last N lines (default: 50; 0 = all)")
    decisions.add_argument("--recent", action="store_true",
                           help="list what interrupted you today and yesterday, with ids")
    decisions.add_argument("--all", action="store_true", help="like --recent, automatic approvals included")
    decisions.set_defaults(func=command_decisions)

    rules = sub.add_parser("rules", help="remembered permissions: one exact command, one folder, with a deadline")
    rules_sub = rules.add_subparsers(dest="rules_command", required=True)
    rules_sub.add_parser("list", help="show the active ones")
    rules_allow = rules_sub.add_parser("allow", help="remember the exact call of a decision")
    rules_allow.add_argument("id", help="id from `decisions --recent`")
    rules_allow.add_argument("--days", type=int, default=7, help="deadline in days (1 to 30; default: 7)")
    rules_revoke = rules_sub.add_parser("revoke", help="ask again from now on")
    rules_revoke.add_argument("id", help="id from `rules list`")
    rules.set_defaults(func=command_rules)

    evaluation = sub.add_parser("eval", help="compare the analysis models on cases with a known answer")
    evaluation.add_argument("--backend", action="append", help="model to test (repeatable; default: the whole chain)")
    evaluation.add_argument("--limit", type=int, default=0, help="use only the first N cases")
    evaluation.add_argument("--json", action="store_true")
    evaluation.add_argument("--mark", metavar="ID", help="add a wrong decision to the cases (id from `decisions --recent`)")
    evaluation.add_argument("--unmark", metavar="ID", help="take a decision out of the cases")
    evaluation.set_defaults(func=command_eval)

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
    # Rodada 6: liga/desliga um backend individualmente -- desativado, e pulado em qualquer
    # cadeia (mesmo listado em GATEKEEPER_BACKEND_CHAIN ou pedido explicitamente).
    provenable = provsub.add_parser("enable", help="turn one backend back on")
    provenable.add_argument("backend"); provenable.add_argument("--json", action="store_true")
    provdisable = provsub.add_parser("disable", help="turn one backend off, skipped even if in the chain")
    provdisable.add_argument("backend"); provdisable.add_argument("--json", action="store_true")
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
                            help="seconds to wait for the tap (default 300 = 5 min)")
    remconfirm.add_argument("--json", action="store_true")
    remote.set_defaults(func=command_remote, remote_command="check", timeout=20.0, json=False)

    governor = sub.add_parser("governor", help="inspect the usage governor and override its pause")
    govsub = governor.add_subparsers(dest="governor_command")
    govstatus = govsub.add_parser("status", help="usage per window, trend, monitor liveness")
    govstatus.add_argument("--json", action="store_true")
    govsub.add_parser("on", help="pause sessions before the usage limit is hit (default)")
    govsub.add_parser("off", help="never pause because of usage; applies right away")
    govover = govsub.add_parser("override", help="suspend the pause, on the record")
    govover.add_argument("--until", help="90m, 2h or 23:00 (local time)")
    govover.add_argument("--reason", help="recorded in the state and in the log")
    govover.add_argument("--clear", action="store_true", help="remove o override agora")
    govover.add_argument("--json", action="store_true")
    govrestart = govsub.add_parser(
        "restart", help="recycle the daemon so a fix on disk takes effect")
    govrestart.add_argument("--json", action="store_true")
    governor.set_defaults(func=command_governor, governor_command="status", json=False)

    sessions = sub.add_parser("sessions", help="list, pause, resume or change the mode of open sessions")
    sessub = sessions.add_subparsers(dest="sessions_command")
    sessub.add_parser("list", help="open sessions, with mode and pause").add_argument("--json", action="store_true")
    for name, text in (("pause", "hold the next tool call of a session"), ("resume", "let a paused session go on")):
        item = sessub.add_parser(name, help=text)
        item.add_argument("session", nargs="?", default="", help="first characters of the id; optional with one session")
    sesmode = sessub.add_parser("mode", help="manual, auto (Autonomous) or total (Full autonomous)")
    sesmode.add_argument("mode", choices=("manual", "auto", "total"))
    sesmode.add_argument("session", nargs="?", default="")
    seslive = sessub.add_parser("live", help="terminal mirror of one session on Telegram")
    seslive.add_argument("state", choices=("on", "off"))
    seslive.add_argument("session", nargs="?", default="")
    sessions.set_defaults(func=command_sessions, sessions_command="list", json=False)

    link = sub.add_parser("link", help="link two sessions so that they can work together")
    linksub = link.add_subparsers(dest="link_command")
    linksub.add_parser("list", help="active links, roles and goal").add_argument("--json", action="store_true")
    linkadd = linksub.add_parser("add", help="link two open sessions of this computer")
    linkadd.add_argument("a"); linkadd.add_argument("b")
    linksub.add_parser("remove", help="close a link").add_argument("link")
    linksub.add_parser("invite", help="code to link a session of another computer").add_argument("session", nargs="?", default="")
    linkaccept = linksub.add_parser("accept", help="use a code made on the other computer")
    linkaccept.add_argument("code"); linkaccept.add_argument("session", nargs="?", default="")
    linkroles = linksub.add_parser("roles", help="who does what; order as shown by `link list`")
    linkroles.add_argument("link"); linkroles.add_argument("first"); linkroles.add_argument("second")
    linkroles.add_argument("--goal")
    link.set_defaults(func=command_link, link_command="list", json=False)

    broker = sub.add_parser("broker", help="inspect, stop and pause the hybrid Telegram broker")
    brsub = broker.add_subparsers(dest="broker_command")
    brsub.add_parser("status", help="announced/alive/health, poll lease owner, active pause")
    brstop = brsub.add_parser(
        "stop", help="drain and stop; WITHOUT --hold the governor daemon resurrects it in seconds")
    brstop.add_argument("--hold", type=float, metavar="MIN",
                        help="real pause: the daemon does not bring the broker back for MIN minutes "
                             "(max 60); remote is unavailable meanwhile")
    brstop.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    brsub.add_parser("resume", help="remove the pause so the daemon can bring the broker back")
    broker.set_defaults(func=command_broker, broker_command="status", hold=None, yes=False)

    telegram = sub.add_parser("telegram", help="connect a Telegram bot to answer from your phone")
    telegram_sub = telegram.add_subparsers(dest="telegram_command", required=True)
    telegram_sub.add_parser("setup", help="bot, chat and a test permission, step by step")
    telegram.set_defaults(func=command_telegram)

    miniapp = sub.add_parser("miniapp", help="set up, inspect and stop the Telegram Mini App")
    masub = miniapp.add_subparsers(dest="miniapp_command")
    masub.add_parser("status", help="announced/alive/health, port, public url")
    masetup = masub.add_parser("setup", help="turn the Mini App on, step by step")
    masetup.add_argument("--page-url", help="address of your own copy of the page (https)")
    masetup.add_argument("--api-url", help="fixed https address that points to this computer's API port")
    maexport = masub.add_parser("export", help="copy the page files to host them yourself")
    maexport.add_argument("directory")
    mastop = masub.add_parser("stop", help="terminate the Mini App API process")
    mastop.add_argument("-y", "--yes", action="store_true")
    miniapp.set_defaults(func=command_miniapp, miniapp_command="status", yes=False)

    manifest = sub.add_parser("manifest", help="inspect and prune run manifests")
    mansub = manifest.add_subparsers(dest="manifest_command")
    manlist = mansub.add_parser("list", help="one line per manifest, with removal protection")
    manlist.add_argument("--json", action="store_true")
    mansweep = mansub.add_parser("sweep", help="close runs idle for too long as ABANDONED")
    mansweep.add_argument("--idle-days", dest="idle_days", type=float, default=3.0)
    mansweep.add_argument("--apply", action="store_true",
                          help="actually close them; without it nothing changes")
    mansweep.add_argument("--json", action="store_true")
    manprune = mansub.add_parser("prune", help="remove closed, expired manifests (simulates by default)")
    manprune.add_argument("--older-than", dest="older_than", type=float, default=14.0,
                          help="retention in days (default 14)")
    manprune.add_argument("--include-completed", action="store_true",
                          help="also consider COMPLETED manifests")
    manprune.add_argument("--include-cancelled", action="store_true",
                          help="also consider CANCELLED manifests")
    manprune.add_argument("--apply", action="store_true",
                          help="actually remove; without it nothing is deleted")
    manprune.add_argument("--dry-run", dest="dry_run", action="store_true",
                          help="explicit simulation (the default already simulates)")
    manprune.add_argument("--json", action="store_true")
    manphase = mansub.add_parser(
        "phase", help="record a phase's status in the current run's manifest "
        "(what the Stop completion check reads)")
    manphase.add_argument("phase_id")
    manphase.add_argument("status", choices=PHASE_STATUSES)
    manphase.add_argument("--session", default="",
                          help="session id (defaults to $CLAUDE_SESSION_ID)")
    manphase.add_argument("--evidence", action="append", default=[],
                          help="what proves the phase is done: a file changed in this run, a commit "
                          "or a command that ran (repeatable)")
    manphase.add_argument("--reason", default="",
                          help="why the item does not need doing, required for status skipped")
    manphase.add_argument("--error", default="",
                          help="failure description, for status blocked/failed")
    manphase.add_argument("--json", action="store_true")
    mansug = mansub.add_parser("suggest", help="record an improvement outside the request; the owner decides")
    mansug.add_argument("--session", default="", help="session id (defaults to $CLAUDE_SESSION_ID)")
    mansug.add_argument("--title", required=True, help="what would be done, in one line")
    mansug.add_argument("--why", default="", help="why it is worth doing")
    for campo in ("impact", "risk", "priority", "effort", "group"):
        mansug.add_argument(f"--{campo}", default="")
    mansug.add_argument("--json", action="store_true")
    manifest.set_defaults(func=command_manifest, manifest_command="list", json=False)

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
    # Console Windows usa cp1252 e um '→' num detail derruba o comando INTEIRO com
    # UnicodeEncodeError depois de a gravação já ter acontecido (medido no configure
    # --set UI_LANGUAGE). Degradar o glifo é melhor que mentir falha.
    for stream in (sys.stdout, sys.stderr):
        try:
            # Redirecionada, a saída sairia em cp1252 e os acentos chegariam quebrados a quem lê UTF-8.
            if stream.isatty() or os.environ.get("PYTHONIOENCODING"):
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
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
