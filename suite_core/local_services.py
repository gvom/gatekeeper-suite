"""Serviços locais de LLM (Ollama, OmniRoute) sob demanda das sessões (Rodada 11, Fase 5).

Regra:
- **gerenciado** quando o backend está na cadeia, não está desativado e
  `GATEKEEPER_<SVC>_MANAGE` não é `false`;
- **inicia** quando há demanda (sessão viva não pausada e governor rodando) e o serviço não
  responde;
- **para** depois de `GATEKEEPER_LOCAL_SERVICE_IDLE_S` (padrão 300s) sem demanda, e **só** se foi a
  suíte que o iniciou. Serviço que já estava de pé (tarefa agendada do OmniRoute, app de bandeja do
  Ollama) nunca é tocado.

A decisão (`reconcile`) é pura: sondas, partida, parada e relógio entram por parâmetro. O monitor do
governor chama `ensure_local_services` a cada ciclo.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
import urllib.parse
from dataclasses import dataclass
from typing import Callable, Dict, List, Mapping, Optional

from .paths import atomic_write_json, load_json, suite_dir

STATE_FILE = "local_services.json"
DEFAULT_IDLE_S = 300.0
SPAWN_RETRY_S = 120.0
SERVICES = ("ollama", "omniroute")


@dataclass(frozen=True)
class Action:
    service: str
    kind: str      # start | stop | spawn_failed
    detail: str = ""


def _env_bool(env: Mapping[str, str], key: str, default: bool = True) -> bool:
    valor = str(env.get(key) or "").strip().lower()
    if not valor:
        return default
    return valor not in ("0", "false", "no", "off")


def idle_seconds(env: Mapping[str, str]) -> float:
    try:
        return max(0.0, float(env.get("GATEKEEPER_LOCAL_SERVICE_IDLE_S") or DEFAULT_IDLE_S))
    except (TypeError, ValueError):
        return DEFAULT_IDLE_S


def managed_services(env: Mapping[str, str]) -> List[str]:
    from .providers import configured_chain
    cadeia = configured_chain(env)
    return [s for s in SERVICES
            if s in cadeia and _env_bool(env, f"GATEKEEPER_{s.upper()}_MANAGE")]


def has_demand(sessions, *, governor_paused: bool,
               session_paused: Callable[[str], bool]) -> bool:
    """Alguma sessão viva que não esteja pausada, com o governor liberando execução."""
    if governor_paused:
        return False
    return any(not session_paused(getattr(s, "session_id", "")) for s in sessions)


def reconcile(env: Mapping[str, str], *, demand: bool, state: dict, now: float,
              healthy: Callable[[str], bool], start: Callable[[str], Optional[dict]],
              stop: Callable[[str, dict], bool],
              confirm: Callable[[str, dict], bool] = lambda s, m: True,
              alive: Callable[[dict], bool] = lambda m: True) -> tuple:
    """Devolve `(novo_estado, ações)`. Não toca em nada além do que `start`/`stop` fazem.

    Revisão: a marca `startedBySuite` só nasce depois de `confirm` (saúde + pid vivo) e morre
    quando o pid gravado não está mais vivo — senão um serviço de outro dono que subisse depois
    seria parado como se fosse da suíte.
    """
    novo = {k: dict(v) for k, v in (state or {}).items() if isinstance(v, dict)}
    acoes: List[Action] = []
    geridos = set(managed_services(env))
    ocioso_s = idle_seconds(env)
    for servico in SERVICES:
        marca = novo.get(servico, {})
        if marca.get("startedBySuite") and not alive(marca):
            marca = {k: v for k, v in marca.items() if k == "lastSpawnAt"}
        nosso = bool(marca.get("startedBySuite"))
        if demand and servico in geridos:
            marca.pop("idleSince", None)
            if not healthy(servico):
                ultima = float(marca.get("lastSpawnAt") or 0.0)
                if now - ultima >= SPAWN_RETRY_S:
                    iniciado = start(servico)
                    marca["lastSpawnAt"] = now
                    if iniciado is None:
                        acoes.append(Action(servico, "spawn_failed"))
                    elif not confirm(servico, iniciado):
                        # Subiu e nao ficou saudavel (porta ocupada por outro, falha de boot):
                        # derruba o que ESTA chamada criou e nao grava marca nenhuma.
                        stop(servico, iniciado)
                        acoes.append(Action(servico, "spawn_failed", "sem saude apos iniciar"))
                    else:
                        marca.update(startedBySuite=True, **iniciado)
                        acoes.append(Action(servico, "start", f"pid {iniciado.get('pid')}"))
            novo[servico] = marca
            continue
        if not nosso:
            novo.pop(servico, None)
            continue
        desde = float(marca.get("idleSince") or now)
        marca["idleSince"] = desde
        if now - desde >= ocioso_s:
            if alive(marca):
                stop(servico, marca)
            acoes.append(Action(servico, "stop", f"ocioso ha {int(now - desde)}s"))
            novo.pop(servico, None)
        else:
            novo[servico] = marca
    return novo, acoes


# ─── sondas, partida e parada reais ────────────────────────────────────────────

def _ollama_base(env: Mapping[str, str]) -> str:
    url = str(env.get("GATEKEEPER_OLLAMA_URL") or "http://localhost:11434/api/chat")
    partes = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((partes.scheme or "http", partes.netloc or "localhost:11434",
                                    "", "", ""))


def _omniroute_base(env: Mapping[str, str]) -> str:
    url = str(env.get("GATEKEEPER_OMNIROUTE_URL") or "http://localhost:20128/v1").rstrip("/")
    return url[:-3] if url.endswith("/v1") else url


def service_address(service: str, env: Mapping[str, str]) -> tuple:
    base = _ollama_base(env) if service == "ollama" else _omniroute_base(env)
    partes = urllib.parse.urlsplit(base)
    return (partes.hostname or "localhost", partes.port or (11434 if service == "ollama" else 20128))


def port_open(service: str, env: Mapping[str, str], *, timeout: float = 1.0) -> bool:
    """De pe = a porta aceita conexao (gate ao vivo 2026-11-03). A sonda HTTP de 1,5s dava por
    morto um OmniRoute so lento, e a suite subia outro a cada ~2,5 min."""
    import socket
    try:
        with socket.create_connection(service_address(service, env), timeout=timeout):
            return True
    except OSError:
        return False


def _ollama_exe() -> Optional[str]:
    achado = shutil.which("ollama")
    if achado:
        return achado
    local = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
    return local if os.path.isfile(local) else None


def _detached_kwargs() -> dict:
    kwargs: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        # Sem DETACHED_PROCESS (dono, 2026-11-04): ele anula o CREATE_NO_WINDOW, e cada filho de
        # console (node, runner do ollama) abria um terminal visivel. Console oculto herdado,
        # grupo proprio para nao receber o Ctrl+C de quem iniciou.
        kwargs["creationflags"] = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | NEW_PROCESS_GROUP
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = 0  # SW_HIDE
        kwargs["startupinfo"] = info
    else:
        kwargs["start_new_session"] = True
    return kwargs


def _proc_start(pid: int) -> str:
    """Instante de criacao do processo (Windows), para conferir depois que o pid ainda e o nosso."""
    try:
        from .session_registry import _windows_creation_filetime
        criado = _windows_creation_filetime(pid) if os.name == "nt" else None
        return str(criado) if criado else ""
    except Exception:
        return ""


def marker_alive(marker: dict) -> bool:
    """Pid gravado vivo E com o mesmo instante de criacao (pid reaproveitado nao conta)."""
    try:
        from .session_registry import pid_alive
        return pid_alive(int(marker.get("pid") or 0), marker.get("procStart") or None)
    except Exception:
        return False


def _omniroute_command(env: Mapping[str, str]) -> Optional[list]:
    """`node <npm>/node_modules/omniroute/bin/omniroute.mjs serve ...`, sem o `omniroute.cmd`:
    o shim abre um cmd.exe a mais. Sem o .mjs ao lado do shim, usa o shim mesmo."""
    shim = shutil.which("omniroute")
    if not shim:
        return None
    porta = urllib.parse.urlsplit(_omniroute_base(env)).port or 20128
    args = ["serve", "--port", str(porta), "--no-open"]
    mjs = os.path.join(os.path.dirname(shim), "node_modules", "omniroute", "bin", "omniroute.mjs")
    node = shutil.which("node")
    if node and os.path.isfile(mjs):
        return [node, mjs] + args
    return [shim] + args


def start_service(service: str, env: Mapping[str, str]) -> Optional[dict]:
    if service == "ollama":
        exe = _ollama_exe()
        comando = [exe, "serve"] if exe else None
    else:
        # Sem `--daemon` (revisao): a arvore fica sob o pid gravado, e parar e matar ESSA arvore,
        # nunca `omniroute stop`, que derrubaria tambem o OmniRoute da tarefa agendada.
        comando = _omniroute_command(env)
    if not comando:
        return None
    try:
        pid = subprocess.Popen(comando, **_detached_kwargs()).pid
    except OSError:
        return None
    return {"pid": pid, "procStart": _proc_start(pid)}


def confirm_started(service: str, marker: dict, env: Mapping[str, str], *,
                    timeout_s: float = 20.0, sleep=time.sleep) -> bool:
    """Porta aberta E o nosso processo ainda vivo alguns segundos depois. So e chamado com a
    porta fechada antes da partida, entao quem abriu a porta foi o nosso."""
    prazo = time.monotonic() + timeout_s
    while time.monotonic() < prazo:
        if not marker_alive(marker):
            return False
        if port_open(service, env):
            sleep(3.0)  # quem perde a disputa pela porta sai logo
            return marker_alive(marker)
        sleep(0.5)
    return False


def stop_service(service: str, marker: dict) -> bool:
    """Mata so a arvore do pid gravado, e so se ele ainda e o mesmo processo (pid + criacao)."""
    try:
        pid = int(marker.get("pid") or 0)
        if pid <= 0 or not marker_alive(marker):
            return False
        if os.name == "nt":
            from suite_core.no_window import run_kwargs
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=30, check=False, **run_kwargs())
        else:
            os.kill(pid, 15)
        return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def ensure_local_services(env: Optional[Mapping[str, str]] = None, *, governor_paused: bool,
                          sessions=None, session_paused=None, now: Optional[float] = None,
                          base_dir=None) -> List[Action]:
    """Um ciclo de reconciliação com o mundo real. Devolve as ações tomadas."""
    from .config_registry import effective
    ambiente: Dict[str, str] = dict(env) if env is not None else {}
    if env is None:
        for chave in ("GATEKEEPER_BACKEND_CHAIN", "GATEKEEPER_BACKEND", "GATEKEEPER_BACKEND_DISABLED",
                      "GATEKEEPER_OLLAMA_URL", "GATEKEEPER_OMNIROUTE_URL",
                      "GATEKEEPER_OLLAMA_MANAGE", "GATEKEEPER_OMNIROUTE_MANAGE",
                      "GATEKEEPER_LOCAL_SERVICE_IDLE_S"):
            try:
                ambiente[chave] = str(effective(chave)[0] or "")
            except Exception:
                ambiente[chave] = os.environ.get(chave, "")
    if not managed_services(ambiente) and not load_json(_state_path(base_dir), {}):
        return []
    if sessions is None:
        from .session_registry import live_sessions
        sessions = live_sessions()
    if session_paused is None:
        from .miniapp.session_pause import is_paused as session_paused
    demanda = has_demand(sessions, governor_paused=governor_paused, session_paused=session_paused)
    estado = load_json(_state_path(base_dir), {})
    novo, acoes = reconcile(
        ambiente, demand=demanda, state=estado if isinstance(estado, dict) else {},
        now=time.time() if now is None else now,
        healthy=lambda s: port_open(s, ambiente),
        start=lambda s: start_service(s, ambiente),
        stop=stop_service,
        confirm=lambda s, m: confirm_started(s, m, ambiente),
        alive=marker_alive)
    if novo != estado:
        atomic_write_json(_state_path(base_dir), novo)
    return acoes


def _state_path(base_dir=None):
    return (base_dir or suite_dir()) / STATE_FILE
