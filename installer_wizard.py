#!/usr/bin/env python
"""Interactive configuration and preflight helpers for gatekeeper-suite.

The module intentionally uses only the Python standard library so the installer can
run before the Gatekeeper dependencies are available.
"""
from __future__ import annotations

import getpass
import importlib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import sys
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from suite_core.constants import TELEGRAM_CHAT_ID_REGEX
from suite_core.secrets import SecretStore

CHAT_ID_PATTERN = re.compile(TELEGRAM_CHAT_ID_REGEX)


COMPONENT_GATEKEEPER = "gatekeeper"
COMPONENT_GOVERNOR = "governor"
VALID_COMPONENTS = (COMPONENT_GATEKEEPER, COMPONENT_GOVERNOR)

BACKENDS = (
    ("ollama", "Ollama (local, no API key)"),
    ("gemini", "Google Gemini"),
    ("cerebras", "Cerebras"),
    ("openrouter", "OpenRouter"),
    ("openai", "OpenAI-compatible OpenAI API"),
    ("claude", "Anthropic Claude API"),
    ("custom", "Custom OpenAI-compatible endpoint"),
    ("omniroute", "OmniRoute (local router, port 20128)"),
)

MANAGED_ENV_KEYS = frozenset({
    "GATEKEEPER_BACKEND",
    "GATEKEEPER_BACKEND_CHAIN",
    "GATEKEEPER_FALLBACK_BACKEND",
    "GATEKEEPER_FALLBACK_ENABLED",
    "GATEKEEPER_OLLAMA_URL",
    "GATEKEEPER_MODEL",
    "GATEKEEPER_GEMINI_API_KEY",
    "GATEKEEPER_GEMINI_MODEL",
    "GATEKEEPER_CEREBRAS_API_KEY",
    "GATEKEEPER_CEREBRAS_MODEL",
    "GATEKEEPER_OMNIROUTE_URL",
    "GATEKEEPER_OMNIROUTE_API_KEY",
    "GATEKEEPER_OMNIROUTE_MODEL",
    "OPENROUTER_API_KEY",
    "GATEKEEPER_OPENROUTER_MODEL",
    "OPENAI_API_KEY",
    "GATEKEEPER_OPENAI_MODEL",
    "GATEKEEPER_OPENAI_BASE_URL",
    "ANTHROPIC_API_KEY",
    "GATEKEEPER_CLAUDE_MODEL",
    "GATEKEEPER_CUSTOM_URL",
    "GATEKEEPER_CUSTOM_API_KEY",
    "GATEKEEPER_CUSTOM_MODEL",
    "GATEKEEPER_CLAUDE_HEADLESS",
    "GATEKEEPER_SMART_REVIEW",
    "GATEKEEPER_FAILOPEN_MAX_RISK",
    "GATEKEEPER_AUTO_FLOOR",
    "GATEKEEPER_THIRD_PARTY_MINIMAL",
    "GATEKEEPER_REMOTE",
    "GATEKEEPER_REMOTE_TOKEN",
    "GATEKEEPER_REMOTE_CHAT_ID",
    "GATEKEEPER_REMOTE_TIMEOUT",
    "GOVERNOR_MONITORING_INTERVAL_MS",
    "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE",
    "GOVERNOR_MAX_USAGE_FIVE_HOUR",
    "GOVERNOR_MAX_USAGE_SEVEN_DAY",
    "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME",
    "GOVERNOR_SAFETY_MARGIN_MS",
    "GOVERNOR_BURN_RATE_WINDOW_MS",
    "GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION",
    "GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST",
    "GOVERNOR_RESET_MIN_UTILIZATION_DROP",
    "GOVERNOR_HEARTBEAT_INTERVAL_MS",
    "GOVERNOR_INFLIGHT_TTL_MS",
    "GOVERNOR_HOOK_WAIT_TIMEOUT_MS",
    "GOVERNOR_RESET_CHECK_INTERVAL_MS",
    "GOVERNOR_METRICS_CACHE_TTL_MS",
    "GOVERNOR_METRICS_FAILOPEN_AFTER_MS",
    "GATEKEEPER_NOTIFY_PAUSE",
    "GATEKEEPER_NOTIFY_RESUME",
    "GATEKEEPER_NOTIFY_RECOVERY",
    "GATEKEEPER_NOTIFY_HEARTBEAT",
    "GATEKEEPER_NOTIFY_QUIET_START",
    "GATEKEEPER_NOTIFY_QUIET_END",
})


@dataclass(frozen=True)
class CheckResult:
    name: str
    required: bool
    ok: bool
    detail: str
    remediation: str = ""


@dataclass
class InstallPlan:
    components: Tuple[str, ...] = VALID_COMPONENTS
    env: Dict[str, str] = field(default_factory=dict)
    install_dependencies: bool = True
    replace_managed_env: bool = False

    @property
    def gatekeeper_enabled(self) -> bool:
        return COMPONENT_GATEKEEPER in self.components

    @property
    def governor_enabled(self) -> bool:
        return COMPONENT_GOVERNOR in self.components


class UserCancelled(Exception):
    """Raised when the user cancels the interactive setup."""


class VisualUIUnavailable(RuntimeError):
    """Raised when visual mode was explicitly requested but cannot be loaded."""


