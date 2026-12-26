"""Rota `overview` da tela Status: esta tudo saudavel, e por que?

Cada bloco e lido em separado e leva `ok`. O que nao puder ser lido sai como
`{"ok": false, "code": ...}`, nunca como zero. Nenhum caminho de pasta sai daqui.
"""
from __future__ import annotations

import math
import os
import re
import threading
import time
from typing import Callable, Dict, Optional, Tuple

from ..datetime_format import parse
from .api_server import ROUTE_PREFIX
from .fingerprint import digest, dir_marks, file_mark, live, live_marks
from .fingerprint import reset_cache as _reset_marcas
from .telemetry_window import DECISIONS, TelemetryWindow

ROUTE_OVERVIEW = ROUTE_PREFIX + "overview"
ROUTE_DIAGNOSTICS = ROUTE_PREFIX + "diagnostics"
CACHE_S = 10.0
DIAGNOSTICS_CACHE_S = 60.0
SOON_MIN = 30.0
_PROBLEMAS = ("suite_off", "hook_missing", "telegram_down", "llm_all_open")

_now = time.time
_LOCK = threading.RLock()
_CACHE: dict = {}
_JANELAS: Dict[str, TelemetryWindow] = {}


class _SemDado(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def reset_cache() -> None:
    with _LOCK:
        _CACHE.clear()
        _JANELAS.clear()
    _reset_marcas()


def _bloco(ler: Callable[[], dict]) -> dict:
    try:
        return {"ok": True, **ler()}
    except _SemDado as erro:
        return {"ok": False, "code": erro.code}
    except Exception:
        return {"ok": False, "code": "unreadable"}


def _numero(valor) -> Optional[float]:
    """Infinity e NaN nao existem em JSON; bool nao e numero."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return None
    return float(valor)


def _epoch(valor) -> Optional[float]:
    quando = parse(valor)
    return quando.timestamp() if quando else None


def _env() -> dict:
    from .routes_read import _settings_env
    return {**os.environ, **_settings_env()}


# ── conexoes ─────────────────────────────────────────────────────────────────
def _telegram(env: dict) -> dict:
    from ..remote.broker_process import broker_status
    from ..remote.mode import needs_broker, remote_enabled
    if not remote_enabled(env):
        return {"status": "off", "code": "remote_off"}
    if not (env.get("GATEKEEPER_REMOTE_TOKEN") and env.get("GATEKEEPER_REMOTE_CHAT_ID")):
        return {"status": "down", "code": "no_credentials"}
    if not needs_broker(env=env):
        return {"status": "unchecked", "code": "direct"}
    saude = broker_status()
    if saude["healthy"]:
        return {"status": "ok", "code": "broker"}
    return {"status": "down", "code": "broker_held" if saude["held_until"] else "broker_down"}


def _publico() -> dict:
    """Quem le isto ja passou pela API e pelo tunel; o que falta saber e se os botoes do chat abrem."""
    from . import health_probe
    sinal = health_probe.read_status()
    if not sinal:
        return {"status": "unchecked", "code": "no_heartbeat"}
    if not sinal.get("public_url"):
        return {"status": "down", "code": "no_public_url"}
    if health_probe.is_available():
        return {"status": "ok", "code": "reachable"}
    return {"status": "down", "code": "heartbeat_old"}


def _governor() -> dict:
    from governor.config import governor_enabled, load_config
    from governor.monitor import monitor_is_stale
    from governor.state_store import GlobalPauseStateStore
    if not governor_enabled():
        return {"status": "off", "code": "governor_off"}
    cfg = load_config()
    if monitor_is_stale(GlobalPauseStateStore(cfg).read(), cfg):
        return {"status": "down", "code": "monitor_down"}
    return {"status": "ok", "code": "monitor_alive"}


def _guardiao() -> dict:
    from .. import observability
    from ..kill_switch import suite_disabled
    from ..paths import load_json, settings_path
    if suite_disabled():
        return {"status": "off", "code": "suite_off"}
    dados = load_json(settings_path(), {})
    registrado = observability._hook_registered(dados if isinstance(dados, dict) else {},
                                                "PreToolUse", "gatekeeper.py")
    return {"status": "ok", "code": "hook_ok"} if registrado else {"status": "down", "code": "hook_missing"}


def _connections() -> dict:
    env = _env()

    def item(ler: Callable[[], dict]) -> dict:
        try:
            return ler()
        except Exception:
            return {"status": "unknown", "code": "unreadable"}
    return {"items": {"gatekeeper": item(_guardiao), "telegram": item(lambda: _telegram(env)),
                      "tunnel": item(_publico), "governor": item(_governor)}}


# ── uso ──────────────────────────────────────────────────────────────────────
def _previsao(uso: float, limite: Optional[float], ritmo: Optional[float],
              reset_min: Optional[float]) -> Tuple[str, Optional[float]]:
    if limite is None:
        return "unknown", None
    if uso >= limite:
        return "over", 0.0
    if ritmo is None:
        return "unknown", None
    if ritmo <= 0:
        return "steady", None
    minutos = round((limite - uso) / ritmo, 1)
    if reset_min is not None and minutos >= reset_min:
        return "resets_first", minutos
    return "hits", minutos


def _janela(dados, limite: Optional[float], agora: float, velho: bool) -> Optional[dict]:
    uso = _numero(dados.get("utilization")) if isinstance(dados, dict) else None
    if uso is None:
        return None
    reset = _epoch(dados.get("resetsAt"))
    teto = _numero(dados.get("threshold"))
    teto = limite if teto is None else teto
    base = {"threshold": teto, "resetsAt": dados.get("resetsAt") if reset is not None else None}
    if reset is not None and reset <= agora:
        return {**base, "utilization": None, "forecast": "expired", "minutesToThreshold": None}
    previsao, minutos = _previsao(uso, teto, None if velho else _numero(dados.get("burnRatePerMin")),
                                  None if reset is None else (reset - agora) / 60.0)
    return {**base, "utilization": uso, "forecast": previsao, "minutesToThreshold": minutos}


def _usage(agora: float) -> dict:
    from governor.config import governor_enabled, load_config
    from governor.monitor import monitor_is_stale
    from governor.state_store import GlobalPauseStateStore
    if not governor_enabled():
        return {"enabled": False}
    cfg = load_config()
    estado = GlobalPauseStateStore(cfg).read()
    if not isinstance(estado.windows, dict) or not estado.windows:
        raise _SemDado("no_data")
    limites = dict(cfg.window_thresholds)
    velho = monitor_is_stale(estado, cfg)
    janelas = {saida: _janela(estado.windows.get(nome), _numero(limites.get(nome)), agora, velho)
               for saida, nome in (("fiveHour", "five_hour"), ("sevenDay", "seven_day"))}
    return {"enabled": True, "paused": bool(estado.is_paused()), "stale": velho, "windows": janelas}


# ── decisoes e LLM ───────────────────────────────────────────────────────────
def _telemetria(agora: float) -> dict:
    from ..telemetry import telemetry_path
    caminho = str(telemetry_path())
    janela = _JANELAS.setdefault(caminho, TelemetryWindow(caminho))
    foto = janela.snapshot(agora)
    if foto is None:
        raise _SemDado("no_data")
    return foto


def _decisions(foto: dict) -> dict:
    return {"hours": foto["hours"], "complete": foto["complete"], "corrupt": foto["corrupt"],
            "totals": {d: sum(h[d] for h in foto["hours"]) for d in DECISIONS}}


def _llm(agora: float, latencia: Optional[dict]) -> dict:
    from ..backend_health import BackendCircuitStore
    from ..config_registry import SETTINGS
    from ..providers import configured_chain
    env = _env()
    # Sem escolha gravada vale o padrao do registro, o mesmo que a decisao usa.
    env = {**env, "GATEKEEPER_BACKEND": env.get("GATEKEEPER_BACKEND") or SETTINGS["GATEKEEPER_BACKEND"].default}
    circuitos = BackendCircuitStore().read()
    itens = []
    for nome in configured_chain(env):
        circuito = circuitos.get(nome, {})
        aberto = (_numero(circuito.get("openUntil")) or 0.0) - agora
        medido = (latencia or {}).get(nome, {})
        itens.append({"name": nome, "failures": int(_numero(circuito.get("failures")) or 0),
                      "openForS": max(0, math.ceil(aberto)),
                      "lastSuccessAt": _numero(circuito.get("lastSuccessAt")),
                      "lastFailureAt": _numero(circuito.get("lastFailureAt")),
                      "samples": medido.get("samples"), "avgMs": medido.get("avgMs"),
                      "maxMs": medido.get("maxMs")})
    return {"backends": itens, "latencyRead": latencia is not None}


# ── sessoes ──────────────────────────────────────────────────────────────────
def _pasta(cwd: str) -> str:
    return re.split(r"[\\/]", str(cwd or "").rstrip("\\/"))[-1]


def _sessions() -> dict:
    from ..run_manifest import ManifestStore
    from .routes import _atividade, _pendentes_por_sessao
    pendentes = _pendentes_por_sessao()
    loja = ManifestStore()
    itens = []
    for viva in live():
        manifesto = loja.load(viva.session_id)
        itens.append({"sessionId": viva.session_id, "title": viva.name or _pasta(viva.cwd),
                      "activity": _atividade(viva, pendentes),
                      "phases": None if manifesto is None else [
                          {"id": f.id, "title": f.title, "status": f.status} for f in manifesto.phases]})
    return {"items": itens}


# ── veredito ─────────────────────────────────────────────────────────────────
def _motivos_uso(uso: dict) -> list:
    if not uso.get("ok") or not uso.get("enabled"):
        return []
    motivos = ["paused"] if uso["paused"] else []
    for janela in filter(None, uso["windows"].values()):
        if janela["forecast"] == "over":
            motivos.append("usage_over")
        elif janela["forecast"] == "hits" and janela["minutesToThreshold"] <= SOON_MIN:
            motivos.append("usage_soon")
    return motivos


def _motivos_llm(llm: dict) -> list:
    if not llm.get("ok"):
        return []
    if not llm["backends"]:
        return ["llm_none"]
    abertos = [b for b in llm["backends"] if b["openForS"] > 0]
    if not abertos:
        return []
    return ["llm_all_open" if len(abertos) == len(llm["backends"]) else "llm_open"]


def _veredito(corpo: dict) -> dict:
    conexoes = corpo["connections"].get("items", {})
    motivos = []
    for nome, item in conexoes.items():
        if item["status"] == "unknown":
            motivos.append("unreadable")
        elif item["status"] in ("down", "off"):
            motivos.append("telegram_down" if nome == "telegram" and item["status"] == "down" else item["code"])
    motivos += _motivos_uso(corpo["usage"]) + _motivos_llm(corpo["llm"])
    if any(b.get("code") == "unreadable" for b in corpo.values()):
        motivos.append("unreadable")
    unicos = sorted(dict.fromkeys(motivos), key=lambda m: m not in _PROBLEMAS)
    nivel = "ok" if not unicos else "problem" if unicos[0] in _PROBLEMAS else "attention"
    return {"level": nivel, "reasons": unicos}


def _montar(agora: float) -> dict:
    lida: dict = {}

    def decisoes() -> dict:
        lida["foto"] = _telemetria(agora)
        return _decisions(lida["foto"])
    corpo = {"connections": _bloco(_connections), "usage": _bloco(lambda: _usage(agora)),
             "decisions": _bloco(decisoes)}
    latencia = lida["foto"]["latency"] if "foto" in lida else None
    corpo["llm"] = _bloco(lambda: _llm(agora, latencia))
    corpo["sessions"] = _bloco(_sessions)
    return {**corpo, "verdict": _veredito(corpo)}


def version() -> str:
    """Muda com qualquer entrada da tela e uma vez por minuto (as previsoes andam com o relogio)."""
    from governor.config import load_config
    from ..paths import config_base_dir, settings_path, suite_dir
    from ..remote.broker_server import PORT_FILE
    from ..run_manifest import runs_dir
    from .decision_inbox import cards_dir
    from .health_probe import STATUS_FILE
    base = suite_dir()
    arquivos = (settings_path(), base / "secrets.json", base / "telemetry.jsonl", base / PORT_FILE,
                base / STATUS_FILE, config_base_dir() / "gatekeeper_cb.json", load_config().state_file_path)
    return digest([file_mark(a) for a in arquivos], live_marks(), dir_marks(runs_dir()),
                  dir_marks(cards_dir()), int(_now() // 60))


def overview_handler(verified, corpo: dict) -> Tuple[int, dict]:
    versao = version()
    agora = _now()
    with _LOCK:
        guardado = _CACHE.get("overview")
        if guardado is None or guardado[0] != versao or not 0 <= agora - guardado[1] < CACHE_S:
            guardado = (versao, agora, _montar(agora))
            _CACHE["overview"] = guardado
    return 200, {"ok": True, "generatedAt": guardado[1], **guardado[2]}


# ── diagnostico ──────────────────────────────────────────────────────────────
_CAMINHO = re.compile(r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]|~[\\/]|\\\\|(?<![\w/:.])/(?=[\w.~-]+/))[^\s\"'`,;()]*")


def _sem_caminho(texto) -> str:
    """So o ultimo nome de cada caminho; as pastas do dono (com espaco ou nao) somem antes."""
    from ..paths import config_base_dir
    from ..redaction import redact_value
    limpo = str(texto or "")
    for pasta in sorted({str(config_base_dir()), os.path.expanduser("~")}, key=len, reverse=True):
        limpo = limpo.replace(pasta, "~").replace(pasta.replace("\\", "/"), "~")
    return redact_value(_CAMINHO.sub(lambda m: "…/" + _pasta(m.group(0)), limpo))[:300]


def diagnostics_handler(verified, corpo: dict) -> Tuple[int, dict]:
    from ..health import build_health_report
    agora = _now()
    with _LOCK:
        guardado = _CACHE.get("diagnostics")
        if guardado is None or not 0 <= agora - guardado[0] < DIAGNOSTICS_CACHE_S:
            relatorio = build_health_report()
            itens = [{"key": i.key, "status": i.status, "summary": _sem_caminho(i.summary),
                      "remediation": _sem_caminho(i.remediation)} for i in relatorio.items]
            guardado = (agora, {"overall": relatorio.overall, "items": itens})
            _CACHE["diagnostics"] = guardado
    return 200, {"ok": True, **guardado[1]}


def register(servidor) -> None:
    servidor.add_route("GET", ROUTE_OVERVIEW, overview_handler)
    servidor.add_route("GET", ROUTE_DIAGNOSTICS, diagnostics_handler)
