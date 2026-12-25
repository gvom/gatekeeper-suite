#!/usr/bin/env python
"""gatekeeper-suite installer.

Interactive terminals get a guided setup wizard. Automation keeps the original
idempotent behavior through ``--non-interactive``.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import time
from dataclasses import replace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from suite_core.diff import InstallationDiff, compute_env_diff
from suite_core.drafts import DraftStore, SetupDraft
from suite_core.manifest import ManifestStore
from suite_core.paths import atomic_write_json as shared_atomic_write_json, suite_dir as shared_suite_dir
from suite_core.profiles import ProfileStore
from suite_core.providers import probe_chain
from suite_core.secrets import SecretStore, is_secret_name, split_secret_env
from suite_core.transaction import InstallationTransaction, prune_transactions
from suite_core.telemetry import record_event
from scripts.harden_gatekeeper import harden_file as harden_gatekeeper_file

from installer_wizard import (
    COMPONENT_GATEKEEPER,
    COMPONENT_GOVERNOR,
    MANAGED_ENV_KEYS,
    VALID_COMPONENTS,
    InstallPlan,
    NO_MODEL_ENV,
    Prompt,
    UserCancelled,
    VisualUIUnavailable,
    build_interactive_plan,
    create_prompt,
    component_selection,
    existing_settings_env,
    backend_diagnostics,
    configure_gatekeeper,
    configure_governor,
    configure_telegram,
    has_analysis_model,
    offer_analysis_model,
    recommended_plan,
    telegram_diagnostic,
    print_preflight,
    run_preflight,
)

REPO = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable or "python"
# Rodada 11: os hooks chamam o lancador, que importa `gatekeeper` como modulo (usa o .pyc).
# O nome contem "gatekeeper.py" de proposito: health, uninstall e a deteccao de hooks da suite
# procuram esse trecho no comando.
GATEKEEPER_LAUNCHER = "run_gatekeeper.py"
MANAGED_SCRIPTS = (
    "gatekeeper.py",
    GATEKEEPER_LAUNCHER,
    "governor_barrier.py",
    "governor_monitor_start.py",
    "governor_inflight_end.py",
    "stop_verifier.py",
    "manifest_bootstrap.py",
    "plan_gate.py",
    "plan_mutation_gate.py",
)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# As duas grafias da mesma chave. O hook foi renomeado de `qwen_guardian` para `gatekeeper`, e
# `gatekeeper._mirror_env_prefixes` espelha os dois prefixos no import para nao quebrar instalacoes
# anteriores ao rename. Todo filtro que trate `GATEKEEPER_*` tem de tratar o gemeo tambem.
_PREFIXOS_DO_GATEKEEPER = ("GATEKEEPER_", "QWEN_GUARDIAN_")
_CHAVES_DE_BACKEND = ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY")


def _sem_chaves_do_gatekeeper(env: dict) -> dict:
    """Marca para REMOÇÃO (valor vazio) tudo que pertence ao Gatekeeper, nas DUAS grafias.

    Desmarcar o componente tem de levar a configuracao dele junto — inclusive o token do Telegram.
    A versao anterior filtrava so `GATEKEEPER_*`, e numa instalacao anterior ao rename o
    `settings.json` guarda `QWEN_GUARDIAN_REMOTE_TOKEN`: o token sobrevivia a desmarcacao e era
    regravado no arquivo. Quem desmarca o componente esta pedindo para tirar o segredo dali.

    Valor VAZIO em vez de omitir (2026-08-18): "ausente do plano" deixou de remover — os fluxos
    parciais do instalador não mencionam o que não perguntaram, e a remoção implícita apagou a
    cadeia de backends e as keys do dono em 2026-08-04. O vazio é o pedido explícito de remoção
    que `merge_settings` e `SecretStore.merge` honram.
    """
    return {
        chave: ("" if (chave.startswith(_PREFIXOS_DO_GATEKEEPER)
                       or chave in _CHAVES_DE_BACKEND) else valor)
        for chave, valor in env.items()
    }


def config_dir() -> str:
    override = os.getenv("CLAUDE_CONFIG_DIR")
    base = os.path.expanduser(override) if override else os.path.expanduser(os.path.join("~", ".claude"))
    return os.path.abspath(base)


def _copy_file(src: str, dst: str, prompt: Optional[Prompt] = None) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    (prompt or Prompt()).write(f"  copied: {os.path.relpath(dst, config_dir())}")


def validate_source_layout(components: Iterable[str] = VALID_COMPONENTS) -> None:
    selected = set(components)
    required = [
        os.path.join(REPO, "suite_core", "__init__.py"),
        os.path.join(REPO, "suite_cli.py"),
    ]
    if COMPONENT_GATEKEEPER in selected:
        required.append(os.path.join(REPO, "gatekeeper", "gatekeeper.py"))
        required.append(os.path.join(REPO, "plan_gate.py"))
        required.append(os.path.join(REPO, "plan_mutation_gate.py"))
        required.append(os.path.join(REPO, "plan_review", "__init__.py"))
    if COMPONENT_GOVERNOR in selected:
        required.extend([
            os.path.join(REPO, "governor", "__init__.py"),
            os.path.join(REPO, "governor_barrier.py"),
            os.path.join(REPO, "governor_monitor_start.py"),
            os.path.join(REPO, "governor_inflight_end.py"),
            os.path.join(REPO, "stop_verifier.py"),
            os.path.join(REPO, "manifest_bootstrap.py"),
        ])
    missing = [path for path in required if not os.path.isfile(path)]
    if missing:
        rel = ", ".join(os.path.relpath(path, REPO) for path in missing)
        raise FileNotFoundError(f"incomplete repository checkout; missing: {rel}")


def _copy_with_transaction(src: str, dst: str, ui: Prompt, transaction: Optional[InstallationTransaction]) -> None:
    if transaction is None:
        _copy_file(src, dst, ui)
    else:
        transaction.copy_file(src, dst)
        ui.write(f"  copied: {os.path.relpath(dst, config_dir())}")


def _copy_package_transactional(src_dir: str, dst_dir: str, ui: Prompt, transaction: Optional[InstallationTransaction]) -> List[str]:
    copied: List[str] = []
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [name for name in dirs if name != "__pycache__" and name != "tests"]
        for name in files:
            if name.endswith((".pyc", ".pyo")):
                continue
            src = os.path.join(root, name)
            rel = os.path.relpath(src, src_dir)
            dst = os.path.join(dst_dir, rel)
            _copy_with_transaction(src, dst, ui, transaction)
            copied.append(dst)
    return copied


def copy_code(
    hooks_dir: str,
    components: Iterable[str] = VALID_COMPONENTS,
    prompt: Optional[Prompt] = None,
    transaction: Optional[InstallationTransaction] = None,
) -> List[str]:
    selected = set(components)
    validate_source_layout(selected)
    ui = prompt or Prompt()
    ui.section("Install runtime")
    ui.info(f"Copying runtime code to {hooks_dir}")
    copied: List[str] = []
    # Shared core is needed by Governor and the administrative CLI.
    copied.extend(_copy_package_transactional(os.path.join(REPO, "suite_core"), os.path.join(hooks_dir, "suite_core"), ui, transaction))
    if COMPONENT_GATEKEEPER in selected:
        dst = os.path.join(hooks_dir, "gatekeeper.py")
        _copy_with_transaction(os.path.join(REPO, "gatekeeper", "gatekeeper.py"), dst, ui, transaction)
        # Refuses to install a guard that lost one of its guarantees; the transaction rolls back.
        harden_gatekeeper_file(__import__("pathlib").Path(dst))
        copied.append(dst)
        lancador = os.path.join(hooks_dir, GATEKEEPER_LAUNCHER)
        _copy_with_transaction(os.path.join(REPO, "gatekeeper", GATEKEEPER_LAUNCHER), lancador, ui, transaction)
        copied.append(lancador)
        _precompile(dst)
        for nome in ("plan_gate.py", "plan_mutation_gate.py"):
            gate = os.path.join(hooks_dir, nome)
            _copy_with_transaction(os.path.join(REPO, nome), gate, ui, transaction)
            copied.append(gate)
        copied.extend(_copy_package_transactional(
            os.path.join(REPO, "plan_review"), os.path.join(hooks_dir, "plan_review"), ui,
            transaction))
    if COMPONENT_GOVERNOR in selected:
        copied.extend(_copy_package_transactional(os.path.join(REPO, "governor"), os.path.join(hooks_dir, "governor"), ui, transaction))
        for name in ("governor_barrier.py", "governor_monitor_start.py",
                     "governor_inflight_end.py", "stop_verifier.py",
                     "manifest_bootstrap.py"):
            dst = os.path.join(hooks_dir, name)
            _copy_with_transaction(os.path.join(REPO, name), dst, ui, transaction)
            copied.append(dst)
    # A stable installed copy supports `doctor` even if the original checkout is removed.
    admin_dir = str(shared_suite_dir())
    for name in ("suite_cli.py", "install.py", "installer_wizard.py", "uninstall.py", "requirements-ui.txt"):
        source = os.path.join(REPO, name)
        if os.path.isfile(source):
            destination = os.path.join(admin_dir, name)
            _copy_with_transaction(source, destination, ui, transaction)
            copied.append(destination)
    requirements = os.path.join(REPO, "requirements.txt")
    if os.path.isfile(requirements):
        destination = os.path.join(admin_dir, "requirements.txt")
        _copy_with_transaction(requirements, destination, ui, transaction)
        copied.append(destination)
    copied.extend(_copy_package_transactional(os.path.join(REPO, "suite_core"), os.path.join(admin_dir, "suite_core"), ui, transaction))
    copied.extend(_copy_package_transactional(os.path.join(REPO, "scripts"), os.path.join(admin_dir, "scripts"), ui, transaction))
    # Keep a self-contained repair source beside the administrative CLI. This is
    # intentionally a source copy, not the active hook runtime.
    if COMPONENT_GATEKEEPER in selected:
        copied.extend(_copy_package_transactional(os.path.join(REPO, "gatekeeper"), os.path.join(admin_dir, "gatekeeper"), ui, transaction))
        copied.extend(_copy_package_transactional(os.path.join(REPO, "plan_review"), os.path.join(admin_dir, "plan_review"), ui, transaction))
        for nome in ("plan_gate.py", "plan_mutation_gate.py"):
            _copy_with_transaction(os.path.join(REPO, nome), os.path.join(admin_dir, nome), ui, transaction)
            copied.append(os.path.join(admin_dir, nome))
    if COMPONENT_GOVERNOR in selected:
        copied.extend(_copy_package_transactional(os.path.join(REPO, "governor"), os.path.join(admin_dir, "governor"), ui, transaction))
        for name in ("governor_barrier.py", "governor_monitor_start.py",
                     "governor_inflight_end.py", "stop_verifier.py",
                     "manifest_bootstrap.py"):
            destination = os.path.join(admin_dir, name)
            _copy_with_transaction(os.path.join(REPO, name), destination, ui, transaction)
            copied.append(destination)
    return copied


def _system_managed() -> bool:
    return sys.prefix == sys.base_prefix and os.path.isfile(
        os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED"))


def _private_python() -> str:
    return os.path.join(str(shared_suite_dir()), "venv", "bin", "python")


def _keep_private_environment() -> None:
    """Runs that skip the dependencies (`configure`, `--skip-deps`) must keep the hooks on the same
    interpreter, or they would lose the packages."""
    global PY
    if _system_managed() and os.path.isfile(_private_python()):
        PY = _private_python()


def _private_environment(ui: Prompt) -> bool:
    """Debian, Fedora and Homebrew refuse `pip install` in the system Python (PEP 668). The suite then
    gets its own environment, and the hooks run with that interpreter. Returns False if it failed."""
    global PY
    if not _system_managed():
        return True
    python = _private_python()
    target = os.path.dirname(os.path.dirname(python))
    if not os.path.isfile(python):
        ui.info(f"This Python is managed by the system; using a private environment in {target}")
        created = subprocess.run([PY, "-m", "venv", target], check=False, capture_output=True, text=True)
        if created.returncode != 0:
            shutil.rmtree(target, ignore_errors=True)
            ui.warning("Could not create it. On Debian/Ubuntu run `sudo apt install python3-venv` and "
                       "try again, or install the packages yourself and use --skip-deps.")
            return False
    PY = python
    return True


def install_deps(prompt: Optional[Prompt] = None) -> bool:
    req = os.path.join(REPO, "requirements.txt")
    if not os.path.exists(req):
        return True
    ui = prompt or Prompt()
    ui.section("Dependencies")
    if not _private_environment(ui):
        return False
    try:
        with ui.status("Installing Gatekeeper dependencies..."):
            kwargs = {"check": False}
            if ui.visual:
                kwargs.update({"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "text": True})
            result = subprocess.run([PY, "-m", "pip", "install", "-r", req], **kwargs)
    except Exception as exc:  # installer must provide remediation instead of crashing
        ui.warning(f"pip failed ({exc})")
        ui.write(f'Run manually: "{PY}" -m pip install -r "{req}"')
        return False
    if result.returncode != 0:
        ui.warning(f"pip exited with code {result.returncode}.")
        output = getattr(result, "stdout", "") or ""
        if output:
            ui.write(output.strip())
        ui.write(f'Run manually: "{PY}" -m pip install -r "{req}"')
        return False
    ui.success("Gatekeeper dependencies installed.")
    return True


def _parse_review_backends(raw: Optional[str],
                           current: Optional[Tuple[str, ...]]) -> Optional[Tuple[str, ...]]:
    """CSV da linha de comando para a selecao de backends da revisao.

    Tres estados, e os tres significam coisas diferentes:

        flag ausente  -> mantem o que ja estava (`current`)
        --plan-review-backends ""        -> escolha explicita de NENHUM: so headless
        --plan-review-backends "a,b"     -> exatamente esses, se estiverem saudaveis

    Nao valido nome de backend aqui: a cadeia muda com credencial e circuito, e recusar na
    instalacao um backend que estara disponivel depois seria negar por um estado passageiro.
    Selecionado que nao existe simplesmente nao entra na cascata.
    """
    if raw is None:
        return current
    nomes = tuple(x.strip().lower() for x in str(raw).split(",") if x.strip())
    return nomes


def apply_plan_review(components, *, enabled: Optional[bool], security_mode: str,
                      backends: Optional[str] = None,
                      prompt: Optional[Prompt] = None,
                      policy_override: Optional[str] = None) -> dict:
    """Grava a configuracao da revisao de planos e, no modo hardened, a politica.

    `enabled` explicitamente `False` e gravado como `false`, nunca removendo a chave: §18 separa
    "desligado" de "nunca instalado", e os dois produzem comportamentos diferentes no gate.
    """
    ui = prompt or Prompt()
    from plan_review.config import PlanReviewConfig, load_config, write_config
    from suite_core import managed_settings

    try:
        atual = load_config()
    except Exception:
        atual = PlanReviewConfig()
    alvo = PlanReviewConfig(
        present=True,
        enabled=atual.enabled if enabled is None else bool(enabled),
        on_undecided=atual.on_undecided, decision_timeout_s=atual.decision_timeout_s,
        panel_enabled=atual.panel_enabled, max_cost_usd=atual.max_cost_usd,
        mutable_mcp_tools=atual.mutable_mcp_tools,
        backends=_parse_review_backends(backends, atual.backends),
        remote_buttons=atual.remote_buttons, model=atual.model)
    caminho = write_config(alvo)
    escolha = ("todos os saudaveis" if alvo.backends is None
               else (", ".join(alvo.backends) if alvo.backends else "nenhum (so headless)"))
    ui.write(f"  plan review: enabled={str(alvo.enabled).lower()} | backends: {escolha} "
             f"({caminho})")
    if not alvo.enabled:
        # Rodada 11: a reinstalacao preservava `enabled: false` sem dizer nada, e o dono so via
        # o aviso de plano pronto, sem botoes. Agora os botoes saem mesmo assim; o aviso explica.
        ui.write("  plan review desligada: o plano pronto vai ao Telegram com botoes "
                 f"({'ligados' if alvo.remote_buttons else 'desligados'}); "
                 "para revisao completa use --plan-review")

    resultado = {"enabled": alvo.enabled, "securityMode": security_mode, "policy": None}
    if security_mode != "hardened":
        return resultado
    try:
        fragmento = managed_settings.install_fragment(
            _hook_specs(hooks_dir_for_policy(), components), override=policy_override,
            plan_review_enabled=bool(alvo.enabled))
        resultado["policy"] = str(fragmento)
        ui.success(f"managed settings installed: {fragmento}")
        # MOVER, nao copiar. A coleta de hooks do Claude Code concatena as duas fontes
        # (`policySettings` + `settings.json`), entao deixar as duas povoadas faria cada hook da
        # suite rodar DUAS vezes: dois processos do guardiao por Bash, duas barreiras, duas
        # inferencias onde deveria haver uma. Isto e a migracao da Fase 8, e sem ela o modo
        # hardened seria um defeito em vez de um endurecimento.
        movidos = strip_suite_hooks(prompt=ui, transaction=None)
        resultado["migrated"] = movidos
        ui.write(f"  migrated {movidos} suite hook(s) out of settings.json (no double execution)")
    except managed_settings.ManagedSettingsError as erro:
        # Nao aborta a instalacao: o modo standard continua valido, e prometer hardened sem ter
        # escrito a politica seria pior que instalar em escopo de usuario.
        resultado["policy"] = None
        resultado["error"] = str(erro)
        ui.warning(f"hardened mode unavailable: {erro}")
        ui.write("  the suite stays installed in the user scope; enforcement level is ADVISORY")
    estado = managed_settings.inspect(override=policy_override)
    resultado["enforcement"] = estado.enforcement(feature_enabled=alvo.enabled)
    ui.write(f"  enforcement level: {resultado['enforcement']}")
    return resultado


def strip_suite_hooks(prompt: Optional[Prompt] = None,
                      transaction: Optional[InstallationTransaction] = None,
                      covered: Optional[set] = None) -> int:
    """Remove os hooks da suite do `settings.json`. Devolve quantos saíram.

    Usado só no modo hardened, e **depois** de a política estar gravada — se o fragmento não foi
    escrito, tirar os hooks daqui deixaria a suite sem hook nenhum. Hooks de terceiros nunca são
    tocados: `_is_managed_block` reconhece apenas os scripts da suite.

    `covered`: pares (evento, matcher) que a política gerenciada JÁ declara. Quando informado, só
    esses saem do escopo do usuário. Um hook novo da suite que a política (gravada numa versão
    anterior) ainda não tem fica aqui — senão ele não ficaria registrado em lugar nenhum.
    """
    ui = prompt or Prompt()
    settings_path = os.path.join(config_dir(), "settings.json")
    data = _load_settings(settings_path)
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return 0
    removidos = 0
    for event, blocks in list(hooks.items()):
        if not isinstance(blocks, list):
            continue
        mantidos = []
        for block in blocks:
            coberto = covered is None or (
                (event, str(block.get("matcher", "")) if isinstance(block, dict) else "") in covered)
            if _is_managed_block(block) and coberto:
                removidos += 1
                block = _without_managed(block)
            if block is not None:
                mantidos.append(block)
        hooks[event] = mantidos
    if not removidos:
        return 0
    if os.path.exists(settings_path):
        _secure_backup(settings_path, transaction=transaction)
    if transaction is not None:
        transaction.write_bytes(settings_path,
                                (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    else:
        shared_atomic_write_json(settings_path, data)
    return removidos


def hooks_dir_for_policy() -> str:
    return os.path.join(config_dir(), "hooks")


def _precompile(path: str) -> None:
    """Deixa o .pyc pronto: o primeiro hook depois da instalacao ja nao paga a compilacao."""
    try:
        import py_compile
        py_compile.compile(path, doraise=False, quiet=1)
    except Exception:
        pass


def _cmd(hooks_dir: str, script: str) -> str:
    return f'"{PY}" "{os.path.join(hooks_dir, script)}"'


def _gatekeeper_hook_timeout() -> int:
    """Timeout externo dos hooks gatekeeper: dinamico, funcao dos backends.

    Cadeia maior => timeout maior; backends removidos => menor. Sempre com
    margem de seguranca sobre o orcamento interno (suite_core.hook_budget).
    420 e o fallback historico se o calculo falhar.
    """
    try:
        from suite_core.hook_budget import compute_hook_timeout, settings_env
        return compute_hook_timeout(settings_env())
    except Exception:
        return 420


def _permission_timeouts(default: int) -> tuple:
    """(general PermissionRequest limit, plan limit): long only for waiting next to an open dialog."""
    try:
        from suite_core.dual_surface import HOOK_TIMEOUT_S
        from suite_core.hook_budget import permission_timeout, settings_env
        return permission_timeout(settings_env(), default), HOOK_TIMEOUT_S
    except Exception:
        return default, default


def _hook_specs(hooks_dir: str, components: Iterable[str] = VALID_COMPONENTS,
                gatekeeper_timeout: Optional[int] = None):
    gk_timeout = gatekeeper_timeout if gatekeeper_timeout is not None else _gatekeeper_hook_timeout()
    permission_timeout, beside_dialog_timeout = _permission_timeouts(gk_timeout)
    selected = set(components)
    specs = []
    if COMPONENT_GOVERNOR in selected:
        specs.extend([
            (
                "PreToolUse",
                "governor_barrier.py",
                {
                    "matcher": "*",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "governor_barrier.py"),
                        "timeout": 21600,
                        "statusMessage": "Governor paused this tool until usage capacity is available...",
                    }],
                },
                True,
            ),
            (
                "SessionStart",
                "governor_monitor_start.py",
                {
                    "matcher": ".*",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "governor_monitor_start.py"),
                        "timeout": 10,
                        "statusMessage": "Starting governor monitor...",
                    }],
                },
                False,
            ),
            (
                "Stop",
                "stop_verifier.py",
                {
                    "matcher": "*",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "stop_verifier.py"),
                        "timeout": 30,
                        "statusMessage": "Verifying whether the work is actually finished...",
                    }],
                },
                False,
            ),
            (
                # Abre o manifesto da execucao no instante da aprovacao do plano. Medido: o evento
                # dispara tanto na aprovacao pelo prompt nativo quanto na programatica, e o
                # `tool_response` traz o plano APROVADO mais `isAgent`. Sem isto o manifesto
                # dependia de o agente lembrar de abri-lo, e o verificador de encerramento
                # encontrava sessao sem manifesto justamente quando havia trabalho pela metade.
                "PostToolUse",
                "manifest_bootstrap.py",
                {
                    "matcher": "ExitPlanMode",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "manifest_bootstrap.py"),
                        "timeout": 20,
                    }],
                },
                False,
            ),
            (
                # Pedido em lista sem plano: abre o controle dos itens e invalida o veredito do
                # turno anterior (GATE-20261223-14).
                "UserPromptSubmit",
                "manifest_bootstrap.py::Request",
                {
                    "matcher": ".*",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "manifest_bootstrap.py"),
                        "timeout": 10,
                    }],
                },
                False,
            ),
            (
                "PostToolUse",
                "governor_inflight_end.py",
                {
                    "matcher": "*",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "governor_inflight_end.py"),
                        "timeout": 10,
                        # Rodada 11: so registra o fim da chamada; em segundo plano ele deixa de
                        # segurar ~0,8s cada ferramenta (sondagem 0.5: `async` em hook command).
                        "async": True,
                    }],
                },
                False,
            ),
            (
                # PostToolUse nao dispara quando a ferramenta falha: sem este par o marcador
                # ficava contado ate o TTL (5 min) e inflava o uso efetivo (GATE-20261222-01).
                "PostToolUseFailure",
                "governor_inflight_end.py",
                {
                    "matcher": "*",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "governor_inflight_end.py"),
                        "timeout": 10,
                        "async": True,
                    }],
                },
                False,
            ),
        ])
    if COMPONENT_GATEKEEPER in selected:
        specs.extend([
            (
                "PreToolUse",
                "gatekeeper.py::Bash",
                {
                    "matcher": "Bash",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": gk_timeout}],
                },
                False,
            ),
            (
                "PreToolUse",
                "gatekeeper.py::Edit",
                {
                    "matcher": "Write|Edit|MultiEdit|NotebookEdit",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": gk_timeout}],
                },
                False,
            ),
            (
                # Production actions asked by a linked session. Leaves at once for anything else.
                "PreToolUse",
                "gatekeeper.py::Production",
                {
                    "matcher": "PowerShell|RemoteTrigger|Agent|Task|CronCreate|ScheduleWakeup|mcp__.*",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": gk_timeout}],
                },
                False,
            ),
            (
                # Interactive decisions Claude raises for the user, relayed to Telegram so
                # they can be answered without returning to the terminal.
                "PreToolUse",
                "gatekeeper.py::Question",
                {
                    "matcher": "AskUserQuestion",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": gk_timeout}],
                },
                False,
            ),
            (
                # MCP servers asking the user to confirm mid-call.
                "Elicitation",
                "gatekeeper.py::Elicitation",
                {
                    "matcher": ".*",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": gk_timeout}],
                },
                False,
            ),
            (
                # A prompt left waiting in the terminal (sandbox network request, native plan
                # approval, an expired remote request): a text notice on Telegram, no decision.
                "Notification",
                "gatekeeper.py::TerminalWaiting",
                {
                    "matcher": "permission_prompt|elicitation_dialog|elicitation_url_dialog",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": 15}],
                },
                False,
            ),
            (
                # Records the approval you gave in the native prompt. Measured: PostToolUse fires
                # for ExitPlanMode and its tool_response carries the approved plan, so the hash can
                # be bound to the text you actually approved — including the edited-by-user path.
                "PostToolUse",
                "plan_gate.py::PlanApproval",
                {
                    "matcher": "ExitPlanMode",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "plan_gate.py"),
                        "timeout": 30,
                    }],
                },
                False,
            ),
            (
                # State-only gate: blocks mutation while a plan review is pending. Prepended so
                # the cheap state check runs before the classifier spends an inference on a call
                # that is going to be refused anyway. Inert unless plan review runs in strict
                # mode — see plan_review/mutation.py for why.
                "PreToolUse",
                "plan_mutation_gate.py::PlanMutation",
                {
                    "matcher": "Write|Edit|MultiEdit|NotebookEdit|Bash|Agent",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "plan_mutation_gate.py"),
                        "timeout": 30,
                    }],
                },
                True,
            ),
            (
                # Plan review owns ExitPlanMode through its own hook, not through the general
                # tool classifier. The gate is inert until plan_review.json exists, so
                # registering it changes nothing until the feature is switched on. Prepended so
                # it keeps precedence if a future matcher widens and starts to overlap.
                "PreToolUse",
                "plan_gate.py::PlanReview",
                {
                    "matcher": "ExitPlanMode",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "plan_gate.py"),
                        "timeout": 420,
                        "statusMessage": "Reviewing the plan before execution...",
                    }],
                },
                True,
            ),
            (
                # The plan dialog is open: wait for the remote answer next to it. Leaves at once
                # unless GATEKEEPER_DUAL_SURFACE is on.
                "PermissionRequest",
                "plan_gate.py::PlanBesideDialog",
                {
                    "matcher": "ExitPlanMode",
                    "hooks": [{
                        "type": "command",
                        "command": _cmd(hooks_dir, "plan_gate.py"),
                        "timeout": beside_dialog_timeout,
                    }],
                },
                False,
            ),
            (
                "PermissionRequest",
                "gatekeeper.py",
                {
                    "matcher": ".*",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": permission_timeout}],
                },
                False,
            ),
            (
                # ETAPA-B Fase 5: the tool RAN, so the decision came from the terminal — close
                # the pending remote message for this same tool call instead of letting it sit
                # until expiry. Best-effort and gated by closes_remote_message_on_local()
                # (hybrid by default; legacy opt-in via GATEKEEPER_CLOSE_ON_LOCAL), so with the
                # capability off this hook is a no-op read.
                "PostToolUse",
                "gatekeeper.py::CloseOnLocal",
                {
                    "matcher": "Bash|Write|Edit|MultiEdit|NotebookEdit",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": 30}],
                },
                False,
            ),
            (
                "UserPromptSubmit",
                "gatekeeper.py",
                {
                    "matcher": ".*",
                    "hooks": [{"type": "command", "command": _cmd(hooks_dir, GATEKEEPER_LAUNCHER), "timeout": 10}],
                },
                False,
            ),
        ])
    return specs


def _is_managed_block(block: object) -> bool:
    if not isinstance(block, dict):
        return False
    hook_items = block.get("hooks", [])
    if not isinstance(hook_items, list):
        return False
    commands = " ".join(
        str(item.get("command", "")) for item in hook_items if isinstance(item, dict)
    )
    return any(script in commands for script in MANAGED_SCRIPTS)


def _without_managed(block: dict) -> Optional[dict]:
    """O bloco so com os ganchos do usuario, ou None quando todos eram da suite."""
    others = [
        item for item in block["hooks"]
        if not (isinstance(item, dict)
                and any(script in str(item.get("command", "")) for script in MANAGED_SCRIPTS))
    ]
    return {**block, "hooks": others} if others else None


def _secure_backup(path: str, transaction: Optional[InstallationTransaction] = None) -> None:
    backup = path + ".bak"
    if transaction is not None:
        transaction.copy_file(path, backup)
    else:
        shutil.copy2(path, backup)
    try:
        os.chmod(backup, 0o600)
    except OSError:
        pass


def _load_settings(settings_path: str) -> dict:
    """Conteudo do settings.json. Ilegivel levanta: regravar por cima apagaria a config do usuario."""
    if not os.path.exists(settings_path):
        return {}
    try:
        with open(settings_path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"settings.json is unreadable ({exc}). Nothing was changed; fix it and try again.") from exc
    if not isinstance(data, dict):
        raise RuntimeError("settings.json is not a JSON object. Nothing was changed; fix it and try again.")
    return data


def merge_settings(
    hooks_dir: str,
    components: Iterable[str] = VALID_COMPONENTS,
    env_updates: Optional[Dict[str, str]] = None,
    replace_managed_env: bool = False,
    prompt: Optional[Prompt] = None,
    transaction: Optional[InstallationTransaction] = None,
) -> Tuple[int, int, int]:
    """Reconcile suite hooks and configuration while preserving all user-owned data.

    Returns ``(hooks_added, hooks_removed, env_changed)``.
    """
    ui = prompt or Prompt()
    settings_path = os.path.join(config_dir(), "settings.json")
    data = _load_settings(settings_path)
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        hooks = {}
        data["hooks"] = hooks

    removed = 0
    for event, blocks in list(hooks.items()):
        if not isinstance(blocks, list):
            continue
        kept = []
        for block in blocks:
            if _is_managed_block(block):
                removed += 1
                block = _without_managed(block)
            if block is not None:
                kept.append(block)
        hooks[event] = kept

    added = 0
    for event, script, block, prepend in _hook_specs(hooks_dir, components):
        blocks = hooks.setdefault(event, [])
        if not isinstance(blocks, list):
            blocks = []
            hooks[event] = blocks
        if prepend:
            blocks.insert(0, block)
        else:
            blocks.append(block)
        added += 1
        ui.write(f"  + hook {event} [{block['matcher']}] ({script})")

    env_changed = 0
    if env_updates is not None or replace_managed_env:
        settings_env = data.setdefault("env", {})
        if not isinstance(settings_env, dict):
            settings_env = {}
            data["env"] = settings_env
        if replace_managed_env:
            # So SEGREDOS saem incondicionalmente do settings (hardening: segredo mora no
            # cofre). Config nao-secreta ausente do plano FICA (2026-08-18): "o plano nao
            # mencionou" nao e "remover" — fluxos parciais (preset, draft, profile, secao nao
            # revisitada) nao mencionam o que nao perguntaram, e a versao anterior apagou
            # GATEKEEPER_BACKEND/BACKEND_CHAIN do dono em 2026-08-04 (transacao 3bf13ea0).
            # Remocao intencional tem canal proprio: valor vazio no plano (loop abaixo), que e
            # o que a desmarcacao de componente passa a usar.
            for key in list(settings_env):
                if key in MANAGED_ENV_KEYS and is_secret_name(key):
                    del settings_env[key]
                    env_changed += 1
        for key, value in (env_updates or {}).items():
            if key not in MANAGED_ENV_KEYS or is_secret_name(key):
                continue
            normalized = str(value).strip()
            if not normalized:
                if key in settings_env:
                    del settings_env[key]
                    env_changed += 1
            elif settings_env.get(key) != normalized:
                settings_env[key] = normalized
                env_changed += 1

    # Migracao aprovada (plano 2026-08-20, fase 3): CHAIN canonica. Instalacao antiga
    # com BACKEND/FALLBACK_* e CHAIN vazia ganha a CHAIN equivalente — MESMA derivacao
    # do gatekeeper (_build_backend_chain_verbose) — no ponto natural de upgrade. As
    # chaves antigas FICAM (2 versoes de aviso no doctor); nada e removido.
    # Ressalva do painel (2026-08-20): se ESTA passada tocou a CHAIN via env_updates —
    # inclusive o "vazio remove" do contrato de 2026-08-18 — a migração não pode
    # recriá-la por cima da intenção explícita do chamador.
    chain_tocada_agora = bool(env_updates) and "GATEKEEPER_BACKEND_CHAIN" in env_updates
    bloco_env = data.get("env")
    if not chain_tocada_agora and isinstance(bloco_env, dict) and not str(
            bloco_env.get("GATEKEEPER_BACKEND_CHAIN") or "").strip():
        legado = str(bloco_env.get("GATEKEEPER_BACKEND") or "").strip().lower()
        if legado:
            cadeia = [legado]
            fb_on = str(bloco_env.get("GATEKEEPER_FALLBACK_ENABLED")
                        or "").strip().lower() == "true"
            fb = str(bloco_env.get("GATEKEEPER_FALLBACK_BACKEND") or "").strip().lower()
            if fb_on and fb and fb not in cadeia:
                cadeia.append(fb)
            bloco_env["GATEKEEPER_BACKEND_CHAIN"] = ",".join(cadeia)
            env_changed += 1
            ui.write("  ~ migrated deprecated GATEKEEPER_BACKEND"
                     + ("/FALLBACK_*" if fb_on and fb else "")
                     + f" -> GATEKEEPER_BACKEND_CHAIN={','.join(cadeia)}")

    if os.path.exists(settings_path):
        _secure_backup(settings_path, transaction=transaction)
    if transaction is not None:
        transaction.write_bytes(settings_path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    else:
        shared_atomic_write_json(settings_path, data)
    ui.success(
        f"settings.json updated: {added} hook(s) enabled, {removed} old suite hook(s) replaced, "
        f"{env_changed} configuration value(s) changed."
    )
    return added, removed, env_changed


def parse_components(value: str) -> Tuple[str, ...]:
    if value == "both":
        return VALID_COMPONENTS
    if value == COMPONENT_GATEKEEPER:
        return (COMPONENT_GATEKEEPER,)
    if value == COMPONENT_GOVERNOR:
        return (COMPONENT_GOVERNOR,)
    raise ValueError(f"unsupported components value: {value}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Install and configure gatekeeper-suite.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--interactive", action="store_true", help="force the guided setup wizard")
    mode.add_argument("--non-interactive", action="store_true", help="install without prompts and preserve current config")
    parser.add_argument(
        "--components",
        choices=("both", COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR),
        default=None,
        help="components to enable; the wizard asks when omitted",
    )
    parser.add_argument("--check", action="store_true", help="run prerequisite checks and exit")
    parser.add_argument("--configure-only", action="store_true", help="update hooks/config without copying code or installing deps")
    parser.add_argument("--skip-session-mod", action="store_true",
                        help="do not install the Claude Code session mod (Mini App play and session links)")
    parser.add_argument("--skip-deps", action="store_true", help="do not run pip install")
    parser.add_argument("--no-config", action="store_true", help="skip the configuration wizard and preserve environment settings")
    parser.add_argument("--force", action="store_true", help="continue even when a required preflight check fails")
    parser.add_argument(
        "--ui",
        choices=("auto", "visual", "plain"),
        default="auto",
        help="terminal interface: auto bootstraps the visual UI and falls back to plain text",
    )
    parser.add_argument(
        "--skip-ui-bootstrap",
        action="store_true",
        help="do not install optional InquirerPy/Rich dependencies automatically",
    )
    parser.add_argument("-y", "--yes", action="store_true", help="apply the reviewed interactive plan without final confirmation")
    parser.add_argument("--preset", choices=("recommended", "private", "custom"), default=None, help="use a simplified setup preset")
    parser.add_argument("--profile", help="apply a saved non-secret profile")
    parser.add_argument("--dry-run", action="store_true", help="show the complete installation diff without writing")
    parser.add_argument("--resume-draft", action="store_true", help="resume a saved non-secret setup draft")
    parser.add_argument("--discard-draft", action="store_true", help="discard any saved setup draft before starting")
    parser.add_argument("--ascii", action="store_true", help="use ASCII-only terminal symbols")
    parser.add_argument("--accessibility", action="store_true", help="force plain, ASCII, no-color, no-spinner output suitable for assistive terminals")
    plan_review_flag = parser.add_mutually_exclusive_group()
    plan_review_flag.add_argument(
        "--plan-review", dest="plan_review", action="store_true", default=None,
        help="enable mandatory plan review (writes planReview.enabled = true)")
    plan_review_flag.add_argument(
        "--no-plan-review", dest="plan_review", action="store_false",
        help="disable plan review explicitly (writes planReview.enabled = false)")
    parser.add_argument(
        "--plan-review-backends", dest="plan_review_backends", default=None,
        metavar="CSV",
        help="which backends the review panel may use, e.g. 'ollama,gemini'. Pass an empty "
             "string to select none, which makes the review use only the Claude Code headless "
             "path. Omit to keep the current setting.")
    parser.add_argument(
        "--security-mode", choices=("standard", "hardened"), default="standard",
        help="standard keeps hooks in the user scope (advisory); hardened also installs managed "
             "settings, which needs administrator or root")
    parser.add_argument("--no-color", action="store_true", help="disable terminal colors")
    parser.add_argument("--no-spinner", action="store_true", help="disable animated progress indicators")
    provider_validation = parser.add_mutually_exclusive_group()
    provider_validation.add_argument(
        "--validate-providers",
        action="store_true",
        help="query provider model-list endpoints before applying configuration",
    )
    provider_validation.add_argument(
        "--skip-provider-validation",
        action="store_true",
        help="skip the optional interactive provider reachability/model validation",
    )
    parser.add_argument("--origin", choices=("python", "npm", "git"), default=os.getenv("GATEKEEPER_SUITE_LAUNCHED_BY", "python"), help=argparse.SUPPRESS)
    return parser


def _is_interactive(args: argparse.Namespace) -> bool:
    if args.interactive:
        return True
    if args.non_interactive:
        return False
    return bool(sys.stdin.isatty() and sys.stdout.isatty())


def _validate_installed_gatekeeper(hooks_dir: str, prompt: Optional[Prompt] = None) -> bool:
    ui = prompt or Prompt()
    command = [PY, os.path.join(hooks_dir, "gatekeeper.py"), "validate"]
    try:
        with ui.status("Validating Gatekeeper configuration..."):
            kwargs = {"check": False}
            if ui.visual:
                kwargs.update({"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "text": True})
            result = subprocess.run(command, **kwargs)
    except Exception as exc:
        ui.warning(f"validation could not run: {exc}")
        return False
    if result.returncode != 0:
        ui.warning(f"validation exited with code {result.returncode}.")
        output = getattr(result, "stdout", "") or ""
        if output:
            ui.write(output.strip())
        return False
    ui.success("Gatekeeper configuration validated.")
    return True


def build_installation_diff(hooks_dir: str, plan: InstallPlan, existing_env: Dict[str, str], configure_only: bool = False) -> InstallationDiff:
    added, changed, removed = compute_env_diff(existing_env, plan.env, MANAGED_ENV_KEYS, plan.replace_managed_env)
    diff = InstallationDiff(env_added=added, env_changed=changed, env_removed=removed)
    diff.hooks_added = [f"{event}:{block['matcher']}:{script}" for event, script, block, _prepend in _hook_specs(hooks_dir, plan.components)]
    settings = _load_settings(os.path.join(config_dir(), "settings.json"))
    hooks = settings.get("hooks", {}) if isinstance(settings, dict) else {}
    if isinstance(hooks, dict):
        for event, blocks in hooks.items():
            for block in blocks if isinstance(blocks, list) else []:
                if _is_managed_block(block):
                    diff.hooks_removed.append(f"{event}:{block.get('matcher', '*')}")
    if not configure_only:
        diff.files_written.append("hooks/suite_core/**")
        diff.files_written.append("gatekeeper-suite/{suite_cli,install,installer_wizard,uninstall,suite_core,scripts}")
        if plan.gatekeeper_enabled:
            diff.files_written.append("hooks/gatekeeper.py")
            if plan.install_dependencies:
                diff.dependencies.append("requirements.txt")
        if plan.governor_enabled:
            diff.files_written.extend(["hooks/plan_gate.py", "hooks/plan_mutation_gate.py"])
            diff.files_written.extend(["hooks/governor/**", "hooks/governor_barrier.py", "hooks/governor_monitor_start.py", "hooks/governor_inflight_end.py", "hooks/stop_verifier.py"])
    return diff


def render_installation_diff(prompt: Prompt, diff: InstallationDiff) -> None:
    prompt.section("Complete change review")
    for title, values in (
        ("Hooks added", diff.hooks_added), ("Hooks removed/replaced", diff.hooks_removed),
        ("Configuration added", diff.env_added), ("Configuration changed", diff.env_changed),
        ("Configuration removed", diff.env_removed), ("Files written", diff.files_written),
        ("Dependencies", diff.dependencies),
    ):
        prompt.write(f"  {title}: {', '.join(values) if values else '(none)'}")
    if diff.env_added or diff.env_changed:
        prompt.write("  Secret values are intentionally hidden from this review.")


def _plan_from_draft(draft: SetupDraft) -> InstallPlan:
    return InstallPlan(
        components=tuple(draft.components) or VALID_COMPONENTS,
        env=dict(draft.env),
        install_dependencies=COMPONENT_GATEKEEPER in draft.components,
        replace_managed_env=True,
    )


def _plan_from_profile(name: str) -> InstallPlan:
    profile = ProfileStore().load(name)
    if not profile:
        raise FileNotFoundError(f"profile {name!r} was not found")
    return InstallPlan(
        components=tuple(profile.components) or VALID_COMPONENTS,
        env=dict(profile.env),
        install_dependencies=COMPONENT_GATEKEEPER in profile.components,
        replace_managed_env=True,
    )


def review_and_edit_plan(prompt: Prompt, plan: InstallPlan, existing_env: Dict[str, str], progress=None) -> InstallPlan:
    """Allow revisiting sections without discarding the entire wizard."""
    if not getattr(prompt, "visual", False):
        return plan
    while True:
        action = prompt.choose(
            "Review or edit a configuration section",
            (
                "Continue to final change review",
                "Edit components",
                "Edit Gatekeeper and backends",
                "Edit Governor limits",
                "Edit Telegram and notifications",
            ),
            default=1,
        )
        if action == 1:
            return plan
        components = tuple(plan.components)
        env = dict(plan.env)
        if action == 2:
            components = component_selection(prompt)
            if COMPONENT_GATEKEEPER not in components:
                env = _sem_chaves_do_gatekeeper(env)
            if COMPONENT_GOVERNOR not in components:
                # Vazio = remoção explícita (mesmo contrato de `_sem_chaves_do_gatekeeper`).
                env = {k: ("" if k.startswith("GOVERNOR_") else v) for k, v in env.items()}
        elif action == 3:
            if COMPONENT_GATEKEEPER not in components:
                prompt.warning("Enable Gatekeeper before configuring its providers.")
                continue
            env.update(configure_gatekeeper(prompt, {**existing_env, **env}))
        elif action == 4:
            if COMPONENT_GOVERNOR not in components:
                prompt.warning("Enable Governor before configuring its limits.")
                continue
            env.update(configure_governor(prompt, {**existing_env, **env}))
        elif action == 5:
            env.update(configure_telegram(prompt, {**existing_env, **env}))
        plan = InstallPlan(
            components=components, env=env,
            install_dependencies=COMPONENT_GATEKEEPER in components,
            replace_managed_env=True,
        )
        if progress is not None:
            progress("review", tuple(plan.components), dict(plan.env))
        prompt.render_plan(plan)


def main(argv: Optional[Sequence[str]] = None) -> int:
    started_at = time.monotonic()
    args = build_parser().parse_args(argv)
    cfg = config_dir()
    hooks_dir = os.path.join(cfg, "hooks")
    interactive = _is_interactive(args)
    _keep_private_environment()
    if args.accessibility:
        args.ascii = True
        args.no_color = True
        args.no_spinner = True
        if args.ui == "auto":
            args.ui = "plain"
    draft_store = DraftStore()
    if args.ascii:
        os.environ["GATEKEEPER_SUITE_ASCII"] = "1"
    if args.no_color:
        os.environ["GATEKEEPER_SUITE_NO_COLOR"] = "1"
    if args.no_spinner:
        os.environ["GATEKEEPER_SUITE_NO_SPINNER"] = "1"
    if args.discard_draft:
        draft_store.clear()

    try:
        prompt = create_prompt(
            mode=args.ui if interactive else "plain",
            repo_dir=REPO,
            bootstrap=interactive and not args.skip_ui_bootstrap,
        )
    except VisualUIUnavailable as exc:
        print(f"[ERROR] {exc}")
        return 2

    try:
        prompt.banner(
            "gatekeeper-suite setup",
            "Configure permission guardrails and Claude usage-limit protection.",
        )
        prompt.info(f"Claude config directory: {cfg}")
        settings_file = os.path.join(cfg, "settings.json")
        try:
            _load_settings(settings_file)
        except RuntimeError as exc:
            prompt.error(str(exc))
            return 1
        existing_env = existing_settings_env(settings_file)
        def save_progress(step, components, env):
            draft_store.save(SetupDraft(
                step=step,
                mode=setup_mode or args.preset or "custom",
                components=components,
                env=env,
            ))

        if args.check:
            selected = parse_components(args.components) if args.components else VALID_COMPONENTS
            required_ok = print_preflight(run_preflight(cfg, selected), prompt)
            return 0 if required_ok else 2

        plan: InstallPlan
        setup_mode = args.preset
        if args.profile:
            plan = _plan_from_profile(args.profile)
            setup_mode = "profile"
        elif args.resume_draft:
            draft = draft_store.load()
            if not draft:
                prompt.error("No saved setup draft exists.")
                return 1
            plan = _plan_from_draft(draft)
            setup_mode = draft.mode
            prompt.info(f"Resumed setup draft saved at {draft.updated_at or 'unknown time'}.")
            if interactive and draft.step != "review":
                plan = build_interactive_plan(
                    prompt,
                    existing_env=existing_env,
                    components=tuple(plan.components),
                    initial_env=dict(plan.env),
                    start_step=draft.step,
                    progress=save_progress,
                )
                prompt.render_plan(plan)
                plan = review_and_edit_plan(prompt, plan, existing_env, progress=save_progress)
        elif args.preset in {"recommended", "private"}:
            selected = parse_components(args.components) if args.components else VALID_COMPONENTS
            plan = recommended_plan(args.preset, existing_env=existing_env, components=selected)
        elif interactive and not args.no_config:
            if setup_mode is None:
                mode_choice = prompt.choose(
                    "Choose the setup experience",
                    (
                        "Recommended: detect available services and apply safe defaults",
                        "Private/local: prefer Ollama and minimize third-party data sharing",
                        "Custom: configure every component and provider",
                    ),
                    default=1,
                )
                setup_mode = ("recommended", "private", "custom")[mode_choice - 1]
            if setup_mode in {"recommended", "private"}:
                selected = parse_components(args.components) if args.components else VALID_COMPONENTS
                plan = recommended_plan(setup_mode, existing_env=existing_env, components=selected)
                prompt.info("A complete review is shown before any persistent change.")
                if existing_env.get("GATEKEEPER_REMOTE") != "telegram" and prompt.confirm(
                    "Connect Telegram now, to answer permissions, questions and plans from your phone? "
                    "(takes a minute; `gatekeeper-suite telegram setup` does it later)", default=False,
                ):
                    plan = replace(plan, env={**plan.env, **configure_telegram(prompt, existing_env, ask=False)})
            else:
                components = parse_components(args.components) if args.components else component_selection(prompt)
                plan = build_interactive_plan(prompt, existing_env=existing_env, components=components, progress=save_progress)
                prompt.render_plan(plan)
                plan = review_and_edit_plan(prompt, plan, existing_env, progress=save_progress)
            draft_store.save(SetupDraft(
                step="review", mode=setup_mode or "custom", components=plan.components, env=plan.env,
            ))
        else:
            components = parse_components(args.components) if args.components else VALID_COMPONENTS
            plan = InstallPlan(
                components=components,
                env={},
                install_dependencies=COMPONENT_GATEKEEPER in components,
                replace_managed_env=False,
            )
            prompt.info("Non-interactive mode: preserving existing environment configuration.")

        checks = run_preflight(cfg, plan.components)
        required_ok = print_preflight(checks, prompt)
        if not required_ok and not args.force:
            if not interactive or not prompt.confirm("Required checks failed. Continue anyway?", default=False):
                prompt.warning("Installation cancelled. Fix the errors above or rerun with --force.")
                return 2

        provider_checks = backend_diagnostics(plan.env)
        if provider_checks:
            print_preflight(provider_checks, prompt)
            if not has_analysis_model(plan.env, provider_checks):
                if interactive and not args.yes:
                    choice = offer_analysis_model(prompt, existing_env)
                else:
                    choice = NO_MODEL_ENV
                    prompt.warning("No analysis model is available: anything above low risk will ask you. "
                                   "Run `configure` to add one.")
                plan = replace(plan, env={**plan.env, **choice})
        live_provider_checks = args.validate_providers
        if (
            interactive
            and plan.gatekeeper_enabled
            and not args.validate_providers
            and not args.skip_provider_validation
        ):
            live_provider_checks = prompt.confirm(
                "Validate provider credentials and discover available models now?", default=True
            )
        if live_provider_checks and plan.gatekeeper_enabled:
            with prompt.status("Validating provider connectivity and models..."):
                probes = probe_chain({**existing_env, **plan.env})
            live_checks = []
            from installer_wizard import CheckResult
            for probe in probes:
                ok = probe.reachable and probe.selected_available is not False
                detail = probe.detail
                if probe.latency_ms is not None:
                    detail += f" ({probe.latency_ms:.0f} ms)"
                live_checks.append(CheckResult(
                    f"{probe.backend} live check", False, ok, detail, probe.remediation or ""
                ))
            if live_checks:
                print_preflight(live_checks, prompt)
        if plan.env.get("GATEKEEPER_REMOTE") == "telegram":
            send_test = interactive and prompt.confirm("Send a Telegram test message now?", default=True)
            print_preflight([telegram_diagnostic(plan.env, send_test=send_test)], prompt)

        prompt.render_plan(plan)
        diff = build_installation_diff(hooks_dir, plan, existing_env, args.configure_only)
        render_installation_diff(prompt, diff)
        if args.dry_run:
            prompt.success("Dry run completed; no files or settings were changed.")
            record_event("setup_dry_run", {
                "durationMs": (time.monotonic() - started_at) * 1000.0,
                "components": list(plan.components),
                "mode": setup_mode or args.preset or "non-interactive",
                "ui": args.ui,
            })
            return 0
        if interactive and not args.yes and not prompt.confirm("Apply this installation plan?", default=True):
            prompt.warning("Setup cancelled before making persistent changes. The non-secret draft was preserved.")
            return 0

        if args.configure_only:
            expected = []
            if plan.gatekeeper_enabled:
                expected.append(os.path.join(hooks_dir, "gatekeeper.py"))
            if plan.governor_enabled:
                expected.extend(os.path.join(hooks_dir, name) for name in (
                    "governor_barrier.py", "governor_monitor_start.py", "governor_inflight_end.py",
                    "stop_verifier.py", "manifest_bootstrap.py",
                ))
                expected.append(os.path.join(hooks_dir, "governor", "__init__.py"))
            missing = [path for path in expected if not os.path.isfile(path)]
            if missing:
                prompt.error("--configure-only requires an existing installation.")
                prompt.write("Missing: " + ", ".join(os.path.relpath(path, cfg) for path in missing))
                return 1

        deps_ok = True
        if plan.gatekeeper_enabled and plan.install_dependencies and not args.skip_deps and not args.configure_only:
            # Dependencies are resolved before the filesystem transaction, so a failed pip
            # operation cannot leave partially registered hooks.
            deps_ok = install_deps(prompt)
            if not deps_ok:
                prompt.error("Dependency installation failed before activation; no hooks were changed.")
                return 1

        installed_files: List[str] = []
        prune_transactions()
        prompt.section("Apply atomically")
        try:
            with InstallationTransaction() as transaction:
                if not args.configure_only:
                    installed_files = copy_code(hooks_dir, plan.components, prompt, transaction)
                _public_env, _secret_env = split_secret_env(plan.env)
                # `merge_settings` tira do settings.json todo segredo gerenciado: o que o plano nao
                # mencionou (ex.: --profile) vai para o cofre antes, senao se perderia.
                _secret_env = {**{k: v for k, v in split_secret_env(existing_env)[1].items()
                                  if k in MANAGED_ENV_KEYS and k not in plan.env}, **_secret_env}
                SecretStore().merge(_secret_env, replace_managed=plan.replace_managed_env, transaction=transaction)
                merge_settings(
                    hooks_dir,
                    components=plan.components,
                    env_updates=_public_env if plan.replace_managed_env else None,
                    replace_managed_env=plan.replace_managed_env,
                    prompt=prompt,
                    transaction=transaction,
                )
                validation_ok = True
                if plan.gatekeeper_enabled and not args.configure_only:
                    validation_ok = _validate_installed_gatekeeper(hooks_dir, prompt)
                if not validation_ok:
                    raise RuntimeError("Gatekeeper validation failed; rolling back installation files and settings")
                if not installed_files and not ManifestStore().read():
                    for path in (
                        os.path.join(hooks_dir, "gatekeeper.py"),
                        os.path.join(hooks_dir, "governor_barrier.py"),
                        os.path.join(hooks_dir, "governor_monitor_start.py"),
                        os.path.join(hooks_dir, "governor_inflight_end.py"),
                        os.path.join(hooks_dir, "stop_verifier.py"),
                        os.path.join(hooks_dir, "manifest_bootstrap.py"),
                        os.path.join(hooks_dir, "plan_gate.py"),
                        os.path.join(hooks_dir, "plan_mutation_gate.py"),
                        os.path.join(hooks_dir, "suite_core", "__init__.py"),
                    ):
                        if os.path.isfile(path):
                            installed_files.append(path)
                manifest = ManifestStore().create(
                    plan.components,
                    installed_files,
                    origin=args.origin,
                    settings_backup=settings_file + ".bak" if os.path.isfile(settings_file + ".bak") else None,
                    active_profile=args.profile,
                    transaction=transaction,
                )
        except (OSError, FileNotFoundError, RuntimeError) as exc:
            prompt.error(str(exc))
            prompt.warning("The installation transaction was rolled back.")
            return 1

        draft_store.clear()

        # Modo hardened e PRESERVADO numa reinstalacao comum. Sem isto, `merge_settings` reintroduz
        # os hooks no escopo de usuario enquanto a politica ja os declara, e cada chamada de
        # ferramenta passa a executar a suite DUAS vezes — custo dobrado de inferencia e pedido
        # duplicado no Telegram. Quem instalou hardened nao precisa repetir a flag toda vez, e
        # descobrir a duplicacao pela conta de tokens seria caro.
        try:
            from suite_core.observability import policy_hooks
            da_politica = policy_hooks()
            tem_suite = any(
                any(s in str(gancho.get("command", ""))
                    for s in ("gatekeeper.py", "governor_", "stop_verifier", "plan_gate",
                              "manifest_bootstrap"))
                for blocos in da_politica.values() for bloco in blocos
                if isinstance(bloco, dict)
                for gancho in (bloco.get("hooks") or []) if isinstance(gancho, dict))
            if tem_suite:
                cobertos = {(evento, str(bloco.get("matcher", "")))
                            for evento, blocos in da_politica.items() for bloco in blocos
                            if isinstance(bloco, dict)}
                movidos = strip_suite_hooks(prompt=prompt, transaction=None, covered=cobertos)
                if movidos:
                    prompt.info(f"hardened mode preserved: {movidos} hook(s) removed from the user "
                                "scope; the managed policy keeps them registered.")
                # Hook que esta versao registra e a politica (gravada antes) nao tem: fica no escopo
                # do usuario ate o fragmento ser regravado com privilegio de administrador.
                faltando = sorted({f"{evento}:{bloco.get('matcher', '')}"
                                   for evento, _ident, bloco, _pre in _hook_specs(hooks_dir_for_policy(), plan.components)
                                   if (evento, str(bloco.get("matcher", ""))) not in cobertos})
                if faltando:
                    prompt.warning("the managed policy is older than this version and lacks "
                                   f"{len(faltando)} hook(s): {', '.join(faltando)}. They stay in the "
                                   "user scope for now; rerun the hardened install as administrator "
                                   "to move them into the policy.")
        except Exception as exc:
            prompt.warning(f"could not check the managed policy: {exc}")

        # `--plan-review`, `--no-plan-review`, `--plan-review-backends` e `--security-mode` eram
        # aceitos pelo parser e **nunca lidos**: `apply_plan_review` nao tinha chamador nenhum.
        # Flag aceita que nao faz nada e pior que flag ausente — quem passou `--plan-review`
        # acreditou ter ligado a revisao. Roda depois da transacao, e uma falha aqui NAO desfaz a
        # instalacao: a suite instalada e valida, o que falta e a configuracao da revisao.
        if getattr(args, "plan_review", None) is not None \
                or getattr(args, "plan_review_backends", None) is not None \
                or getattr(args, "security_mode", "standard") != "standard":
            try:
                apply_plan_review(
                    plan.components, enabled=getattr(args, "plan_review", None),
                    security_mode=getattr(args, "security_mode", "standard"),
                    backends=getattr(args, "plan_review_backends", None), prompt=prompt)
            except Exception as exc:
                prompt.warning(f"plan review configuration failed: {exc}")

        # Rodada 10: mod `gatekeeper-session` (play e link da Mini App). Fora da transacao e sem
        # desfazer nada se falhar: sem ele so o play e o link ficam indisponiveis.
        if plan.gatekeeper_enabled and not args.configure_only \
                and not getattr(args, "skip_session_mod", False):
            try:
                from pathlib import Path as _Path
                from suite_core.session_mod import install as _install_mod
                ok_mod, detalhe_mod = _install_mod(_Path(os.path.dirname(os.path.abspath(__file__))))
                if ok_mod:
                    prompt.info("session mod installed (Mini App play and session links); "
                                "open sessions load it after /reload-plugins or a restart.")
                else:
                    prompt.warning(f"session mod not installed: {detalhe_mod}. Play and session "
                                   "links stay unavailable; the rest of the suite works.")
            except Exception as exc:
                prompt.warning(f"session mod not installed: {exc}")

        prompt.section("Completed")
        prompt.success(f"gatekeeper-suite {manifest.version} setup completed.")
        prompt.info("Enabled components: " + " + ".join(name.capitalize() for name in plan.components))
        if plan.governor_enabled:
            prompt.info("Governor starts on the next Claude Code session; the barrier is registered now.")
        if plan.gatekeeper_enabled:
            prompt.info("In Claude Code, run: gk status")
        admin_cli = os.path.join(str(shared_suite_dir()), "suite_cli.py")
        prompt.info(f'Diagnose: "{PY}" "{admin_cli}" doctor')
        launcher = "gatekeeper-suite" if shutil.which("gatekeeper-suite") else "npx @gvom/gatekeeper-suite"
        prompt.info(f"Reconfigure: {launcher} configure")
        prompt.info(f"Rollback: {launcher} rollback")
        remote_on = {**existing_env, **plan.env}.get("GATEKEEPER_REMOTE") == "telegram"
        prompt.info(f"Phone: {launcher} " + ("miniapp setup" if remote_on else "telegram setup"))
        record_event("setup_completed", {
            "durationMs": (time.monotonic() - started_at) * 1000.0,
            "components": list(plan.components),
            "mode": setup_mode or args.preset or "non-interactive",
            "ui": args.ui,
            "origin": args.origin,
        })
        return 0
    except UserCancelled:
        prompt.warning("Setup cancelled. A non-secret draft is preserved when configuration had started.")
        record_event("setup_cancelled", {
            "durationMs": (time.monotonic() - started_at) * 1000.0,
            "ui": args.ui,
            "origin": args.origin,
        })
        return 130


if __name__ == "__main__":
    sys.exit(main())