class Prompt:
    """Dependency-free terminal UI with injectable I/O for tests and fallback use."""

    visual = False

    def __init__(
        self,
        input_fn: Callable[[str], str] = input,
        secret_fn: Callable[[str], str] = getpass.getpass,
        output_fn: Callable[[str], None] = print,
    ) -> None:
        self._input = input_fn
        self._secret = secret_fn
        self._output = output_fn

    def write(self, text: str = "") -> None:
        self._output(text)

    def banner(self, title: str, subtitle: str = "") -> None:
        self.write(title)
        self.write("=" * len(title))
        if subtitle:
            self.write(subtitle)

    def section(self, title: str) -> None:
        self.write(f"\n{title}")
        self.write("-" * len(title))

    def info(self, text: str) -> None:
        self.write(text)

    def success(self, text: str) -> None:
        self.write(f"[OK] {text}")

    def warning(self, text: str) -> None:
        self.write(f"[WARN] {text}")

    def error(self, text: str) -> None:
        self.write(f"[ERROR] {text}")

    def status(self, message: str):
        self.write(message)
        return nullcontext()

    def choose(self, title: str, options: Sequence[str], default: int = 1) -> int:
        self.write(f"\n{title}")
        for index, option in enumerate(options, 1):
            marker = " (default)" if index == default else ""
            self.write(f"  {index}. {option}{marker}")
        while True:
            try:
                raw = self._input(f"Select [default {default}]: ").strip()
            except (EOFError, KeyboardInterrupt) as exc:
                raise UserCancelled() from exc
            if not raw:
                return default
            try:
                selected = int(raw)
            except ValueError:
                self.write("  Enter one option number.")
                continue
            if 1 <= selected <= len(options):
                return selected
            self.write(f"  Enter a number from 1 to {len(options)}.")

    def choose_many(
        self,
        title: str,
        options: Sequence[str],
        default: Sequence[int] = (1,),
    ) -> List[int]:
        self.write(f"\n{title}")
        for index, option in enumerate(options, 1):
            self.write(f"  {index}. {option}")
        default_text = ",".join(str(v) for v in default)
        while True:
            try:
                raw = self._input(
                    f"Select in priority order, comma-separated [default {default_text}]: "
                ).strip()
            except (EOFError, KeyboardInterrupt) as exc:
                raise UserCancelled() from exc
            if not raw:
                return list(default)
            try:
                values = [int(v.strip()) for v in raw.split(",") if v.strip()]
            except ValueError:
                self.write("  Use comma-separated option numbers, for example: 1,2.")
                continue
            if values and len(values) == len(set(values)) and all(1 <= v <= len(options) for v in values):
                return values
            self.write("  Selection must contain unique valid option numbers.")

    def confirm(self, question: str, default: bool = True) -> bool:
        suffix = "Y/n" if default else "y/N"
        while True:
            try:
                raw = self._input(f"{question} [{suffix}]: ").strip().lower()
            except (EOFError, KeyboardInterrupt) as exc:
                raise UserCancelled() from exc
            if not raw:
                return default
            if raw in {"y", "yes", "s", "sim"}:
                return True
            if raw in {"n", "no", "nao", "não"}:
                return False
            self.write("  Answer yes or no.")

    def text(self, label: str, default: str = "", required: bool = False) -> str:
        while True:
            suffix = f" [{default}]" if default else ""
            try:
                value = self._input(f"{label}{suffix}: ").strip()
            except (EOFError, KeyboardInterrupt) as exc:
                raise UserCancelled() from exc
            if value:
                return value
            if default:
                return default
            if not required:
                return ""
            self.write("  A value is required.")

    def secret(self, label: str, current_configured: bool = False, required: bool = False) -> str:
        suffix = " [press Enter to keep existing]" if current_configured else ""
        while True:
            try:
                value = self._secret(f"{label}{suffix}: ").strip()
            except (EOFError, KeyboardInterrupt) as exc:
                raise UserCancelled() from exc
            if value or current_configured or not required:
                return value
            self.write("  A value is required.")

    def number(
        self,
        label: str,
        default: float,
        minimum: float,
        maximum: float,
        integer: bool = False,
    ) -> float:
        while True:
            try:
                raw = self._input(f"{label} [{default:g}]: ").strip()
            except (EOFError, KeyboardInterrupt) as exc:
                raise UserCancelled() from exc
            if not raw:
                value = default
            else:
                try:
                    value = float(raw)
                except ValueError:
                    self.write("  Enter a numeric value.")
                    continue
            if minimum <= value <= maximum:
                return float(int(value)) if integer else value
            self.write(f"  Value must be between {minimum:g} and {maximum:g}.")

    def render_preflight(self, results: Sequence[CheckResult]) -> bool:
        self.section("Preflight checks")
        required_ok = True
        for result in results:
            icon = "OK" if result.ok else ("ERROR" if result.required else "WARN")
            self.write(f"[{icon:5}] {result.name}: {result.detail}")
            if not result.ok and result.remediation:
                self.write(f"        -> {result.remediation}")
            if result.required and not result.ok:
                required_ok = False
        return required_ok

    def render_plan(self, plan: InstallPlan) -> None:
        self.section("Installation plan")
        self.write("  Components: " + " + ".join(name.capitalize() for name in plan.components))
        if plan.gatekeeper_enabled:
            self.write("  Backend chain: " + plan.env.get("GATEKEEPER_BACKEND_CHAIN", "preserve existing"))
            self.write("  Execution floor: " + plan.env.get("GATEKEEPER_AUTO_FLOOR", "preserve existing"))
        if plan.governor_enabled:
            self.write("  Governor pause threshold: " + _governor_limits(plan.env))
        # Chave ausente do plano significa "este install nao mexe nisso", nao "desligado" — e todo
        # o resto deste painel ja diz "preserve existing" nesse caso. Dizer "disabled" fazia uma
        # reinstalacao com `--no-config` anunciar que o Telegram seria desligado quando a secao de
        # configuracao logo abaixo dizia, corretamente, que nada mudaria. Assustar quem revisa a
        # mudanca com uma informacao falsa e o oposto do que este painel existe para fazer.
        remote = plan.env.get("GATEKEEPER_REMOTE")
        self.write("  Telegram: " + ("enabled" if remote == "telegram"
                                     else "disabled" if remote is not None else "preserve existing"))
        secret_count = sum(1 for key, value in plan.env.items() if value and _is_secret_key(key))
        if secret_count:
            self.write(f"  Secrets: {secret_count} configured value(s), hidden")


