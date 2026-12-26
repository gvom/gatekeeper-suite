"""Unified, redacted health report for the suite."""
from __future__ import annotations

import os
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .backend_health import BackendCircuitStore
from .constants import TELEGRAM_CHAT_ID_REGEX
from .i18n import tr
from .locks import pid_alive as _pid_alive
from .manifest import ManifestStore
from .paths import config_base_dir, hooks_dir, load_json, settings_path, suite_dir
from .recovery_journal import RecoveryJournal
from .secrets import SecretStore

CHAT_ID_PATTERN = re.compile(TELEGRAM_CHAT_ID_REGEX)


@dataclass
class HealthItem:
    key: str
    status: str
    summary: str
    remediation: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    # Vocabulario de §16 (`OK`/`DEGRADED`/`BROKEN`/`DISABLED`), quando o item quer distinguir
    # "desligado por escolha" de "quebrado". Vazio = derivado de `status`, e todo item antigo
    # continua valendo sem tocar em nada.
    level: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def severity(self) -> str:
        if self.level:
            return self.level
        return {"ok": "OK", "warning": "DEGRADED", "error": "BROKEN"}.get(self.status, "DEGRADED")


@dataclass
class SuiteHealthReport:
    generated_at: str
    overall: str
    items: list[HealthItem]

    def to_dict(self) -> dict:
        return {
            "generatedAt": self.generated_at,
            "overall": self.overall,
            "items": [asdict(item) for item in self.items],
        }

    def item(self, key: str) -> Optional[HealthItem]:
        return next((item for item in self.items if item.key == key), None)


MANAGED_SCRIPTS = (
    "gatekeeper.py",
    "run_gatekeeper.py",
    "governor_barrier.py",
    "governor_monitor_start.py",
    "governor_inflight_end.py",
)


def _read_settings() -> dict:
    data = load_json(settings_path(), {})
    return data if isinstance(data, dict) else {}


def _hook_commands(settings: dict) -> list[str]:
    commands = []
    hooks = settings.get("hooks") or {}
    if not isinstance(hooks, dict):
        return commands
    for blocks in hooks.values():
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            for hook in block.get("hooks") or []:
                if isinstance(hook, dict):
                    commands.append(str(hook.get("command") or ""))
    return commands


