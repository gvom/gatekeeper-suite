"""Centralized Governor configuration sourced from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from suite_core.secrets import load_secrets_into_environ
    load_secrets_into_environ()
except Exception:
    pass

from suite_core.paths import config_base_dir as _shared_config_base_dir


def config_base_dir() -> str:
    return str(_shared_config_base_dir())


def _governor_dir() -> str:
    return os.path.join(config_base_dir(), "governor")


def governor_enabled() -> bool:
    """`GOVERNOR_ENABLED` do settings.json do dono, lida a cada chamada. O ambiente nao conta: ele e
    uma copia do inicio da sessao, e um settings de projeto pode injeta-lo. Na duvida, ligado."""
    try:
        from suite_core.paths import load_json, settings_path
        dados = load_json(settings_path(), {})
        bloco = dados.get("env") if isinstance(dados, dict) else None
        valor = bloco.get("GOVERNOR_ENABLED") if isinstance(bloco, dict) else None
    except Exception:
        valor = None
    return str("true" if valor is None else valor).strip().lower() not in ("false", "0", "no", "off")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(float(raw))
    except (ValueError, TypeError):
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(raw)
    except (ValueError, TypeError):
        return default


def _env_path(name: str, default_filename: str) -> str:
    raw = os.getenv(name)
    if raw and str(raw).strip():
        return os.path.abspath(os.path.expanduser(raw))
    return os.path.join(_governor_dir(), default_filename)


@dataclass(frozen=True)
class GovernorConfig:
    monitoring_interval_ms: int
    safety_margin_ms: int
    maximum_usage_percentage: float
    minimum_available_percentage_to_resume: float
    burn_rate_window_ms: int
    minimum_samples_for_prediction: int
    maximum_estimated_usage_per_in_flight_request: float
    hook_wait_timeout_ms: int
    reset_check_interval_ms: int
    reset_min_utilization_drop: float
    reset_min_advance_ms: int
    pause_min_dwell_ms: int
    resume_horizon_factor: float
    usage_hysteresis: float
    window_thresholds: "tuple[tuple[str, float], ...]"
    heartbeat_interval_ms: int
    inflight_dir_path: str
    inflight_ttl_ms: int
    metrics_cache_ttl_ms: int
    metrics_http_timeout_ms: int
    metrics_failopen_after_ms: int
    state_file_path: str
    checkpoint_path: str
    lock_file_path: str
    log_file_path: str
    state_change_notification_mode: str


def load_config() -> GovernorConfig:
    return GovernorConfig(
        monitoring_interval_ms=max(1_000, _env_int("GOVERNOR_MONITORING_INTERVAL_MS", 30_000)),
        safety_margin_ms=max(0, _env_int("GOVERNOR_SAFETY_MARGIN_MS", 120_000)),
        maximum_usage_percentage=min(100.0, max(1.0, _env_float("GOVERNOR_MAXIMUM_USAGE_PERCENTAGE", 95.0))),
        minimum_available_percentage_to_resume=min(100.0, max(0.0, _env_float("GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME", 50.0))),
        burn_rate_window_ms=max(60_000, _env_int("GOVERNOR_BURN_RATE_WINDOW_MS", 600_000)),
        minimum_samples_for_prediction=max(2, _env_int("GOVERNOR_MINIMUM_SAMPLES_FOR_PREDICTION", 3)),
        maximum_estimated_usage_per_in_flight_request=max(0.0, _env_float("GOVERNOR_MAX_ESTIMATED_USAGE_PER_IN_FLIGHT_REQUEST", 1.0)),
        hook_wait_timeout_ms=max(1_000, _env_int("GOVERNOR_HOOK_WAIT_TIMEOUT_MS", 21_000_000)),
        reset_check_interval_ms=max(250, _env_int("GOVERNOR_RESET_CHECK_INTERVAL_MS", 15_000)),
        reset_min_utilization_drop=max(0.0, _env_float("GOVERNOR_RESET_MIN_UTILIZATION_DROP", 20.0)),
        # `resets_at` chega com microssegundos que oscilam entre polls consecutivos: medido
        # +0,424s e -0,585s com o instante do reset inalterado. Um piso separa esse ruido de
        # um giro real de janela, que move o instante em horas.
        reset_min_advance_ms=max(0, _env_int("GOVERNOR_RESET_MIN_ADVANCE_MS", 60_000)),
        # Histerese. Retomar pelo mesmo criterio que pausou faz o sistema oscilar em torno do
        # limiar: pausa, a taxa cai, retoma, a taxa sobe, pausa. Sair exige condicao mais
        # exigente que entrar, mais um tempo minimo de permanencia.
        pause_min_dwell_ms=max(0, _env_int("GOVERNOR_PAUSE_MIN_DWELL_MS", 120_000)),
        resume_horizon_factor=max(1.0, _env_float("GOVERNOR_RESUME_HORIZON_FACTOR", 3.0)),
        usage_hysteresis=max(0.0, _env_float("GOVERNOR_USAGE_HYSTERESIS", 5.0)),
        # Tetos por janela. `five_hour` e a que produz "You've hit your session limit", entao
        # tem folga maior; `seven_day` custa dias para resetar, e um teto muito baixo ali
        # bloqueia por tempo demais. Uma janela desconhecida cai no teto geral, nunca em
        # nenhum teto.
        window_thresholds=(
            ("five_hour", min(100.0, max(1.0, _env_float("GOVERNOR_MAX_USAGE_FIVE_HOUR", 92.0)))),
            ("seven_day", min(100.0, max(1.0, _env_float("GOVERNOR_MAX_USAGE_SEVEN_DAY", 97.0)))),
        ),
        heartbeat_interval_ms=max(0, _env_int("GOVERNOR_HEARTBEAT_INTERVAL_MS", 900_000)),
        inflight_dir_path=_env_path("GOVERNOR_INFLIGHT_DIR_PATH", "inflight"),
        inflight_ttl_ms=max(1_000, _env_int("GOVERNOR_INFLIGHT_TTL_MS", 300_000)),
        metrics_cache_ttl_ms=max(0, _env_int("GOVERNOR_METRICS_CACHE_TTL_MS", 15_000)),
        metrics_http_timeout_ms=max(1_000, _env_int("GOVERNOR_METRICS_HTTP_TIMEOUT_MS", 12_000)),
        metrics_failopen_after_ms=max(0, _env_int("GOVERNOR_METRICS_FAILOPEN_AFTER_MS", 1_800_000)),
        state_file_path=_env_path("GOVERNOR_STATE_FILE_PATH", "state.json"),
        checkpoint_path=_env_path("GOVERNOR_CHECKPOINT_PATH", "checkpoint.json"),
        lock_file_path=_env_path("GOVERNOR_LOCK_FILE_PATH", "monitor.lock"),
        log_file_path=_env_path("GOVERNOR_LOG_FILE_PATH", "governor.log"),
        state_change_notification_mode=os.getenv("GOVERNOR_STATE_CHANGE_NOTIFICATION_MODE", "polling"),
    )


def ensure_governor_dir() -> str:
    directory = _governor_dir()
    os.makedirs(directory, exist_ok=True)
    return directory