class VisualPrompt(Prompt):
    """Modern terminal UI backed by InquirerPy and Rich."""

    visual = True

    def __init__(self, inquirer_api=None, console=None, style=None) -> None:
        if inquirer_api is None:
            from InquirerPy import get_style, inquirer as inquirer_api  # type: ignore
            if style is None:
                style = get_style({
                    "questionmark": "#00d7ff bold",
                    "answermark": "#00d787 bold",
                    "answer": "#00d7ff bold",
                    "input": "#ffffff",
                    "instruction": "#808080",
                    "pointer": "#00d7ff bold",
                    "checkbox": "#00d787",
                    "validator": "#ff5f5f",
                    "marker": "#00d7ff",
                }, style_override=False)
        if console is None:
            from rich.console import Console  # type: ignore
            console = Console(no_color=bool(os.getenv("NO_COLOR") or os.getenv("GATEKEEPER_SUITE_NO_COLOR")), force_terminal=None)
        self._inquirer = inquirer_api
        self._console = console
        self._style = style

    @staticmethod
    def _execute(prompt_obj):
        try:
            return prompt_obj.execute()
        except (EOFError, KeyboardInterrupt) as exc:
            raise UserCancelled() from exc

    def write(self, text: str = "") -> None:
        self._console.print(text, markup=False)

    def banner(self, title: str, subtitle: str = "") -> None:
        from rich.panel import Panel  # type: ignore
        from rich.text import Text  # type: ignore

        body = Text(subtitle or "Interactive installer", justify="center")
        self._console.print(Panel(body, title=f"[bold cyan]{title}[/bold cyan]", border_style="cyan"))

    def section(self, title: str) -> None:
        from rich.rule import Rule  # type: ignore

        self._console.print(Rule(f"[bold cyan]{title}[/bold cyan]", style="cyan"))

    def _symbol(self, unicode_value: str, ascii_value: str) -> str:
        return ascii_value if os.getenv("GATEKEEPER_SUITE_ASCII") else unicode_value

    def info(self, text: str) -> None:
        self._console.print(f"[cyan]{self._symbol('ℹ', '[i]')}[/cyan] {text}")

    def success(self, text: str) -> None:
        self._console.print(f"[bold green]{self._symbol('✓', '[OK]')}[/bold green] {text}")

    def warning(self, text: str) -> None:
        self._console.print(f"[bold yellow]{self._symbol('⚠', '[WARN]')}[/bold yellow] {text}")

    def error(self, text: str) -> None:
        self._console.print(f"[bold red]{self._symbol('✗', '[ERROR]')}[/bold red] {text}")

    def status(self, message: str):
        if os.getenv("GATEKEEPER_SUITE_NO_SPINNER"):
            self.info(message)
            return nullcontext()
        return self._console.status(f"[bold cyan]{message}[/bold cyan]", spinner="dots")

    def choose(self, title: str, options: Sequence[str], default: int = 1) -> int:
        choices = [{"name": option, "value": index} for index, option in enumerate(options, 1)]
        prompt_obj = self._inquirer.select(
            message=title,
            choices=choices,
            default=default,
            style=self._style,
            qmark="◆",
            amark="✓",
            pointer="❯",
            instruction="(↑/↓ move, Enter select)",
            border=True,
            cycle=True,
        )
        return int(self._execute(prompt_obj))

    def choose_many(
        self,
        title: str,
        options: Sequence[str],
        default: Sequence[int] = (1,),
    ) -> List[int]:
        defaults = set(default)
        choices = [
            {"name": option, "value": index, "enabled": index in defaults}
            for index, option in enumerate(options, 1)
        ]
        prompt_obj = self._inquirer.checkbox(
            message=title,
            choices=choices,
            style=self._style,
            qmark="◆",
            amark="✓",
            pointer="❯",
            enabled_symbol="◉",
            disabled_symbol="○",
            instruction="(↑/↓ move, Space toggle, Enter confirm)",
            mandatory=True,
            border=True,
            cycle=True,
        )
        # Keep the visible option order as fallback priority. This avoids one extra
        # prompt per backend and makes the complete chain predictable on one screen.
        return [int(value) for value in self._execute(prompt_obj)]

    def confirm(self, question: str, default: bool = True) -> bool:
        return bool(self._execute(self._inquirer.confirm(
            message=question,
            default=default,
            style=self._style,
            qmark="◆",
            amark="✓",
        )))

    def text(self, label: str, default: str = "", required: bool = False) -> str:
        prompt_obj = self._inquirer.text(
            message=label,
            default=default,
            mandatory=required,
            mandatory_message="A value is required.",
            style=self._style,
            qmark="◆",
            amark="✓",
        )
        return str(self._execute(prompt_obj)).strip()

    def secret(self, label: str, current_configured: bool = False, required: bool = False) -> str:
        instruction = "(Enter keeps existing value)" if current_configured else ""
        prompt_obj = self._inquirer.secret(
            message=label,
            instruction=instruction,
            mandatory=required and not current_configured,
            mandatory_message="A value is required.",
            style=self._style,
            qmark="◆",
            amark="✓",
        )
        return str(self._execute(prompt_obj)).strip()

    def number(
        self,
        label: str,
        default: float,
        minimum: float,
        maximum: float,
        integer: bool = False,
    ) -> float:
        def valid(raw: str) -> bool:
            try:
                value = float(raw)
            except (TypeError, ValueError):
                return False
            return minimum <= value <= maximum

        value = self._execute(self._inquirer.text(
            message=label,
            default=f"{default:g}",
            validate=valid,
            invalid_message=f"Enter a number from {minimum:g} to {maximum:g}.",
            style=self._style,
            qmark="◆",
            amark="✓",
        ))
        number = float(value)
        return float(int(number)) if integer else number

    def render_preflight(self, results: Sequence[CheckResult]) -> bool:
        from rich.table import Table  # type: ignore

        self.section("Preflight checks")
        table = Table(show_header=True, header_style="bold cyan", border_style="cyan")
        table.add_column("Status", justify="center", width=8)
        table.add_column("Check", style="bold")
        table.add_column("Details")
        required_ok = True
        for result in results:
            if result.ok:
                status = "[green]PASS[/green]"
            elif result.required:
                status = "[red]FAIL[/red]"
                required_ok = False
            else:
                status = "[yellow]WARN[/yellow]"
            detail = result.detail
            if not result.ok and result.remediation:
                detail += f"\n[dim]Fix: {result.remediation}[/dim]"
            table.add_row(status, result.name, detail)
        self._console.print(table)
        return required_ok

    def render_plan(self, plan: InstallPlan) -> None:
        from rich.table import Table  # type: ignore

        self.section("Review configuration")
        table = Table(show_header=False, border_style="cyan", pad_edge=True)
        table.add_column("Setting", style="bold cyan", no_wrap=True)
        table.add_column("Value")
        table.add_row("Components", " + ".join(name.capitalize() for name in plan.components))
        if plan.gatekeeper_enabled:
            table.add_row("Backend chain", plan.env.get("GATEKEEPER_BACKEND_CHAIN", "preserve existing"))
            table.add_row("Execution floor", plan.env.get("GATEKEEPER_AUTO_FLOOR", "preserve existing"))
            table.add_row("Third-party redaction", plan.env.get("GATEKEEPER_THIRD_PARTY_MINIMAL", "preserve existing"))
            table.add_row("claude -p fallback", plan.env.get("GATEKEEPER_CLAUDE_HEADLESS", "preserve existing"))
        if plan.governor_enabled:
            table.add_row("Governor threshold", _governor_limits(plan.env))
            margin = plan.env.get("GOVERNOR_SAFETY_MARGIN_MS")
            if margin:
                table.add_row("Predictive margin", f"{int(margin) // 1000} seconds")
        remote = plan.env.get("GATEKEEPER_REMOTE")
        table.add_row("Telegram", "enabled" if remote == "telegram" else "disabled" if remote is not None
                      else "preserve existing")
        secret_count = sum(1 for key, value in plan.env.items() if value and _is_secret_key(key))
        table.add_row("Secrets", f"{secret_count} configured (hidden)" if secret_count else "none")
        self._console.print(table)


def _governor_limits(env: Dict[str, str]) -> str:
    five_hour, weekly = env.get("GOVERNOR_MAX_USAGE_FIVE_HOUR"), env.get("GOVERNOR_MAX_USAGE_SEVEN_DAY")
    return f"{five_hour}% (5 h), {weekly}% (weekly)" if five_hour and weekly else "preserve existing"


def _is_secret_key(key: str) -> bool:
    upper = key.upper()
    return upper.endswith("_API_KEY") or upper.endswith("_TOKEN") or upper in {
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
        "ANTHROPIC_API_KEY",
    }


def visual_ui_available(import_module: Callable[[str], object] = importlib.import_module) -> bool:
    try:
        import_module("InquirerPy")
        import_module("rich")
        return True
    except ImportError:
        return False


def bootstrap_visual_ui(
    repo_dir: str,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    python_executable: str = sys.executable,
) -> Tuple[bool, str]:
    requirements = os.path.join(repo_dir, "requirements-ui.txt")
    if not os.path.isfile(requirements):
        return False, f"missing {requirements}"
    try:
        result = runner(
            [python_executable, "-m", "pip", "install", "-r", requirements],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=180,
            check=False,
        )
    except Exception as exc:
        return False, str(exc)
    output = (result.stdout or "").strip().splitlines()
    detail = output[-1] if output else f"pip exited with code {result.returncode}"
    return result.returncode == 0, detail