def build_health_report(now: Optional[float] = None) -> SuiteHealthReport:
    now = time.time() if now is None else now
    items: list[HealthItem] = []
    cfg = config_base_dir()
    settings = _read_settings()
    env = dict(settings.get("env")) if isinstance(settings.get("env"), dict) else {}
    env.update(SecretStore().read())

    writable = os.access(cfg, os.W_OK) if cfg.exists() else os.access(cfg.parent, os.W_OK)
    items.append(HealthItem(
        "config_dir", "ok" if writable else "error", str(cfg),
        None if writable else "Grant write permission or set CLAUDE_CONFIG_DIR.",
    ))

    # Fase 3 do plano 2026-08-20: chave deprecada gravada merece aviso com rota de
    # saida — ela continua LIDA (alias), mas a proxima versao para de le-la.
    try:
        from . import config_registry as _reg
        _depr = sorted(k for k, v in (env or {}).items()
                       if k in _reg.SETTINGS and _reg.SETTINGS[k].deprecated)
        if _depr:
            _subs = ", ".join(f"{k} -> {_reg.SETTINGS[k].deprecated}" for k in _depr)
            items.append(HealthItem(
                "deprecated_keys", "warning",
                f"deprecated key(s) in settings: {', '.join(_depr)}",
                f"Migrate and remove them ({_subs}); reading stops in a future version.",
            ))
    except Exception:
        pass

    # P07: interruptor mestre em primeiro plano — uma suite desligada "funciona"
    # perfeitamente em silencio, e o doctor tem de dizer o porque.
    try:
        from .kill_switch import suite_disabled
        if suite_disabled():
            items.append(HealthItem(
                "suite", "warning", "DISABLED by owner (GATEKEEPER_SUITE_DISABLED)",
                "Re-enable with: suite_cli.py enable",
            ))
    except Exception:
        pass

    commands = _hook_commands(settings)
    # A politica tambem registra. No modo hardened os hooks moram nela de proposito e saem do
    # escopo de usuario para nao executar duas vezes; contar so o `settings.json` fazia o relatorio
    # anunciar "hooks ausentes" exatamente quando a imposicao estava ativa.
    try:
        from .observability import policy_hooks
        commands = list(commands) + [
            str(gancho.get("command", ""))
            for blocos in policy_hooks().values() for bloco in blocos
            if isinstance(bloco, dict)
            for gancho in (bloco.get("hooks") or []) if isinstance(gancho, dict)]
    except Exception:
        pass
    manifest_store = ManifestStore()
    manifest = manifest_store.read()
    components = set(manifest.components) if manifest else set()
    if not components:
        if any("gatekeeper.py" in command for command in commands):
            components.add("gatekeeper")
        if any("governor_" in command for command in commands):
            components.add("governor")
    expected_hooks = []
    if "gatekeeper" in components:
        expected_hooks.append("gatekeeper.py")
    if "governor" in components:
        expected_hooks.extend(("governor_barrier.py", "governor_monitor_start.py", "governor_inflight_end.py"))
    missing_hooks = [name for name in expected_hooks if not any(name in cmd for cmd in commands)]
    existing_runtime = [name for name in expected_hooks if (hooks_dir() / name).is_file()]
    missing_runtime = [name for name in expected_hooks if name not in existing_runtime]
    if not expected_hooks:
        hook_status = "warning"
        hook_summary = "suite hooks are not installed"
        hook_remediation = "Run `gatekeeper-suite install`."
    elif missing_hooks or missing_runtime:
        hook_status = "error" if missing_hooks and not existing_runtime else "warning"
        parts = []
        if missing_hooks:
            parts.append("hook registrations")
        if missing_runtime:
            parts.append("runtime files")
        hook_summary = "missing selected " + " and ".join(parts)
        hook_remediation = "Run `gatekeeper-suite repair`."
    else:
        hook_status = "ok"
        hook_summary = "all selected hooks and runtime files are present"
        hook_remediation = None
    items.append(HealthItem(
        "hooks", hook_status, hook_summary, hook_remediation,
        {"expected": expected_hooks, "missingRegistrations": missing_hooks, "missingRuntime": missing_runtime, "runtimeFiles": existing_runtime},
    ))

    drift = manifest_store.drift(manifest)
    if not manifest:
        items.append(HealthItem("manifest", "warning", "installation manifest is missing", "Run repair or reinstall."))
    elif drift["missing"] or drift["modified"]:
        items.append(HealthItem("manifest", "warning", "installed files differ from the manifest", "Run `gatekeeper-suite repair`.", drift))
    else:
        from .constants import SUITE_VERSION
        version_status = "ok" if manifest.version == SUITE_VERSION else "warning"
        items.append(HealthItem(
            "manifest", version_status, f"installed {manifest.version}; bundled CLI {SUITE_VERSION}",
            "Run `gatekeeper-suite update --apply` or reinstall." if version_status == "warning" else None,
            {"origin": manifest.origin, "components": list(manifest.components)},
        ))

    lock = cfg / "governor" / "monitor.lock"
    pid = None
    try:
        pid = int(lock.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pass
    daemon_alive = bool(pid and _pid_alive(pid))
    governor_selected = any("governor_monitor_start.py" in cmd for cmd in commands)
    items.append(HealthItem(
        "governor_daemon",
        "ok" if daemon_alive or not governor_selected else "warning",
        f"running (pid {pid})" if daemon_alive else ("not enabled" if not governor_selected else "not running"),
        "Start a Claude Code session or run repair." if governor_selected and not daemon_alive else None,
    ))

    state = load_json(cfg / "governor" / "state.json", {})
    if isinstance(state, dict) and state:
        updated = state.get("updatedAt")
        governor_state_name = str(state.get("state", "unknown"))
        governor_state_status = "error" if governor_state_name == "FAILED" else "ok"
        items.append(HealthItem("governor_state", governor_state_status, governor_state_name,
            "Review Governor logs and run doctor." if governor_state_status == "error" else None, details={
            "usagePercentage": state.get("usagePercentage"),
            "expectedResetAt": state.get("expectedResetAt"),
            "pressureWindow": state.get("pressureWindow"),
            "updatedAt": updated,
        }))
    elif governor_selected:
        items.append(HealthItem("governor_state", "warning", "state has not been initialized", "Start a Claude Code session."))

    chain = [part.strip() for part in str(env.get("GATEKEEPER_BACKEND_CHAIN") or env.get("GATEKEEPER_BACKEND") or "").split(",") if part.strip()]
    if any("gatekeeper.py" in cmd for cmd in commands):
        items.append(HealthItem(
            "gatekeeper_backends", "ok" if chain else "warning",
            ", ".join(chain) if chain else "no configured backend",
            None if chain else "Run `gatekeeper-suite configure`.",
        ))

    failopen = load_json(cfg / "gatekeeper_failopen.json", {})
    count = int(failopen.get("count", 0)) if isinstance(failopen, dict) else 0
    items.append(HealthItem(
        "fail_open", "warning" if count >= 20 else "ok",
        f"{count} fail-open decision(s) in the current counter window",
        "Check backend health and credentials." if count >= 20 else None,
    ))

    backend_states = BackendCircuitStore(cfg / "gatekeeper_cb.json").read()
    open_backends = {
        name: state for name, state in backend_states.items()
        if float(state.get("openUntil", 0) or 0) > now
    }
    items.append(HealthItem(
        "circuit_breaker", "warning" if open_backends else "ok",
        ("open for " + ", ".join(sorted(open_backends))) if open_backends else "all configured backends closed",
        "Check only the affected provider connectivity; healthy backends remain available." if open_backends else None,
        {"backends": backend_states},
    ))

    lentos = sorted(name for name, state in backend_states.items()
                    if float(state.get("slowUntil", 0) or 0) > now)
    items.append(HealthItem(
        "slow_backends", "warning" if lentos else "ok",
        ("moved to the end of the chain for answering slowly: " + ", ".join(lentos)) if lentos
        else "no backend is answering slowly",
        "Run `gatekeeper-suite metrics` to compare response times." if lentos else None,
    ))

    from .housekeeping import WARN_BYTES, disk_usage
    ocupado = disk_usage()
    items.append(HealthItem(
        "disk_usage", "warning" if ocupado > WARN_BYTES else "ok",
        f"suite folder uses {ocupado / 1024 / 1024:.0f} MB",
        "Look for large logs with `gatekeeper-suite logs`." if ocupado > WARN_BYTES else None,
    ))

    # Use the runtime tracker instead of counting marker files directly.  The
    # tracker applies the configured TTL and removes stale markers left behind
    # when PostToolUse was not delivered (for example after a terminated test or
    # Claude Code session).
    try:
        from governor.config import load_config as load_governor_config
        from governor.inflight import InflightTracker

        inflight = InflightTracker(load_governor_config()).count()
    except Exception:
        # Health reporting must remain fail-open even in a partial installation.
        inflight_dir = cfg / "governor" / "inflight"
        try:
            inflight = len([path for path in inflight_dir.iterdir() if path.is_file()])
        except OSError:
            inflight = 0
    items.append(HealthItem("inflight", "ok", f"{inflight} tool call(s) tracked"))

    pending = RecoveryJournal().pending()
    items.append(HealthItem(
        "recovery", "warning" if pending else "ok",
        f"{len(pending)} pending recovery record(s)",
        "Run `gatekeeper-suite recovery list`." if pending else None,
    ))

    remote = str(env.get("GATEKEEPER_REMOTE") or "").lower() == "telegram"
    chat_id = str(env.get("GATEKEEPER_REMOTE_CHAT_ID") or "").strip()
    remote_configured = bool(env.get("GATEKEEPER_REMOTE_TOKEN") and chat_id)
    if remote:
        if not remote_configured:
            items.append(HealthItem(
                "telegram", "error", "enabled but incomplete",
                "Run configure and validate the bot token/chat ID.",
            ))
        elif not CHAT_ID_PATTERN.match(chat_id):
            # A bot @username is the most common wrong value, and Telegram rejects it
            # without a local error, so every notification disappears silently.
            items.append(HealthItem(
                "telegram", "error", "chat ID is not numeric",
                "Use the numeric chat ID, not the bot @username. Run configure to detect it.",
            ))
        else:
            items.append(HealthItem("telegram", "ok", "configured"))

    # O modo aparece SEMPRE que o canal esta ligado, mesmo quando tudo esta bem: sem ele, uma
    # instalacao em hibrido e uma em legado ficam indistinguiveis no relatorio, e a primeira
    # pergunta de qualquer diagnostico remoto passa a ser "em que modo isto esta?".
    if remote:
        items.extend(_remote_mode_items(env))
        items.extend(_miniapp_items(env))

    items.extend(_manifest_items())
    items.extend(_git_bash_items(env))
    items.extend(_observability_items())
    items.extend(_plan_review_items())

    severity = {"ok": 0, "warning": 1, "error": 2}
    maximum = max((severity.get(item.status, 1) for item in items), default=0)
    overall = ("ok", "warning", "error")[maximum]
    return SuiteHealthReport(datetime.now(timezone.utc).isoformat(), overall, items)


def _observability_items() -> list:
    """Os quatorze itens de §16. Falha ao carregar nao pode custar o resto do relatorio."""
    try:
        from .observability import STATUS_BY_LEVEL, checks
    except Exception:
        return []
    itens = []
    try:
        for chave, nivel, resumo, remedio in checks():
            itens.append(HealthItem(chave, STATUS_BY_LEVEL.get(nivel, "warning"), resumo,
                                    remedio or None, level=nivel))
    except Exception as erro:
        itens.append(HealthItem("observability", "warning",
                                f"observability checks unavailable ({type(erro).__name__})"))
    return itens


def _compoe_ambiente(env) -> dict:
    """`env` do relatorio sobre `os.environ`, com o `env` ganhando.

    As duas metades do relatorio precisam ler a MESMA coisa, e precisam ler as duas fontes: o modo
    pode morar no bloco `env` do settings.json (que um terminal comum nao exporta) ou estar
    exportado no shell e ausente do arquivo. Uma versao anterior lia so uma delas e o relatorio
    imprimia `remote_mode: legacy` ao lado de `remote_mode_flow: permission flow: hybrid`.
    """
    return {**os.environ, **(env or {})}


def _remote_mode_items(env) -> list:
    """Modo remoto e, no hibrido, o estado das pecas que so ele usa.

    Fica em funcao propria porque a lista cresce com o hibrido: broker, channel, OTel e launcher
    entram aqui quando existirem. Enquanto nao existem, o item diz `pending` com o motivo — que e
    diferente de `error` (nada esta quebrado) e de omitir (o dono nao saberia que falta peca).

    Sem `suite_core.remote` nao emite nada: o modo e legado por definicao, e um item afirmando isso
    sem poder ler a configuracao seria adivinhacao.
    """
    # `polls_directly`, e nao `RemoteMode.HYBRID`. Os dois responderiam a mesma pergunta hoje, mas
    # o membro do enum e apagado quando o hibrido sai e uma comparacao com ele derrubaria este
    # relatorio INTEIRO por `AttributeError` — nao um item degradado, o doctor todo. `polls_directly`
    # sobrevive a remocao (tem cinco chamadores de producao) e passa a devolver sempre True, o que
    # faz as linhas do hibrido desaparecerem sozinhas.
    try:
        from suite_core.remote import diagnostics, polls_directly, remote_mode
    except Exception:
        return []

    ambiente = _compoe_ambiente(env)
    itens = [HealthItem("remote_mode", "ok", remote_mode(ambiente).value)]
    for aviso in diagnostics(ambiente):
        # `remote_mode_warning`, nao `remote_mode`: `report.item()` devolve o PRIMEIRO com a chave, e
        # um aviso que repetisse a chave do item ficaria invisivel por aquele acessor — assim como
        # num `{i.key: i for i in ...}`, que e como os testes leem o relatorio.
        itens.append(HealthItem("remote_mode_warning", "warning", aviso,
                                tr("Revise a configuração remota em `/config`.",
                                   "Review the remote settings in `/config`.")))
    if not polls_directly(env=ambiente):
        # ETAPA-B revisada: as pecas do hibrido sao o broker e o registro de modo do daemon —
        # channel/OTel/launcher foram aposentados pela politica da organizacao. Uma linha por
        # peca: o dono precisa ver QUAL falta.
        try:
            from suite_core.remote.broker_process import broker_status
            estado = broker_status()
        except Exception as erro:
            estado = {"healthy": False, "announced": False,
                      "poll_lease_other_pid": None, "erro": type(erro).__name__}
        if estado.get("healthy"):
            itens.append(HealthItem("hybrid_broker", "ok",
                                    tr("broker saudável (pid {pid})", "broker healthy (pid {pid})",
                                       pid=estado.get("pid"))))
        elif estado.get("poll_lease_other_pid"):
            itens.append(HealthItem(
                "hybrid_broker", "warning",
                tr("poller direto vivo (pid {pid}) detém o lease",
                   "a live direct poller (pid {pid}) holds the lease",
                   pid=estado["poll_lease_other_pid"]),
                tr("Feche as sessões legadas antes de usar o híbrido; o daemon sobe o broker "
                   "sozinho no ciclo seguinte.",
                   "Close the legacy sessions before using hybrid mode; the daemon starts the "
                   "broker by itself on the next cycle.")))
        else:
            itens.append(HealthItem(
                "hybrid_broker", "warning",
                tr("broker fora do ar", "broker down")
                + (tr(" (anunciado)", " (announced)") if estado.get("announced") else ""),
                tr("O daemon do governor inicia o broker a cada ciclo; confira o governor e o "
                   "broker.log.",
                   "The governor daemon starts the broker on every cycle; check the governor and "
                   "broker.log.")))
        # Modo do daemon x configurado: o modo e congelado por processo, e um daemon antigo
        # rodando legado depois da troca para hibrido e invisivel sem esta comparacao.
        # So vale com o pid VIVO: um arquivo velho de daemon morto produziria a divergencia para
        # sempre — descrevendo um processo que nao existe e escondendo o problema real.
        dados_modo = load_json(suite_dir() / "governor-mode.json", None)
        if isinstance(dados_modo, dict):
            modo_daemon = str(dados_modo.get("mode") or "")
            try:
                pid_daemon = int(dados_modo.get("pid") or 0)
            except (TypeError, ValueError):
                pid_daemon = 0
            modo_config = remote_mode(ambiente).value
            if pid_daemon and not _pid_alive(pid_daemon):
                itens.append(HealthItem(
                    "hybrid_daemon_mode", "warning",
                    tr("o daemon do governor não está rodando",
                       "the governor daemon is not running"),
                    tr("Abra uma sessão nova (o SessionStart o sobe) ou rode o monitor.",
                       "Open a new session (SessionStart starts it) or run the monitor.")))
            elif modo_daemon and modo_daemon != modo_config:
                itens.append(HealthItem(
                    "hybrid_daemon_mode", "warning",
                    tr("daemon subiu em '{daemon}', configuração pede '{config}'",
                       "daemon started in '{daemon}', configuration asks for '{config}'",
                       daemon=modo_daemon, config=modo_config),
                    tr("Reinicie o daemon do governor para o modo novo valer.",
                       "Restart the governor daemon for the new mode to take effect.")))
    return itens


def _miniapp_items(env) -> list:
    """Arco C: estado da Mini App. Desligada: um item `ok` dizendo isso — omitir faria o dono
    procurar por que a Mini App nao aparece; `error` diria que algo quebrou, e nao quebrou."""
    try:
        from suite_core.miniapp import flags
        from suite_core.miniapp.api_process import miniapp_status
        from suite_core.miniapp.health_probe import is_available
        from suite_core.miniapp.tunnel import public_url
    except Exception:
        return []
    if not flags.miniapp_enabled():
        return [HealthItem("miniapp", "ok", tr("Mini App desligada (GATEKEEPER_MINIAPP_ENABLED=false)",
                                              "Mini App off (GATEKEEPER_MINIAPP_ENABLED=false)"))]
    itens = []
    if not flags.static_url():
        itens.append(HealthItem("miniapp_static_url", "warning",
                                tr("GATEKEEPER_MINIAPP_STATIC_URL ausente ou sem https",
                                   "GATEKEEPER_MINIAPP_STATIC_URL missing or not https"),
                                tr("Grave a URL da página estática pelo CLI: configure --advanced --set "
                                   "GATEKEEPER_MINIAPP_STATIC_URL=https://...",
                                   "Save the static page URL through the CLI: configure --advanced --set "
                                   "GATEKEEPER_MINIAPP_STATIC_URL=https://...")))
    try:
        estado = miniapp_status()
    except Exception as erro:
        estado = {"healthy": False, "announced": False, "pid": None, "erro": type(erro).__name__}
    if estado.get("healthy"):
        itens.append(HealthItem("miniapp_api", "ok", tr("api saudável (pid {pid}, porta {porta})",
                                                    "api healthy (pid {pid}, port {porta})",
                                                    pid=estado.get("pid"), porta=estado.get("port"))))
    else:
        itens.append(HealthItem("miniapp_api", "warning",
                                tr("api fora do ar", "api down")
                                + (tr(" (anunciada)", " (announced)") if estado.get("announced") else ""),
                                tr("O daemon do governor sobe a API a cada ciclo; confira governor.log e miniapp.log.",
                                   "The governor daemon starts the API on every cycle; check governor.log and miniapp.log.")))
    url = public_url()
    if url:
        itens.append(HealthItem("miniapp_tunnel", "ok", tr("url pública: {url}", "public url: {url}", url=url)))
    else:
        itens.append(HealthItem("miniapp_tunnel", "warning", tr("sem url pública", "no public url"),
                                tr("Grave GATEKEEPER_MINIAPP_API_URL (named tunnel) ou GATEKEEPER_MINIAPP_TUNNEL=cloudflared.",
                                   "Set GATEKEEPER_MINIAPP_API_URL (named tunnel) or GATEKEEPER_MINIAPP_TUNNEL=cloudflared.")))
    if is_available():
        itens.append(HealthItem("miniapp_probe", "ok", tr("heartbeat fresco: SURFACE=auto oferece a Mini App",
                                                      "fresh heartbeat: SURFACE=auto offers the Mini App")))
    else:
        itens.append(HealthItem("miniapp_probe", "warning",
                                tr("heartbeat ausente ou velho: SURFACE=auto cai para chat",
                                   "missing or old heartbeat: SURFACE=auto falls back to chat"),
                                tr("Normal por até 90s após subir a API. Persistindo, confira miniapp.log "
                                   "e a URL pública (GATEKEEPER_MINIAPP_API_URL / túnel).",
                                   "Normal for up to 90s after the API starts. If it persists, check "
                                   "miniapp.log and the public URL (GATEKEEPER_MINIAPP_API_URL / tunnel).")))
    return itens


def _git_bash_items(env, *, windows: bool = os.name == "nt") -> list:
    """No Windows os ganchos rodam no Git Bash. Desde a 2.1.299, sem ele o Claude Code recusa a ferramenta."""
    if not windows:
        return []
    fixado = str(env.get("CLAUDE_CODE_GIT_BASH_PATH") or os.environ.get("CLAUDE_CODE_GIT_BASH_PATH") or "")
    git = shutil.which("git")
    candidatos = [fixado] if fixado else [
        *([os.path.join(os.path.dirname(os.path.dirname(git)), "bin", "bash.exe")] if git else []),
        r"C:\Program Files\Git\bin\bash.exe"]
    achado = next((c for c in candidatos if os.path.isfile(c)), "")
    if achado:
        return [HealthItem("git_bash", "ok", achado)]
    return [HealthItem("git_bash", "error",
                       tr("Git Bash não encontrado: o Claude Code recusa as ferramentas que têm gancho",
                          "Git Bash not found: Claude Code refuses the tools that have hooks"),
                       tr("Instale o Git para Windows ou aponte CLAUDE_CODE_GIT_BASH_PATH para o bash.exe.",
                          "Install Git for Windows or point CLAUDE_CODE_GIT_BASH_PATH to bash.exe."))]


def _manifest_items() -> list:
    """Estado dos manifestos de execucao.

    Existe por um modo de falha silencioso: o manifesto e o que o verificador de encerramento usa
    para saber o que ficou pendente, e "nenhum manifesto" e indistinguivel de "nada a fazer". Se o
    hook de abertura nao estiver registrado, a suite fica cega exatamente nas sessoes com plano — e
    nada no `doctor` diria isso.
    """
    # `ManifestStore` fica DE FORA do import: este modulo ja tem um com esse nome, que e o da
    # instalacao. Duas lojas homonimas no mesmo arquivo e o tipo de colisao que passa em revisao e
    # falha em producao.
    from .run_manifest import ACTIVE, RunManifest, runs_dir

    try:
        ativos, fechados, abertas = 0, 0, 0
        for caminho in runs_dir().glob("*.json"):
            dados = load_json(caminho, None)
            if not isinstance(dados, dict) or not dados.get("sessionId"):
                continue
            try:
                manifesto = RunManifest.from_dict(dados)
            except Exception:
                continue
            if manifesto.lifecycle == ACTIVE:
                ativos += 1
            else:
                fechados += 1
            abertas += len(manifesto.open_interactions())
    except Exception as erro:
        return [HealthItem("manifests", "warning",
                           f"could not read run manifests ({type(erro).__name__})",
                           "Check permissions on <config>/gatekeeper-suite/runs.")]

    registrado = False
    try:
        from .observability import policy_hooks
        dados = load_json(settings_path(), {}) or {}
        blocos = list((dados.get("hooks") or {}).get("PostToolUse", []))
        # A politica conta como registro: no modo hardened os hooks vivem la de proposito.
        blocos += list(policy_hooks().get("PostToolUse", []))
        for bloco in blocos:
            for gancho in bloco.get("hooks", []) if isinstance(bloco, dict) else []:
                if "manifest_bootstrap" in str(gancho.get("command", "")):
                    registrado = True
    except Exception:
        registrado = False

    if not registrado:
        return [HealthItem(
            "manifests", "warning",
            f"bootstrap hook not registered; {ativos} active, {fechados} closed",
            "Reinstall so PostToolUse|ExitPlanMode opens a manifest; without it the closure "
            "verifier cannot tell an unplanned session from unfinished work.")]
    resumo = f"bootstrap registered; {ativos} active, {fechados} closed"
    if abertas:
        resumo += f", {abertas} interaction(s) awaiting resolution"
    return [HealthItem("manifests", "ok", resumo)]


def _plan_review_items() -> list:
    """Verificacoes de §20. O nivel de imposicao e reportado sem promessa.

    `ADVISORY` nunca aparece como garantia mecanica: politica que o proprio agente consegue
    reescrever nao impoe nada, e chamar isso de `ENFORCED` seria o pior defeito possivel num
    health check de seguranca.
    """
    itens = []
    try:
        from plan_review.config import ConfigError, config_path, load_config
        from suite_core import managed_settings
    except Exception:
        return itens

    try:
        configuracao = load_config()
    except ConfigError as erro:
        itens.append(HealthItem(
            "plan_review", "error", f"configuration unusable: {erro}",
            "Fix or remove <config>/plan_review.json; the gate blocks while it is unreadable."))
        return itens
    except Exception:
        return itens

    if not configuracao.present:
        itens.append(HealthItem("plan_review", "ok", "not installed (gate inert)",
                                details={"enforcement": managed_settings.DISABLED}))
        return itens

    estado = managed_settings.inspect()
    nivel = estado.enforcement(feature_enabled=configuracao.enabled)
    detalhes = {
        "enabled": configuracao.enabled,
        "onUndecided": configuracao.on_undecided,
        "panelEnabled": configuracao.panel_enabled,
        "enforcement": nivel,
        "securityMode": "hardened" if estado.installed else "standard",
        "policyFragment": str(estado.fragment),
        "policyInstalled": estado.installed,
        "policyWritableByUser": estado.writable_by_user,
        "configPath": str(config_path()),
    }
    if not configuracao.enabled:
        itens.append(HealthItem("plan_review", "ok", "disabled explicitly", details=detalhes))
        return itens

    hooks = _hook_commands(_read_settings())
    gate_registrado = any("plan_gate.py" in comando for comando in hooks)
    mutacao_registrado = any("plan_mutation_gate.py" in comando for comando in hooks)
    if not gate_registrado and not estado.installed:
        itens.append(HealthItem(
            "plan_gate", "error", "enabled but no hook is registered",
            "Run the installer again: the gate cannot block what never runs.",
            details=detalhes))
    else:
        itens.append(HealthItem("plan_gate", "ok", "hook registered", details=detalhes))

    if configuracao.on_undecided == "deny" and not mutacao_registrado and not estado.installed:
        itens.append(HealthItem(
            "plan_mutation_gate", "warning", "strict mode without the mutation hook",
            "Run the installer again so writes are blocked during a pending review.",
            details=detalhes))

    if nivel == managed_settings.BROKEN:
        itens.append(HealthItem(
            "plan_review_enforcement", "error", f"{nivel}: {estado.error}",
            "Reinstall the managed settings fragment or drop it.", details=detalhes))
    elif nivel == managed_settings.ENFORCED:
        itens.append(HealthItem("plan_review_enforcement", "ok", "ENFORCED (managed settings)",
                                details=detalhes))
    else:
        itens.append(HealthItem(
            "plan_review_enforcement", "warning",
            "ADVISORY: the gate can be removed by whoever can edit the configuration",
            "Install with --security-mode hardened, as administrator or root, for mechanical "
            "enforcement.", details=detalhes))
    return itens


def render_health(report: SuiteHealthReport, *, color: bool = True) -> str:
    labels = {"ok": "OK", "warning": "WARN", "error": "ERROR"}
    lines = [f"gatekeeper-suite health: {report.overall.upper()}"]
    for item in report.items:
        lines.append(f"[{labels.get(item.status, item.status.upper()):5}] {item.key}: {item.summary}")
        if item.remediation:
            lines.append(f"        -> {item.remediation}")
    return "\n".join(lines)


def print_health(report: SuiteHealthReport, *, color: bool = True, stream=None) -> bool:
    """Imprime o relatório, com `rich` quando ele existe e a saída é um terminal.

    Devolve `True` se usou `rich`. O caminho de texto continua sendo a implementação de referência:
    `rich` não está em `requirements.txt`, só no de UI, e com 25 itens a tabela é o que torna
    legível o que hoje é uma parede de linhas.

    Três condições, e as três importam: `rich` instalado, saída em TTY e cor pedida. Uma tabela
    redirecionada para arquivo ou pipe viraria borda ANSI dentro do texto de outra ferramenta, e é
    justamente por isso que `--json` e o redirecionamento continuam entregando o formato antigo.
    """
    import sys as _sys

    saida = stream if stream is not None else _sys.stdout
    if not color or not getattr(saida, "isatty", lambda: False)():
        print(render_health(report, color=color), file=saida)
        return False
    try:
        from rich.console import Console
        from rich.table import Table
    except Exception:
        print(render_health(report, color=color), file=saida)
        return False

    try:
        cores = {"ok": "green", "warning": "yellow", "error": "red"}
        console = Console(file=saida)
        tabela = Table(title=f"gatekeeper-suite health: {report.overall.upper()}",
                       show_lines=False, header_style="bold")
        tabela.add_column("", width=6)
        tabela.add_column("check", style="cyan", no_wrap=True)
        tabela.add_column("summary", overflow="fold")
        for item in report.items:
            estilo = cores.get(item.status, "white")
            # `severity` traz o vocabulario de §16 quando o item o declara (`DISABLED` e `DEGRADED`
            # dizem mais que `warning`), e cai no derivado quando não.
            rotulo = getattr(item, "severity", item.status.upper())
            resumo = item.summary
            if item.remediation:
                resumo = f"{resumo}\n[dim]-> {item.remediation}[/dim]"
            tabela.add_row(f"[{estilo}]{rotulo[:6]}[/{estilo}]", item.key, resumo)
        console.print(tabela)
        return True
    except Exception:
        # Falha de renderização não pode custar o diagnóstico — que é justamente o que se está
        # tentando ler quando algo está errado.
        print(render_health(report, color=color), file=saida)
        return False