def create_prompt(
    mode: str = "auto",
    repo_dir: Optional[str] = None,
    bootstrap: bool = True,
    output_fn: Callable[[str], None] = print,
    availability_fn: Callable[[], bool] = visual_ui_available,
    bootstrap_fn: Optional[Callable[[str], Tuple[bool, str]]] = None,
    visual_factory: Callable[[], Prompt] = VisualPrompt,
    plain_factory: Callable[[], Prompt] = Prompt,
) -> Prompt:
    """Create the visual prompt when possible, with a dependency-free fallback."""
    if mode == "plain":
        return plain_factory()
    if availability_fn():
        return visual_factory()

    detail = "visual dependencies are not installed"
    if bootstrap and repo_dir:
        output_fn("Installing optional terminal UI dependencies (InquirerPy + Rich)...")
        install = bootstrap_fn or (lambda root: bootstrap_visual_ui(root))
        ok, detail = install(repo_dir)
        importlib.invalidate_caches()
        if ok and availability_fn():
            return visual_factory()

    if mode == "visual":
        raise VisualUIUnavailable(
            "Visual terminal UI is unavailable: %s. "
            "Install it with `python -m pip install -r requirements-ui.txt`." % detail
        )
    output_fn("[WARN] Visual UI unavailable; using the portable text wizard. Details: %s" % detail)
    return plain_factory()


def _run_version(command: Sequence[str], runner: Callable[..., subprocess.CompletedProcess]) -> Tuple[bool, str]:
    try:
        result = runner(
            list(command),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=8,
            check=False,
        )
        output = (result.stdout or "").strip().splitlines()
        detail = output[0] if output else f"exit code {result.returncode}"
        return result.returncode == 0, detail
    except Exception as exc:  # installer diagnostics must never crash
        return False, str(exc)


def run_preflight(
    config_dir: str,
    components: Iterable[str] = VALID_COMPONENTS,
    which: Callable[[str], Optional[str]] = shutil.which,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    version_info: Optional[Tuple[int, int, int]] = None,
) -> List[CheckResult]:
    selected = set(components)
    vi = version_info or (sys.version_info.major, sys.version_info.minor, sys.version_info.micro)
    py_ok = vi >= (3, 9, 0)
    results = [CheckResult(
        "Python 3.9+",
        True,
        py_ok,
        f"Python {vi[0]}.{vi[1]}.{vi[2]}",
        "Install Python 3.9 or newer and rerun this installer.",
    )]

    claude = which("claude")
    if claude:
        ok, detail = _run_version([claude, "--version"], runner)
        results.append(CheckResult(
            "Claude Code CLI",
            True,
            ok,
            detail or claude,
            "Reinstall or repair Claude Code so `claude --version` succeeds.",
        ))
    else:
        results.append(CheckResult(
            "Claude Code CLI",
            True,
            False,
            "`claude` was not found on PATH",
            "Install Claude Code and ensure the `claude` command is on PATH.",
        ))

    if COMPONENT_GATEKEEPER in selected:
        ok, detail = _run_version([sys.executable, "-m", "pip", "--version"], runner)
        results.append(CheckResult(
            "pip (Gatekeeper dependencies)",
            True,
            ok,
            detail,
            "Install pip or preinstall the packages listed in requirements.txt.",
        ))

    if COMPONENT_GOVERNOR in selected:
        credentials = os.path.join(config_dir, ".credentials.json")
        results.append(CheckResult(
            "Claude OAuth credentials (Governor)",
            False,
            os.path.isfile(credentials) or sys.platform == "darwin",
            credentials if os.path.isfile(credentials) else (
                "macOS Keychain (allow access when asked)" if sys.platform == "darwin" else "not found yet"),
            "Run `claude` once and sign in; the Governor will start working after credentials exist.",
        ))

    parent = config_dir if os.path.isdir(config_dir) else os.path.dirname(config_dir) or os.curdir
    writable = os.access(parent, os.W_OK)
    results.append(CheckResult(
        "Claude config directory writable",
        True,
        writable,
        config_dir,
        f"Grant write permission to {config_dir} or set CLAUDE_CONFIG_DIR.",
    ))
    return results


def print_preflight(results: Sequence[CheckResult], prompt: Prompt) -> bool:
    return prompt.render_preflight(results)


def component_selection(prompt: Prompt) -> Tuple[str, ...]:
    selected = prompt.choose(
        "Which components do you want to enable?",
        (
            "Gatekeeper + Governor (recommended)",
            "Gatekeeper only (permission guard)",
            "Governor only (usage-limit pause/resume)",
        ),
        default=1,
    )
    if selected == 2:
        return (COMPONENT_GATEKEEPER,)
    if selected == 3:
        return (COMPONENT_GOVERNOR,)
    return VALID_COMPONENTS


def _set_secret(
    env: Dict[str, str],
    key: str,
    prompt: Prompt,
    label: str,
    existing_env: Dict[str, str],
    required: bool = True,
) -> None:
    existing = bool(existing_env.get(key))
    value = prompt.secret(label, current_configured=existing, required=required)
    if value:
        env[key] = value
    elif existing:
        env[key] = existing_env[key]


# Without a model nothing looks at medium risk, so it cannot be released on its own.
NO_MODEL_ENV = {"GATEKEEPER_FAILOPEN_MAX_RISK": "low"}
GEMINI_KEY_PAGE = "https://aistudio.google.com/apikey"
OLLAMA_PAGE = "https://ollama.com"


def _in_priority_order(prompt: Prompt, names: List[str], current: List[str]) -> List[str]:
    """The checkbox returns the on-screen order; ask which model is tried first."""
    pending = sorted(names, key=lambda name: current.index(name) if name in current else len(current))
    if not getattr(prompt, "visual", False):
        return names  # the plain list is already typed in priority order
    ordered: List[str] = []
    while len(pending) > 1:
        title = "Which one is tried first?" if not ordered else "And if it fails, which one is next?"
        ordered.append(pending.pop(prompt.choose(title, pending, default=1) - 1))
    return ordered + pending


def configure_gatekeeper(prompt: Prompt, existing_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    existing = existing_env or {}
    labels = [label for _name, label in BACKENDS]
    names = [name for name, _label in BACKENDS]
    existing_chain = _existing_backend_chain(existing)
    current = tuple(names.index(name) + 1 for name in existing_chain if name in names)
    selected_indexes = prompt.choose_many(
        "Select Gatekeeper LLM backends. Their order is the fallback order.",
        labels,
        default=current or (1,),
    )
    selected = _in_priority_order(prompt, [BACKENDS[index - 1][0] for index in selected_indexes], existing_chain)
    env: Dict[str, str] = {
        # Fase 3 do plano 2026-08-20: só a CHAIN canonica; deprecadas nao nascem mais.
        "GATEKEEPER_BACKEND_CHAIN": ",".join(selected),
    }

    for backend in selected:
        if backend == "ollama":
            env["GATEKEEPER_OLLAMA_URL"] = prompt.text(
                "Ollama chat endpoint", existing.get("GATEKEEPER_OLLAMA_URL", "http://localhost:11434/api/chat")
            )
            env["GATEKEEPER_MODEL"] = prompt.text(
                "Ollama model", existing.get("GATEKEEPER_MODEL", "qwen2.5")
            )
        elif backend == "gemini":
            _set_secret(env, "GATEKEEPER_GEMINI_API_KEY", prompt, "Gemini API key", existing)
            env["GATEKEEPER_GEMINI_MODEL"] = prompt.text(
                "Gemini model", existing.get("GATEKEEPER_GEMINI_MODEL", "gemini-flash-latest")
            )
        elif backend == "cerebras":
            _set_secret(env, "GATEKEEPER_CEREBRAS_API_KEY", prompt, "Cerebras API key", existing)
            env["GATEKEEPER_CEREBRAS_MODEL"] = prompt.text(
                "Cerebras model", existing.get("GATEKEEPER_CEREBRAS_MODEL", "gpt-oss-120b")
            )
        elif backend == "omniroute":
            env["GATEKEEPER_OMNIROUTE_URL"] = prompt.text(
                "OmniRoute base URL", existing.get("GATEKEEPER_OMNIROUTE_URL", "http://localhost:20128/v1")
            )
            _set_secret(env, "GATEKEEPER_OMNIROUTE_API_KEY", prompt, "OmniRoute API key", existing)
            env["GATEKEEPER_OMNIROUTE_MODEL"] = prompt.text(
                "OmniRoute model", existing.get("GATEKEEPER_OMNIROUTE_MODEL", "auto")
            )
        elif backend == "openrouter":
            _set_secret(env, "OPENROUTER_API_KEY", prompt, "OpenRouter API key", existing)
            env["GATEKEEPER_OPENROUTER_MODEL"] = prompt.text(
                "OpenRouter model", existing.get("GATEKEEPER_OPENROUTER_MODEL", "openai/gpt-oss-120b:free")
            )
        elif backend == "openai":
            _set_secret(env, "OPENAI_API_KEY", prompt, "OpenAI API key", existing)
            env["GATEKEEPER_OPENAI_MODEL"] = prompt.text(
                "OpenAI model", existing.get("GATEKEEPER_OPENAI_MODEL", "gpt-4o-mini")
            )
            env["GATEKEEPER_OPENAI_BASE_URL"] = prompt.text(
                "OpenAI base URL", existing.get("GATEKEEPER_OPENAI_BASE_URL", "https://api.openai.com/v1")
            )
        elif backend == "claude":
            _set_secret(env, "ANTHROPIC_API_KEY", prompt, "Anthropic API key", existing)
            env["GATEKEEPER_CLAUDE_MODEL"] = prompt.text(
                "Anthropic model", existing.get("GATEKEEPER_CLAUDE_MODEL", "claude-haiku-4-5-20251001")
            )
        elif backend == "custom":
            env["GATEKEEPER_CUSTOM_URL"] = prompt.text(
                "Custom OpenAI-compatible URL", existing.get("GATEKEEPER_CUSTOM_URL", ""), required=True
            )
            _set_secret(
                env,
                "GATEKEEPER_CUSTOM_API_KEY",
                prompt,
                "Custom endpoint API key (optional)",
                existing,
                required=False,
            )
            env["GATEKEEPER_CUSTOM_MODEL"] = prompt.text(
                "Custom model", existing.get("GATEKEEPER_CUSTOM_MODEL", ""), required=True
            )

    preset = prompt.choose(
        "Choose the Gatekeeper policy preset",
        (
            "Balanced (recommended): Autonomous floor, smart review, fail-open through medium risk",
            "Conservative: Autonomous floor, smart review, fail-open through low risk",
            "Custom",
        ),
        default=_policy_preset(existing),
    )
    # The `strict` floor was removed on 2026-11-04 (GATE-20261104-03); the preset that only
    # differed from "Balanced" by using it went with it.
    if preset == 1:
        floor, failopen, smart = "balanced", "medium", True
    elif preset == 2:
        floor, failopen, smart = "balanced", "low", True
    else:
        floor = ("balanced", "open")[prompt.choose(
            "Autonomous execution floor",
            ("Autonomous (balanced)", "Full autonomous (open)"),
            default=2 if existing.get("GATEKEEPER_AUTO_FLOOR") == "open" else 1,
        ) - 1]
        risks = ("off", "zero", "low", "medium")
        saved_risk = existing.get("GATEKEEPER_FAILOPEN_MAX_RISK", "medium")
        failopen = risks[prompt.choose(
            "Maximum risk allowed when every LLM backend fails",
            ("off (always ask)", "zero", "low", "medium"),
            default=risks.index(saved_risk) + 1 if saved_risk in risks else 4,
        ) - 1]
        smart = prompt.confirm("Enable smart review?", default=_saved_flag(existing, "GATEKEEPER_SMART_REVIEW"))

    env["GATEKEEPER_AUTO_FLOOR"] = floor
    env["GATEKEEPER_FAILOPEN_MAX_RISK"] = failopen
    env["GATEKEEPER_SMART_REVIEW"] = str(smart).lower()
    env["GATEKEEPER_THIRD_PARTY_MINIMAL"] = str(
        prompt.confirm("Redact source-code bodies sent to third-party backends?",
                       default=_saved_flag(existing, "GATEKEEPER_THIRD_PARTY_MINIMAL"))
    ).lower()
    env["GATEKEEPER_CLAUDE_HEADLESS"] = str(
        prompt.confirm("Enable `claude -p` as a final fallback? It consumes your Claude account limit.",
                       default=_saved_flag(existing, "GATEKEEPER_CLAUDE_HEADLESS"))
    ).lower()
    return env


def _saved_flag(existing: Dict[str, str], key: str) -> bool:
    """Current value of an on/off setting; on when it was never saved."""
    return existing.get(key, "true").strip().lower() in {"", "1", "true", "yes", "on"}


def _policy_preset(existing: Dict[str, str]) -> int:
    """Option that matches what is saved, so that Enter keeps it: balanced, conservative or custom."""
    saved = (existing.get("GATEKEEPER_AUTO_FLOOR", "balanced"),
             existing.get("GATEKEEPER_FAILOPEN_MAX_RISK", "medium"), _saved_flag(existing, "GATEKEEPER_SMART_REVIEW"))
    return {("balanced", "medium", True): 1, ("balanced", "low", True): 2}.get(saved, 3)


def governor_preset(name: str) -> Dict[str, str]:
    presets = {
        "recommended": {
            "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "95",
            "GOVERNOR_MAX_USAGE_FIVE_HOUR": "92",
            "GOVERNOR_MAX_USAGE_SEVEN_DAY": "97",
            "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME": "50",
            "GOVERNOR_SAFETY_MARGIN_MS": "120000",
            "GOVERNOR_MONITORING_INTERVAL_MS": "30000",
            "GOVERNOR_METRICS_FAILOPEN_AFTER_MS": "1800000",
        },
        "conservative": {
            "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "90",
            "GOVERNOR_MAX_USAGE_FIVE_HOUR": "85",
            "GOVERNOR_MAX_USAGE_SEVEN_DAY": "90",
            "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME": "60",
            "GOVERNOR_SAFETY_MARGIN_MS": "300000",
            "GOVERNOR_MONITORING_INTERVAL_MS": "20000",
            "GOVERNOR_METRICS_FAILOPEN_AFTER_MS": "3600000",
        },
        "relaxed": {
            "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": "98",
            "GOVERNOR_MAX_USAGE_FIVE_HOUR": "97",
            "GOVERNOR_MAX_USAGE_SEVEN_DAY": "98",
            "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME": "30",
            "GOVERNOR_SAFETY_MARGIN_MS": "60000",
            "GOVERNOR_MONITORING_INTERVAL_MS": "30000",
            "GOVERNOR_METRICS_FAILOPEN_AFTER_MS": "1800000",
        },
    }
    return dict(presets[name])


def _saved_governor_preset(existing: Dict[str, str]) -> int:
    for number, name in enumerate(("recommended", "conservative", "relaxed"), 1):
        if all(existing.get(key) == value for key, value in governor_preset(name).items()):
            return number
    return 4 if any(key in existing for key in governor_preset("recommended")) else 1


def configure_governor(prompt: Prompt, existing_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    existing = existing_env or {}

    def saved(key: str, fallback: float, scale: float = 1.0) -> float:
        try:
            return float(existing[key]) / scale
        except (KeyError, ValueError):
            return fallback

    preset = prompt.choose(
        "Choose the Governor preset",
        (
            "Recommended: pause at 92% (5 h) or 97% (weekly), 2-minute predictive margin",
            "Conservative: pause at 85% (5 h) or 90% (weekly), 5-minute predictive margin",
            "Relaxed: pause at 97% (5 h) or 98% (weekly), 1-minute predictive margin",
            "Custom",
        ),
        default=_saved_governor_preset(existing),
    )
    if preset <= 3:
        return governor_preset(("recommended", "conservative", "relaxed")[preset - 1])

    threshold = prompt.number("Pause threshold (%)", saved("GOVERNOR_MAXIMUM_USAGE_PERCENTAGE", 95), 50, 99.9)
    resume_available = prompt.number("Minimum free capacity before resume (%)",
                                     saved("GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME", 50), 1, 100)
    safety_seconds = prompt.number("Predictive safety margin (seconds)",
                                   saved("GOVERNOR_SAFETY_MARGIN_MS", 120, 1000), 0, 3600, integer=True)
    poll_seconds = prompt.number("Usage polling interval (seconds)",
                                 saved("GOVERNOR_MONITORING_INTERVAL_MS", 30, 1000), 5, 600, integer=True)
    return {
        "GOVERNOR_MAXIMUM_USAGE_PERCENTAGE": f"{threshold:g}",
        "GOVERNOR_MAX_USAGE_FIVE_HOUR": f"{threshold:g}",
        "GOVERNOR_MAX_USAGE_SEVEN_DAY": f"{threshold:g}",
        "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME": f"{resume_available:g}",
        "GOVERNOR_SAFETY_MARGIN_MS": str(int(safety_seconds * 1000)),
        "GOVERNOR_MONITORING_INTERVAL_MS": str(int(poll_seconds * 1000)),
    }


def is_valid_chat_id(value: str) -> bool:
    """Telegram chat IDs are integers; a bot @username is silently undeliverable."""
    return bool(CHAT_ID_PATTERN.match(str(value or "").strip()))


def telegram_bot_username(
    token: str,
    *,
    opener: Callable[..., object] = urllib.request.urlopen,
) -> Optional[str]:
    """Return the bot username so the wizard can offer a direct t.me link."""
    if not token:
        return None
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/getMe",
            headers={"User-Agent": "gatekeeper-suite-installer/2"},
        )
        with opener(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if isinstance(payload, dict) and payload.get("ok"):
            username = (payload.get("result") or {}).get("username")
            return str(username) if username else None
    except (OSError, ValueError, urllib.error.URLError, urllib.error.HTTPError):
        return None
    return None


def _chat_id_from_update(update: object) -> Optional[str]:
    if not isinstance(update, dict):
        return None
    message = update.get("message") or update.get("callback_query", {}).get("message") or {}
    sender = update.get("callback_query", {}).get("from") or message.get("from") or {}
    value = (message.get("chat") or {}).get("id") or sender.get("id")
    if value is None:
        return None
    return str(value) if is_valid_chat_id(str(value)) else None


def discover_telegram_chat_id(
    token: str,
    *,
    opener: Callable[..., object] = urllib.request.urlopen,
    deadline_seconds: float = 90.0,
    poll_timeout: int = 5,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Optional[str]:
    """Poll for the user's /start message until it arrives or the deadline expires.

    The request deliberately carries no ``offset``: an offset confirms and deletes the
    updates, and Gatekeeper polls the very same shared queue for approval callbacks.

    TAKES the ``telegram-poll`` lease for the whole window (ETAPA-B, Fase 4): this is a raw
    second long-poll on the same token, and a snapshot check would be a 90-second TOCTOU — the
    governor daemon calls ``ensure_broker`` every cycle and would grab a lease that merely
    LOOKED free, producing the mutual 409 the broker exists to eliminate. Holding it makes the
    broker refuse to start (its own guard) and ``ensure_broker`` return the diagnosed refusal.
    """
    if not token:
        return None
    lease = None
    try:
        from suite_core.locks import FileLease
        lease = FileLease("telegram-poll", stale_after=deadline_seconds + 30)
        if not lease.acquire():
            print("  ! Ha um poller ativo neste token (lease telegram-poll ocupado — broker ou "
                  "sessao legada).")
            print("    Encerre-o antes de descobrir o chat id, ou informe o chat id manualmente.")
            return None
    except ImportError:
        lease = None
    try:
        return _discover_telegram_chat_id_polling(
            token, opener=opener, deadline_seconds=deadline_seconds,
            poll_timeout=poll_timeout, clock=clock, sleep=sleep)
    finally:
        if lease is not None:
            lease.release()


def _discover_telegram_chat_id_polling(
    token: str,
    *,
    opener: Callable[..., object],
    deadline_seconds: float,
    poll_timeout: int,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> Optional[str]:
    """The polling body, split out so the lease wrapper above stays readable."""
    deadline = clock() + deadline_seconds
    while True:
        try:
            request = urllib.request.Request(
                f"https://api.telegram.org/bot{token}/getUpdates?timeout={poll_timeout}",
                headers={"User-Agent": "gatekeeper-suite-installer/2"},
            )
            with opener(request, timeout=poll_timeout + 10) as response:
                payload = json.loads(response.read().decode("utf-8"))
            results = payload.get("result", []) if isinstance(payload, dict) and payload.get("ok") else []
            for update in reversed(results):
                detected = _chat_id_from_update(update)
                if detected:
                    return detected
        except (OSError, ValueError, urllib.error.URLError, urllib.error.HTTPError):
            return None
        if clock() >= deadline:
            return None
        sleep(1.0)


def configure_telegram(prompt: Prompt, existing_env: Optional[Dict[str, str]] = None, *,
                       ask: bool = True) -> Dict[str, str]:
    """`ask=False` when the person already said they want Telegram."""
    existing = existing_env or {}
    if ask and not prompt.confirm("Enable Telegram approvals and Governor notifications?",
                          default=existing.get("GATEKEEPER_REMOTE") == "telegram"):
        return {
            "GATEKEEPER_REMOTE": "",
            "GATEKEEPER_REMOTE_TOKEN": "",
            "GATEKEEPER_REMOTE_CHAT_ID": "",
        }
    env: Dict[str, str] = {"GATEKEEPER_REMOTE": "telegram"}
    if not existing.get("GATEKEEPER_REMOTE_TOKEN"):
        prompt.info("You need your own bot: open https://t.me/BotFather, send /newbot, choose a name, and copy "
                    "the token it gives you.")
    _set_secret(env, "GATEKEEPER_REMOTE_TOKEN", prompt, "Telegram bot token", existing)
    token = env.get("GATEKEEPER_REMOTE_TOKEN") or existing.get("GATEKEEPER_REMOTE_TOKEN", "")
    chat_default = existing.get("GATEKEEPER_REMOTE_CHAT_ID", "")
    if chat_default and not is_valid_chat_id(chat_default):
        prompt.warning(
            f"The saved chat ID ({chat_default}) is not numeric and cannot receive messages; it will be replaced."
        )
        chat_default = ""
    if prompt.confirm(
        "Detect the chat ID from the Telegram /start message?", default=not chat_default
    ):
        username = telegram_bot_username(token)
        if username:
            prompt.info(f"Open https://t.me/{username}, tap Start (or send /start), then wait here.")
        else:
            prompt.info("Send /start to the bot, then wait here.")
        with prompt.status("Waiting for the Telegram /start message..."):
            detected = discover_telegram_chat_id(token)
        if detected:
            chat_default = detected
            prompt.success(f"Telegram chat ID detected: {detected}")
        else:
            prompt.warning("No /start message arrived; enter the numeric chat ID manually.")
    while True:
        candidate = prompt.text("Authorized Telegram chat ID (numeric)", chat_default, required=True)
        if is_valid_chat_id(candidate):
            env["GATEKEEPER_REMOTE_CHAT_ID"] = candidate.strip()
            break
        prompt.error("The chat ID must be numeric, such as 1234567890 — a bot @username will not work.")
        chat_default = ""
    try:
        timeout_default = min(3600, max(5, int(existing.get("GATEKEEPER_REMOTE_TIMEOUT", ""))))
    except ValueError:
        timeout_default = 200
    timeout = prompt.number("Remote approval timeout (seconds)", timeout_default, 5, 3600, integer=True)
    env["GATEKEEPER_REMOTE_TIMEOUT"] = str(int(timeout))
    return env


def _existing_backend_chain(existing_env: Dict[str, str]) -> List[str]:
    raw = existing_env.get("GATEKEEPER_BACKEND_CHAIN") or existing_env.get("GATEKEEPER_BACKEND") or ""
    return [part.strip().lower() for part in raw.split(",") if part.strip()]


def recommended_plan(
    mode: str = "recommended",
    existing_env: Optional[Dict[str, str]] = None,
    components: Iterable[str] = VALID_COMPONENTS,
) -> InstallPlan:
    """Build a low-decision safe plan from services and credentials already available."""
    existing = existing_env or {}
    chain = _existing_backend_chain(existing)
    if not chain:
        credential_backends = (
            ("gemini", "GATEKEEPER_GEMINI_API_KEY"),
            ("cerebras", "GATEKEEPER_CEREBRAS_API_KEY"),
            ("openrouter", "OPENROUTER_API_KEY"),
            ("openai", "OPENAI_API_KEY"),
            ("claude", "ANTHROPIC_API_KEY"),
            ("custom", "GATEKEEPER_CUSTOM_URL"),
        )
        detected = [backend for backend, key in credential_backends if existing.get(key)]
        if mode == "private" or shutil.which("ollama"):
            chain = ["ollama", *[item for item in detected if item != "ollama"]]
        else:
            chain = detected or ["ollama"]
    if mode == "private":
        chain = ["ollama"]
    selected = tuple(dict.fromkeys(components)) or VALID_COMPONENTS
    env: Dict[str, str] = {}
    if COMPONENT_GATEKEEPER in selected:
        env.update({
            # Fase 3 do plano 2026-08-20: a CHAIN e canonica; o preset deixou de
            # emitir as chaves deprecadas (BACKEND continua lido como alias em
            # instalacoes antigas, mas nao nasce mais em instalacao nova).
            "GATEKEEPER_BACKEND_CHAIN": ",".join(chain),
            "GATEKEEPER_AUTO_FLOOR": "balanced",
            "GATEKEEPER_FAILOPEN_MAX_RISK": "low" if mode == "private" else "medium",
            "GATEKEEPER_SMART_REVIEW": "true",
            "GATEKEEPER_THIRD_PARTY_MINIMAL": "true",
            "GATEKEEPER_CLAUDE_HEADLESS": "false" if mode == "private" else "true",
            "GATEKEEPER_OLLAMA_URL": existing.get("GATEKEEPER_OLLAMA_URL", "http://localhost:11434/api/chat"),
            "GATEKEEPER_MODEL": existing.get("GATEKEEPER_MODEL", "qwen2.5"),
            "GATEKEEPER_NOTIFY_PAUSE": "true",
            "GATEKEEPER_NOTIFY_RESUME": "true",
            "GATEKEEPER_NOTIFY_RECOVERY": "true",
            "GATEKEEPER_NOTIFY_HEARTBEAT": "true",
        })
    if COMPONENT_GOVERNOR in selected:
        env.update(governor_preset("recommended" if mode == "recommended" else "conservative"))
    # Reuse existing values instead of asking again. Secrets remain hidden and unchanged.
    for key, value in existing.items():
        if key in MANAGED_ENV_KEYS and value and key not in env:
            env[key] = value
    return InstallPlan(
        components=selected,
        env=env,
        install_dependencies=COMPONENT_GATEKEEPER in selected,
        replace_managed_env=True,
    )


def backend_diagnostics(env: Dict[str, str]) -> List[CheckResult]:
    """Fast local validation; no paid provider request is made automatically."""
    chain = [part.strip() for part in env.get("GATEKEEPER_BACKEND_CHAIN", "").split(",") if part.strip()]
    results: List[CheckResult] = []
    key_map = {
        "gemini": "GATEKEEPER_GEMINI_API_KEY", "cerebras": "GATEKEEPER_CEREBRAS_API_KEY",
        "openrouter": "OPENROUTER_API_KEY", "openai": "OPENAI_API_KEY",
        "claude": "ANTHROPIC_API_KEY", "custom": "GATEKEEPER_CUSTOM_URL",
        "omniroute": "GATEKEEPER_OMNIROUTE_URL",
    }
    for backend in chain:
        if backend == "ollama":
            # Keep automatic diagnostics non-blocking. Running `ollama list` here
            # can hang on Windows before the next interactive prompt is rendered.
            # Reachability/model discovery belongs to the explicit live provider
            # validation step (`probe_chain`) shown later in the installer.
            binary = shutil.which("ollama")
            model = env.get("GATEKEEPER_MODEL", "qwen2.5")
            results.append(CheckResult(
                "Ollama configuration",
                False,
                bool(binary),
                f"CLI found; selected model: {model}" if binary else "`ollama` was not found on PATH",
                f"Install Ollama, start it, then run `ollama pull {model}`." if not binary else "",
            ))
            continue
        key = key_map.get(backend)
        ok = bool(key and env.get(key))
        results.append(CheckResult(
            f"{backend} configuration", False, ok,
            "credential/endpoint configured" if ok else f"missing {key or 'configuration'}",
            "Re-run configure and provide the required value." if not ok else "",
        ))
    return results


def has_analysis_model(env: Dict[str, str], checks: Sequence[CheckResult],
                       which: Callable[[str], Optional[str]] = shutil.which) -> bool:
    """Can anything analyze a command? `claude -p` counts: it uses the Claude account."""
    return any(check.ok for check in checks) or (
        _saved_flag({"flag": env.get("GATEKEEPER_CLAUDE_HEADLESS", "false")}, "flag") and bool(which("claude")))


def offer_analysis_model(prompt: Prompt, existing_env: Dict[str, str],
                         which: Callable[[str], Optional[str]] = shutil.which) -> Dict[str, str]:
    """No model answers: explain what that means and let the person pick a way out."""
    prompt.warning("No analysis model is available. Known-safe commands still pass and known-dangerous ones "
                   "still stop, but nothing can judge the rest.")
    options = [("gemini", f"Use Gemini (free key at {GEMINI_KEY_PAGE})"),
               ("ollama", f"Use Ollama on this computer (install it from {OLLAMA_PAGE}, then "
                          "`ollama pull qwen2.5`)")]
    if which("claude"):
        options.append(("headless", "Use `claude -p`, which consumes your Claude account limit"))
    options.append(("none", "Continue without a model: anything above low risk asks you"))
    choice = options[prompt.choose("How should commands be analyzed?", [text for _name, text in options]) - 1][0]
    if choice == "gemini":
        env = {"GATEKEEPER_BACKEND_CHAIN": "gemini", "GATEKEEPER_GEMINI_MODEL": "gemini-flash-latest"}
        _set_secret(env, "GATEKEEPER_GEMINI_API_KEY", prompt, "Gemini API key", existing_env)
        return env
    if choice == "ollama":
        # Low until the model answers: it may never be installed.
        return {"GATEKEEPER_BACKEND_CHAIN": "ollama", **NO_MODEL_ENV}
    return {"GATEKEEPER_CLAUDE_HEADLESS": "true"} if choice == "headless" else dict(NO_MODEL_ENV)


def telegram_diagnostic(
    env: Dict[str, str],
    *,
    send_test: bool = False,
    opener: Callable[..., object] = urllib.request.urlopen,
) -> CheckResult:
    """Validate Telegram token/chat without exposing them in output."""
    token = str(env.get("GATEKEEPER_REMOTE_TOKEN") or "").strip()
    chat_id = str(env.get("GATEKEEPER_REMOTE_CHAT_ID") or "").strip()
    if not token or not chat_id:
        return CheckResult(
            "Telegram remote", False, False, "token or chat ID is missing",
            "Run configure and provide both values.",
        )
    try:
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/getMe",
            headers={"User-Agent": "gatekeeper-suite-installer/2"},
        )
        with opener(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not isinstance(payload, dict) or not payload.get("ok"):
            raise ValueError("Telegram rejected the bot token")
        bot = ((payload.get("result") or {}).get("username") or "bot")
        if send_test:
            body = json.dumps({
                "chat_id": chat_id,
                "text": "gatekeeper-suite: Telegram integration validated successfully.",
            }).encode("utf-8")
            request = urllib.request.Request(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data=body,
                headers={"Content-Type": "application/json", "User-Agent": "gatekeeper-suite-installer/2"},
                method="POST",
            )
            with opener(request, timeout=15) as response:
                sent = json.loads(response.read().decode("utf-8"))
            if not isinstance(sent, dict) or not sent.get("ok"):
                raise ValueError("bot is valid but the test message could not be delivered")
        detail = f"@{bot} validated" + ("; test message delivered" if send_test else "")
        return CheckResult("Telegram remote", False, True, detail, "")
    except (OSError, ValueError, urllib.error.URLError, urllib.error.HTTPError) as exc:
        return CheckResult(
            "Telegram remote", False, False, f"validation failed: {type(exc).__name__}",
            "Confirm the token, send /start to the bot, and verify the authorized chat ID.",
        )


def build_interactive_plan(
    prompt: Prompt,
    existing_env: Optional[Dict[str, str]] = None,
    components: Optional[Tuple[str, ...]] = None,
    *,
    initial_env: Optional[Dict[str, str]] = None,
    start_step: str = "components",
    progress: Optional[Callable[[str, Tuple[str, ...], Dict[str, str]], None]] = None,
) -> InstallPlan:
    """Build or resume the wizard while autosaving only non-secret progress.

    ``start_step`` is the next section to execute. A cancelled provider/Telegram
    section is repeated on resume so secrets never need to be stored in a draft.
    """
    order = {"components": 0, "gatekeeper": 1, "governor": 2, "telegram": 3, "review": 4}
    position = order.get(start_step, 0)
    selected = components or component_selection(prompt)
    env: Dict[str, str] = dict(initial_env or {})

    def saved(next_step: str) -> None:
        if progress is not None:
            progress(next_step, tuple(selected), dict(env))

    if position <= 0:
        saved("gatekeeper" if COMPONENT_GATEKEEPER in selected else ("governor" if COMPONENT_GOVERNOR in selected else "telegram"))
    if COMPONENT_GATEKEEPER in selected and position <= 1:
        env.update(configure_gatekeeper(prompt, {**(existing_env or {}), **env}))
        saved("governor" if COMPONENT_GOVERNOR in selected else "telegram")
    if COMPONENT_GOVERNOR in selected and position <= 2:
        env.update(configure_governor(prompt, {**(existing_env or {}), **env}))
        saved("telegram")
    if (COMPONENT_GATEKEEPER in selected or COMPONENT_GOVERNOR in selected) and position <= 3:
        env.update(configure_telegram(prompt, {**(existing_env or {}), **env}))
        saved("review")
    return InstallPlan(
        components=tuple(selected),
        env=env,
        install_dependencies=COMPONENT_GATEKEEPER in selected,
        replace_managed_env=True,
    )


def existing_settings_env(settings_path: str) -> Dict[str, str]:
    try:
        with open(settings_path, encoding="utf-8-sig") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    env = data.get("env", {}) if isinstance(data, dict) else {}
    public = {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}
    public.update(SecretStore().read())
    return public


def ollama_diagnostic(
    env: Dict[str, str],
    which: Callable[[str], Optional[str]] = shutil.which,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> Optional[CheckResult]:
    chain = [part.strip() for part in env.get("GATEKEEPER_BACKEND_CHAIN", "").split(",")]
    if "ollama" not in chain:
        return None
    binary = which("ollama")
    if not binary:
        return CheckResult(
            "Ollama backend",
            False,
            False,
            "`ollama` was not found on PATH",
            "Install Ollama, start it, then run `ollama pull %s`." % env.get("GATEKEEPER_MODEL", "qwen2.5"),
        )
    ok, detail = _run_version([binary, "list"], runner)
    return CheckResult(
        "Ollama backend",
        False,
        ok,
        detail,
        "Start Ollama and pull the selected model: `ollama pull %s`." % env.get("GATEKEEPER_MODEL", "qwen2.5"),
    )
