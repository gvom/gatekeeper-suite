"""Detached usage monitor with persisted pause window and safe missing-data handling."""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import re
import time
from datetime import datetime, timezone
from dataclasses import replace
from typing import Dict, Optional

from suite_core.locks import just_created as _just_created, pid_alive as _pid_alive, pid_reused as _pid_reused
from suite_core.i18n import tr
from suite_core.support import rotate_log
from .burn_rate import UsageBurnRateCalculator, UsageLimitPredictor
from .config import GovernorConfig, ensure_governor_dir, governor_enabled, load_config
from .decision import PauseDecisionEngine
from .inflight import InflightTracker
from .metrics import (MetricsUnavailable, UsageMetricsProvider, UsageSnapshot,
                      UsageWindow, backoff_seconds)
from .recovery import SessionRecoveryManager
from .remote import RemoteInteractionBridge, combined_notifier
from .reset_detector import ResetDetector
from .state_store import GlobalPauseStateStore

try:
    from suite_core.telemetry import record_event
except Exception:
    def record_event(*_args, **_kwargs):
        return None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


_PACKAGE_VERSION: Optional[str] = None


def package_version() -> str:
    """Content hash of the installed ``governor`` package.

    The daemon behind the incident had been running for five days with its modules loaded at
    start, and `spawn_detached` refuses to replace a live instance, so a fix on disk stayed
    inert. Stamping this into the state lets any process notice the mismatch.
    """
    global _PACKAGE_VERSION
    if _PACKAGE_VERSION is None:
        import hashlib
        digest = hashlib.sha256()
        governor_dir = os.path.dirname(os.path.abspath(__file__))
        # `suite_core` entra no hash junto com `governor`. O incidente de cinco dias foi um daemon
        # rodando codigo velho enquanto a correcao estava no disco, e o `needs_restart` nasceu para
        # pegar isso — mas cobria metade da superficie: o daemon usa `telemetry`, `locks`,
        # `notifications` e `paths` de `suite_core`, e uma correcao ali ficaria inerte pelo mesmo
        # motivo, so em outro diretorio.
        for directory in (governor_dir,
                          os.path.join(os.path.dirname(governor_dir), "suite_core")):
            if not os.path.isdir(directory):
                continue
            rotulo = os.path.basename(directory)
            for name in sorted(os.listdir(directory)):
                if not name.endswith(".py"):
                    continue
                try:
                    with open(os.path.join(directory, name), "rb") as handle:
                        digest.update(f"{rotulo}/{name}".encode("utf-8"))
                        digest.update(handle.read())
                except OSError:
                    continue
        _PACKAGE_VERSION = digest.hexdigest()[:12]
    return _PACKAGE_VERSION


def monitor_is_stale(state, config: GovernorConfig) -> bool:
    """True when no live monitor has stamped the state recently enough.

    A state with no stamp at all counts as stale: that is exactly the daemon that produced
    the incident, running from before the field existed.
    """
    stamped = _parse_iso(getattr(state, "monitor_heartbeat_at", None))
    if stamped is None:
        return True
    if stamped.tzinfo is None:
        stamped = stamped.replace(tzinfo=timezone.utc)
    allowance = max(3.0 * config.monitoring_interval_ms / 1000.0, 120.0)
    return (datetime.now(timezone.utc) - stamped).total_seconds() > allowance


def _log(config: GovernorConfig, message: str) -> None:
    try:
        rotate_log(config.log_file_path)
        os.makedirs(os.path.dirname(config.log_file_path), exist_ok=True)
        with open(config.log_file_path, "a", encoding="utf-8") as handle:
            handle.write(f"{_now_iso()} [monitor pid={os.getpid()}] {message}\n")
    except Exception:
        pass


class SingleInstanceLock:
    def __init__(self, path: str):
        self._path = path
        self._acquired = False

    def existing_pid(self) -> Optional[int]:
        try:
            with open(self._path, encoding="utf-8") as handle:
                return int(handle.read().strip())
        except (OSError, ValueError):
            return None

    def is_another_instance_running(self) -> bool:
        pid = self.existing_pid()
        return (pid is not None and pid != os.getpid() and _pid_alive(pid)
                and not _pid_reused(pid, self._path))

    def _held(self) -> bool:
        return self.is_another_instance_running() or (
            self.existing_pid() is None and _just_created(self._path))

    def acquire(self) -> bool:
        # O_CREAT|O_EXCL torna a criacao atomica: o antigo "checa depois escreve" deixava uma
        # janela onde varios spawns concorrentes (ex.: restarts disparados em sequencia rapida)
        # passavam pelo check achando que ninguem detinha o lock e todos escreviam por cima,
        # produzindo multiplos daemons vivos ao mesmo tempo.
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        try:
            fd = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            from suite_core.locks import take_over
            return not self._held() and take_over(self._path, lambda: not self._held()) and self.acquire()
        try:
            os.write(fd, str(os.getpid()).encode("utf-8"))
        finally:
            os.close(fd)
        self._acquired = True
        return True

    def release(self) -> None:
        if self._acquired and self.existing_pid() == os.getpid():
            try:
                os.unlink(self._path)
            except OSError:
                pass
        self._acquired = False


RATE_LIMIT_MEMORY_S = 600.0
# Uma tentativa pode levar isto: renovacao do token (120 s) mais a consulta.
ATTEMPT_MAX_S = 180.0
WAKE_RETRY_S = 10.0
MIN_BLIND_FAILURES = 3


class Monitor:
    def __init__(self, config: Optional[GovernorConfig] = None, provider: Optional[UsageMetricsProvider] = None, store: Optional[GlobalPauseStateStore] = None, burn: Optional[UsageBurnRateCalculator] = None, predictor: Optional[UsageLimitPredictor] = None, engine: Optional[PauseDecisionEngine] = None, recovery: Optional[SessionRecoveryManager] = None, remote: Optional[RemoteInteractionBridge] = None, inflight: Optional[InflightTracker] = None, clock=time.monotonic):
        self._config = config or load_config()
        self._clock = clock
        self._last_heartbeat: Optional[float] = None
        # Cegueira medida em tempo acordado (GATE-20261223-18).
        self._last_attempt = self._clock()
        self._expected_wait_s = max(1.0, self._config.monitoring_interval_ms / 1000.0)
        self._blind_s = 0.0
        self._just_woke = self._login_notified = False
        self._pause_started_at: Optional[float] = None
        self._inflight = inflight or InflightTracker(self._config)
        self._provider = provider or UsageMetricsProvider(self._config)
        self._store = store or GlobalPauseStateStore(self._config)
        self._burn = burn or UsageBurnRateCalculator(self._config, clock=self._clock)
        # Per-window trends. `_burn` stays as the chain-wide calculator for callers and tests
        # that still reach for it.
        self._burns: Dict[str, UsageBurnRateCalculator] = {}
        # Ultima leitura por janela. E o que decide entre segurar e soltar quando a sonda cega.
        self._last_seen_utilizations: Dict[str, float] = {}
        self._metrics_failures = 0
        self._predictor = predictor or UsageLimitPredictor(self._config)
        self._engine = engine or PauseDecisionEngine(self._config)
        self._remote = remote or RemoteInteractionBridge(self._config)
        self._recovery = recovery or SessionRecoveryManager(self._config, notifier=combined_notifier(self._remote))
        self._detectors: Dict[str, ResetDetector] = {}
        self._stop = False

    def _notify(self, text: str, event: str, critical: bool = False) -> None:
        try:
            from .remote import miniapp_notify_row
            teclado = miniapp_notify_row("status")
        except Exception:
            teclado = None
        try:
            self._remote.notify(text, event=event, critical=critical, reply_markup=teclado)
        except TypeError:
            try:
                self._remote.notify(text)
            except Exception:
                pass
        except Exception:
            pass

    @staticmethod
    def _interrupted_tasks(limite: int = 2) -> str:
        """Objetivo das execuções ainda abertas. Vazio quando não há manifesto algum.

        Uma pausa sem contexto obriga você a ir procurar o que foi interrompido. Execução
        fechada não entra: nomeá-la sugeriria que ela voltaria a andar.
        """
        try:
            from suite_core.run_manifest import ManifestStore
            abertas = ManifestStore().open_runs()
        except Exception:
            return ""
        objetivos = [m.goal for m in abertas[:limite] if m.goal]
        if not objetivos:
            return ""
        sufixo = "" if len(abertas) <= limite else f" (+{len(abertas) - limite})"
        return "; ".join(objetivos) + sufixo

    @staticmethod
    def _abandoned_count() -> int:
        """Execuções que estouraram a espera na barreira — estas precisam de replanejamento."""
        try:
            from suite_core.recovery_journal import RecoveryJournal
            return len(RecoveryJournal().list(["abandoned"]))
        except Exception:
            return 0

    @staticmethod
    def _ui_lang() -> str:
        """Idioma da interface. Falha de resolucao cai em `en`, que e o padrao da suite."""
        try:
            from suite_core.i18n import language
            return language()
        except Exception:
            return "en"

    @classmethod
    def _clock_text(cls, iso: Optional[str]) -> str:
        """Instante por extenso, no fuso local de quem le.

        A versao anterior fazia `fromisoformat(iso).strftime("%d/%m %H:%M")` e **nao convertia fuso
        nenhum**: um instante gravado em UTC saia com os numeros de UTC, entao "reset previsto 16:45"
        queria dizer 13:45 para quem esta em GMT-3. Formatar hora errada e pior que nao formatar —
        o ISO cru pelo menos declarava o `+00:00`.
        """
        try:
            from suite_core.datetime_format import humanize
            return humanize(iso, lang=cls._ui_lang())
        except Exception:
            if not iso:
                return tr("desconhecido", "unknown")
            try:
                return datetime.fromisoformat(str(iso)).astimezone().strftime("%d/%m %H:%M")
            except (TypeError, ValueError):
                return str(iso)

    _WINDOW_LABELS = {
        "five_hour": {"pt": "5 horas", "en": "5 hours"},
        "seven_day": {"pt": "7 dias", "en": "7 days"},
    }

    @classmethod
    def _window_label(cls, window: Optional[str]) -> str:
        """Nome humano da janela, no idioma da interface.

        `five_hour`/`seven_day` sao chaves internas do provider, nao texto de
        interface — vazavam cruas na notificacao de pausa/retomada. Janela fora do
        mapa mantem o nome cru: melhor que inventar rotulo.
        """
        if not window:
            return tr("desconhecida", "unknown")
        rotulos = cls._WINDOW_LABELS.get(str(window))
        if not rotulos:
            return str(window)
        return rotulos.get(cls._ui_lang(), rotulos["pt"])

    def _pause_text(self, *, reason: str, window: Optional[str], utilization: float,
                    reset_at: Optional[str]) -> str:
        """Conteúdo da notificação de pausa.

        A abrangência dita a frase sobre subagentes: a barreira está registrada em `PreToolUse`
        com matcher `*`, então ela retém QUALQUER chamada de ferramenta, do agente principal ou
        de um subagente. Isso é fato de instalação, não estimativa.
        """
        linhas = [
            tr("⏸ Governor: pausa preventiva.", "⏸ Governor: preventive pause."),
            tr("Motivo: {motivo}", "Reason: {motivo}",
               motivo=reason or tr("não informado", "not given")),
            tr("Recurso: janela {janela} em {uso:.0f}%", "Resource: {janela} window at {uso:.0f}%",
               janela=self._window_label(window), uso=utilization),
            tr("Reset previsto: {quando}", "Expected reset: {quando}", quando=self._clock_text(reset_at)),
            tr("Abrangência: agente principal e subagentes — a barreira retém qualquer chamada "
               "de ferramenta.",
               "Scope: main agent and subagents — the barrier holds every tool call."),
            tr("Estado preservado: a pausa, o motivo e o reset ficam no estado do governor, e cada "
               "chamada retida ganha o próprio registro de recuperação.",
               "Preserved state: the pause, its reason and the reset stay in the governor state, and "
               "each held call gets its own recovery record."),
        ]
        tarefas = self._interrupted_tasks()
        if tarefas:
            linhas.insert(1, tr("Tarefa interrompida: {t}", "Interrupted task: {t}", t=tarefas))
        linhas.append(tr("Esta pausa não representa conclusão da tarefa.",
                         "This pause does not mean the task is finished."))
        return "\n".join(linhas)

    def _resume_text(self, *, reset_detected: bool, window: Optional[str],
                     utilization: float, released: int, erro: str = "",
                     teto_subiu: bool = False) -> str:
        """Conteúdo da notificação de retomada.

        `released` conta chamadas retidas na barreira, não agentes: a suite não tem como contar
        subagentes, e dizer "N subagentes reativados" seria um número inventado.
        """
        gatilho = (tr("reset da janela confirmado", "window reset confirmed") if reset_detected
                   else tr("teto de uso elevado na configuração", "usage ceiling raised in the settings")
                   if teto_subiu else tr("capacidade disponível novamente", "capacity available again"))
        linhas = [
            tr("▶ Governor: execução retomada.", "▶ Governor: execution resumed."),
            tr("Condição satisfeita: {gatilho} (janela {janela}, uso {uso:.0f}%)",
               "Condition met: {gatilho} ({janela} window, usage {uso:.0f}%)",
               gatilho=gatilho, janela=self._window_label(window), uso=utilization),
            tr("Chamadas retidas liberadas: {n}", "Held calls released: {n}", n=released),
        ]
        tarefas = self._interrupted_tasks()
        if tarefas:
            linhas.append(tr("Tarefa em continuação: {t}", "Task continuing: {t}", t=tarefas))
        abandonadas = self._abandoned_count()
        if abandonadas:
            linhas.append(tr(
                "Precisa replanejamento: {n} chamada(s) desistiram de esperar antes da retomada.",
                "Needs replanning: {n} call(s) gave up waiting before the resume.", n=abandonadas))
        if erro:
            linhas.append(tr("Erro durante a retomada: {e}", "Error while resuming: {e}", e=erro))
        return "\n".join(linhas)

    @staticmethod
    def _reset_previsto_passou(current) -> bool:
        previsto = _parse_iso(getattr(current, "expected_reset_at", None))
        if previsto is None:
            return False
        if previsto.tzinfo is None:
            previsto = previsto.replace(tzinfo=timezone.utc)
        return previsto <= datetime.now(timezone.utc)

    def _detector(self, name: str) -> ResetDetector:
        if name not in self._detectors:
            self._detectors[name] = ResetDetector(self._config)
        return self._detectors[name]

    def _burn_for(self, name: str) -> UsageBurnRateCalculator:
        """One trend per window. A rate computed on `max_utilization()` describes whichever
        window happens to be highest, which is not necessarily the one that is moving: with
        `seven_day` pinned at 99 the series was a flat line while `five_hour` climbed."""
        if name not in self._burns:
            self._burns[name] = UsageBurnRateCalculator(self._config, clock=self._clock)
        return self._burns[name]

    def burn_rates(self) -> Dict[str, Optional[float]]:
        return {name: calc.burn_rate_per_min() for name, calc in self._burns.items()}

    def _sample_windows(self, snapshot: UsageSnapshot) -> tuple:
        """Feeds each window's own calculator and returns (utilizations, minutes)."""
        utilizations: Dict[str, float] = {}
        minutes: Dict[str, Optional[float]] = {}
        for name, window in snapshot.windows.items():
            if window.utilization is None:
                continue
            calculator = self._burn_for(name)
            calculator.add_sample(window.utilization)
            utilizations[name] = window.utilization
            minutes[name] = self._predictor.minutes_to_100(
                window.utilization, calculator.burn_rate_per_min())
        return utilizations, minutes

    def _window_report(self, snapshot: UsageSnapshot, minutes: Dict[str, Optional[float]],
                       inflight_cost: float = 0.0, metrics_age_s: float = 0.0) -> dict:
        margin = self._engine.safety_margin_minutes(metrics_age_s=metrics_age_s)
        return {
            name: {
                "utilization": window.utilization,
                "threshold": self._engine.threshold_for(name),
                "resetsAt": self._reset_at_iso(window),
                "burnRatePerMin": self._burn_for(name).burn_rate_per_min(),
                "minutesTo100": minutes.get(name),
                "marginMinutes": round(margin, 2),
                "inflightCost": round(inflight_cost, 3),
                "metricsAgeS": round(metrics_age_s, 1),
            }
            for name, window in snapshot.windows.items()
        }

    @staticmethod
    def _pressure_window(snapshot: UsageSnapshot) -> Optional[str]:
        valid = [(name, window.utilization) for name, window in snapshot.windows.items() if window.utilization is not None]
        return max(valid, key=lambda item: item[1])[0] if valid else None

    @staticmethod
    def _reset_at_iso(window: Optional[UsageWindow]) -> Optional[str]:
        return window.resets_at.isoformat() if window and isinstance(window.resets_at, datetime) else None

    def next_interval_s(self) -> float:
        """Base cadence, widened while the probe is being refused.

        The counter lives here rather than in the provider: the interval is the monitor's
        decision, and it has to hold for any provider — including a test double that knows
        nothing about backoff.
        """
        base = max(1.0, self._config.monitoring_interval_ms / 1000.0)
        if not self._metrics_failures:
            # Memoria do 429 (GATE-20261013-01): a primeira leitura boa zerava a cadencia e o
            # endpoint voltava a recusar ~6 min depois. Por um tempo apos a recusa, metade do ritmo.
            ultima = getattr(self, "_last_rate_limited_at", None)
            if ultima is not None and self._clock() - ultima < RATE_LIMIT_MEMORY_S:
                self._expected_wait_s = 2.0 * base
                return 2.0 * base
            self._expected_wait_s = base
            return base
        if self._just_woke:
            # A rede costuma voltar segundos depois do computador.
            self._expected_wait_s = min(base, WAKE_RETRY_S)
            return self._expected_wait_s
        retry_after = getattr(self._provider, "_retry_after", None)
        self._expected_wait_s = max(base, backoff_seconds(self._metrics_failures, base=base,
                                                          retry_after=retry_after))
        return self._expected_wait_s

    def _count_blind_time(self) -> None:
        """Soma o tempo ACORDADO sem leitura. Um salto maior que o esperado entre duas tentativas e
        o computador suspenso: dormir nao e ficar cego, e a contagem recomeca."""
        agora = self._clock()
        passou = agora - self._last_attempt
        self._last_attempt = agora
        self._just_woke = passou > 3.0 * self._expected_wait_s + ATTEMPT_MAX_S
        if self._just_woke:
            self._blind_s, self._metrics_failures = 0.0, 0
        else:
            self._blind_s += passou

    def _saw_metrics(self) -> None:
        self._last_attempt = self._clock()
        self._blind_s = 0.0
        self._just_woke = self._login_notified = False

    def _stand_down(self) -> None:
        """Governor desligado pelo dono: nao consulta uso e apaga a pausa que ficou gravada."""
        if self._store.read().pause_recorded():
            self._store.mark_running()
            self._inflight.clear()
            _log(self._config, "RESUME reason=governor_disabled")
        self._store.touch_monitor(package_version(), pid=os.getpid())
        self._saw_metrics()
        self._metrics_failures = 0
        self._last_seen_utilizations = {}
        self._pause_started_at = None

    def blind_pause_after_s(self) -> float:
        """Quanto tempo sem leitura boa conta como cegueira de verdade.

        Um 429 isolado nao e cegueira: o endpoint de uso recusa uma chamada a cada ~6 min, e
        pausar no primeiro deixava a sessao parada a cada ciclo quando a janela estava em 95%
        (GATE-20261013-01). Tres ciclos de monitoramento, com piso de 90s.
        """
        return max(90.0, 3.0 * self._config.monitoring_interval_ms / 1000.0)

    def _known_utilizations(self, state) -> Dict[str, Optional[float]]:
        """Ultima leitura de cada janela; monitor recem-iniciado usa a que ficou gravada."""
        if self._last_seen_utilizations:
            return self._last_seen_utilizations
        gravadas = {n: j for n, j in (state.windows or {}).items() if isinstance(j, dict)}
        return {n: j.get("utilization") for n, j in gravadas.items()
                if isinstance(j.get("utilization"), (int, float))
                and not self._reset_previsto_passou(replace(state, expected_reset_at=j.get("resetsAt")))}

    def _release_blind(self, state) -> bool:
        """Solta uma pausa sem conseguir medir: o reset previsto passou, ou a cegueira durou demais."""
        pressao = state.pressure_window
        outras = [n for n, u in self._known_utilizations(state).items()
                  if n != pressao and u is not None and u >= self._engine.threshold_for(n)]
        if self._reset_previsto_passou(state) and not outras:
            self._store.mark_running()
            motivo, texto = "reset_expected", tr(
                "▶ Governor: execução retomada. O horário previsto do reset já passou; "
                "o uso será conferido assim que a consulta voltar.",
                "▶ Governor: execution resumed. The expected reset time has passed; "
                "usage will be checked as soon as the reading is back.")
        elif (self._config.metrics_failopen_after_ms and self._metrics_failures >= MIN_BLIND_FAILURES
              and self._blind_s * 1000.0 >= self._config.metrics_failopen_after_ms):
            self._store.mark_failed("metrics unavailable beyond explicit fail-open timeout")
            motivo, texto = "metrics_timeout", tr(
                "Governor: pausa liberada após {min} min sem métricas; o uso não pôde ser verificado.",
                "Governor: pause released after {min} min without metrics; usage could not be verified.",
                min=int(self._blind_s // 60))
        else:
            return False
        # A leitura velha nao pode pausar de novo: era ela que fazia pausar e liberar em circulo.
        self._last_seen_utilizations = {}
        self._pause_started_at = None
        _log(self._config, f"RESUME reason={motivo} window={pressao} cego_s={int(self._blind_s)}")
        self._notify(texto, "recovery", critical=True)
        return True

    def _notify_login(self, error: Exception) -> None:
        if self._login_notified or not str(error).startswith(("accessToken missing", "credentials unreadable")):
            return
        self._login_notified = True
        self._notify(tr(
            "Governor: não consigo ler o uso porque o Claude Code está sem login neste computador. "
            "Rode /login no terminal.",
            "Governor: I cannot read usage because Claude Code is logged out on this computer. "
            "Run /login in the terminal."), "recovery", critical=True)

    def _metrics_failure(self, error: Exception) -> None:
        self._count_blind_time()
        state = self._store.read()
        self._metrics_failures += 1
        self._last_rate_limited_at = self._clock()
        try:
            self._provider.note_failure()
        except Exception:
            pass
        _log(self._config, f"metrics unavailable ({error}); preserving state")
        self._notify_login(error)
        if not state.is_paused() and self._blind_s >= self.blind_pause_after_s():
            # Going blind is not permission. If the last thing seen was near a ceiling, hold:
            # 601 times in production the monitor lost the metric and carried on, and the
            # window where it could not see was exactly the window where it could not protect.
            # With no reading at all — a fresh start — there is nothing to be alarmed about.
            last = self._last_seen_utilizations
            near = [
                name for name, utilization in last.items()
                if utilization is not None
                and utilization >= self._engine.threshold_for(name) - self._config.usage_hysteresis
            ]
            if near:
                worst = max(near, key=lambda name: last[name])
                self._store.request_pause(
                    "metrics_unavailable_near_limit", last[worst],
                    state.expected_reset_at, worst, state.last_metrics_at)
                self._store.mark_waiting_for_reset(
                    last[worst], state.expected_reset_at, worst, state.last_metrics_at)
                self._pause_started_at = self._clock()
                self._last_heartbeat = self._clock()
                _log(self._config, f"PAUSE reason=metrics_unavailable_near_limit "
                                   f"window={worst} ultima_leitura={last[worst]}")
                record_event("governor_pause", {
                    "reason": "metrics_unavailable_near_limit", "window": worst,
                    "usagePercentage": round(last[worst], 2),
                })
                self._notify(
                    tr("Governor: não consigo ler o uso, e a última leitura de {w} era {p:.0f}%. "
                       "Pausei por precaução até conseguir verificar.",
                       "Governor: I cannot read the usage, and the last {w} reading was {p:.0f}%. "
                       "Paused as a precaution until I can check it.", w=worst, p=last[worst]), "pause")
        if state.is_paused():
            self._store.mark_metrics_unavailable()
            self._release_blind(state)

    # Sem health depois de uma tentativa de partida, o daemon espera isto antes de tentar DE
    # NOVO: sem o freio, um broker que morre antes de anunciar (credencial ausente no ambiente
    # destacado, token malformado) viraria um processo condenado por ciclo, para sempre.
    _BROKER_SPAWN_COOLDOWN_S = 120.0

    def _ensure_broker_if_hybrid(self) -> None:
        """O ÚNICO ponto do sistema que inicia o broker (ETAPA-B, Fase 4).

        Hooks são efêmeros e não podem pagar partida de processo; o daemon roda de qualquer
        forma a cada ciclo. `ensure_broker` adota órfão saudável e só sobe processo novo sob o
        lease de partida, então chamar todo ciclo custa um GET de health no caso comum. O
        resultado só vai ao log quando MUDA — comparado SEM os números (pid muda a cada
        tentativa e faria toda linha parecer nova). Partida falhada entra em cooldown.
        """
        try:
            from suite_core.remote import needs_broker
            if not needs_broker():
                return
        except Exception:
            return
        agora = time.monotonic()
        if agora < getattr(self, "_broker_spawn_cooldown_ate", 0.0):
            return
        try:
            from suite_core.remote.broker_process import ensure_broker
            resultado = ensure_broker()
        except Exception as erro:
            resultado = {"ok": False, "reason": f"ensure_broker falhou: {type(erro).__name__}"}
        ok = bool(resultado.get("ok"))
        motivo = str(resultado.get("reason") or "")
        # Ramifica no CODE estavel, nunca na frase: reescrever a mensagem de ensure_broker nao
        # pode desligar o freio em silencio (baixo do painel F4).
        if not ok and str(resultado.get("code") or "") in ("spawn_failed", "spawn_unhealthy"):
            self._broker_spawn_cooldown_ate = agora + self._BROKER_SPAWN_COOLDOWN_S
        anterior = getattr(self, "_broker_last_reason", None)
        atual = (ok, re.sub(r"\d+", "N", motivo))
        if atual != anterior:
            self._broker_last_reason = atual
            _log(self._config,
                 f"[REMOTE] broker: {'ok' if ok else 'INDISPONIVEL'} — {motivo}")

    def _ensure_local_services(self) -> None:
        """Rodada 11: Ollama e OmniRoute sobem com sessao viva e descem sem demanda.

        So mexe no que esta na cadeia e no que a propria suite iniciou; falha aqui nunca derruba o
        ciclo do governor.
        """
        try:
            from suite_core.local_services import ensure_local_services
            acoes = ensure_local_services(governor_paused=self._store.read().is_paused())
        except Exception as erro:
            acoes = []
            assinatura = f"erro {type(erro).__name__}"
            if assinatura != getattr(self, "_local_services_last_error", None):
                self._local_services_last_error = assinatura
                _log(self._config, f"[LOCAL] servicos locais: {assinatura}")
        for acao in acoes:
            _log(self._config, f"[LOCAL] {acao.service}: {acao.kind} {acao.detail}".rstrip())

    _MINIAPP_SPAWN_COOLDOWN_S = 120.0

    def _ensure_miniapp_if_enabled(self) -> None:
        """Arco C: o daemon e o unico ponto que sobe a API da Mini App e o cliente de tunel.

        Mesmo desenho de `_ensure_broker_if_hybrid`: adota orfao saudavel, so sobe sob lease, loga
        quando o resultado MUDA, e entra em cooldown apos partida falhada. Desligada: nao toca em
        nada — nenhum processo, nenhum arquivo.
        """
        try:
            from suite_core.miniapp import flags
            if not flags.miniapp_enabled():
                return
        except Exception:
            return
        agora = time.monotonic()
        if agora < getattr(self, "_miniapp_spawn_cooldown_ate", 0.0):
            return
        try:
            from suite_core.miniapp.api_process import ensure_miniapp
            resultado = ensure_miniapp()
        except Exception as erro:
            resultado = {"ok": False, "code": "error", "reason": f"ensure_miniapp falhou: {type(erro).__name__}"}
        if not resultado.get("ok") and str(resultado.get("code") or "") in ("spawn_failed", "spawn_unhealthy"):
            self._miniapp_spawn_cooldown_ate = agora + self._MINIAPP_SPAWN_COOLDOWN_S
        tunel = {"ok": True, "code": "skipped", "reason": ""}
        if resultado.get("ok"):
            try:
                from suite_core.config_registry import effective
                from suite_core.miniapp.tunnel import ensure_tunnel
                porta = int(effective("GATEKEEPER_MINIAPP_API_PORT")[0])
                tunel = ensure_tunnel(port=porta)
            except Exception as erro:
                tunel = {"ok": False, "code": "error", "reason": f"ensure_tunnel falhou: {type(erro).__name__}"}
        atual = (bool(resultado.get("ok")), re.sub(r"\d+", "N", str(resultado.get("reason") or "")),
                 str(tunel.get("code") or ""))
        if atual != getattr(self, "_miniapp_last_reason", None):
            self._miniapp_last_reason = atual
            _log(self._config, f"[MINIAPP] api: {'ok' if atual[0] else 'INDISPONIVEL'} — "
                               f"{resultado.get('reason')}; tunel: {tunel.get('code')} — {tunel.get('reason')}")
        # O Menu Button e registrado uma vez no boot do daemon, ANTES deste metodo subir a API e
        # o tunel pela primeira vez — a URL gravada nasce morta. Aqui, a cada troca real da URL
        # publica (boot inicial ou tunel reiniciado), o botao e reregistrado com a URL atual.
        try:
            from suite_core.miniapp.tunnel import public_url
            url_atual = str(public_url() or "")
        except Exception:
            url_atual = ""
        if url_atual and url_atual != getattr(self, "_miniapp_menu_url", None):
            try:
                from .config_trigger import register_menu_button
                if register_menu_button():
                    self._miniapp_menu_url = url_atual
            except Exception as erro:
                _log(self._config, f"[MINIAPP] menu button nao reregistrado ({type(erro).__name__})")

    def _close_answered_at_terminal(self) -> None:
        """Responder no terminal mata o hook que esperava o celular; card e botoes saem por aqui."""
        try:
            from suite_core import dual_surface
            if dual_surface.reap():
                self._remote.clear_stale_buttons()
        except Exception as erro:
            _log(self._config, f"[DUAL] limpeza adiada ({type(erro).__name__}: {erro})")

    def _serve_config_ui(self) -> None:
        """Atende `/config` e os cliques da tela de configuração.

        Roda antes da leitura de uso porque a metrica pode levar segundos e o dono esta
        esperando a tela. Nunca faz long-poll e desiste na hora se o lease `telegram-poll`
        estiver ocupado por um pedido de permissao — esse tem prioridade.
        """
        try:
            from .config_trigger import serve
            serve(config=self._config)
        except Exception as erro:
            _log(self._config, f"[CONFIG] ciclo de UI falhou ({type(erro).__name__}: {erro})")

    # Uma vez por hora, não por ciclo: a varredura lê todos os manifestos do disco, e o ciclo do
    # daemon é de segundos. Sem a folga, a limpeza custaria mais que o trabalho que ela observa.
    ABANDON_SWEEP_INTERVAL_S = 3600.0
    ABANDON_IDLE_DAYS = 3.0

    def _sweep_abandoned_runs(self) -> None:
        """Fecha execuções paradas. Sem isto, `close_run` só aconteceria no encerramento
        bem-sucedido, e toda execução interrompida ficaria `ACTIVE` para sempre — com `prune`
        recusando removê-la corretamente e, portanto, nunca removendo nada.

        Fechamento é lógico: o arquivo continua legível, e `prune` ainda exige a retenção.
        """
        agora = self._clock()
        ultimo = getattr(self, "_last_abandon_sweep", 0.0)
        if ultimo and agora - ultimo < self.ABANDON_SWEEP_INTERVAL_S:
            return
        self._last_abandon_sweep = agora
        try:
            from suite_core.run_manifest import ManifestStore
            loja = ManifestStore()
            # Interacao presa por processo morto vem PRIMEIRO: a leitura ja a ignora por idade, mas
            # o registro continuaria dizendo `WAITING_REMOTE` no `doctor` e no support bundle. Estado
            # que mente sobre si mesmo custa a proxima investigacao.
            for manifesto in loja.open_runs():
                fechadas = loja.expire_interactions(manifesto.session_id)
                if fechadas:
                    _log(self._config, f"[MANIFEST] {len(fechadas)} interacao(oes) expirada(s) "
                                       f"em {manifesto.session_id[:12]}")
            relatorio = loja.sweep_abandoned(
                idle_days=self.ABANDON_IDLE_DAYS, dry_run=False)
            if relatorio["marked"]:
                _log(self._config, f"[MANIFEST] {len(relatorio['marked'])} execucao(oes) "
                                   f"marcada(s) como ABANDONED")
        except Exception as erro:
            _log(self._config, f"[MANIFEST] varredura de abandono falhou ({type(erro).__name__})")

    # Sessão morta não produz mais `Stop`, e sem `Stop` não há veredito nem aviso — 2 das 8
    # sessões medidas morreram em WAITING_TOOL em silêncio (diagnóstico do SUB-03, rota (b)
    # escolhida pelo dono em 2026-08-17). O watchdog é o ÚNICO processo que sobrevive à sessão.
    IDLE_NOTICE_CHECK_S = 300.0
    IDLE_NOTICE_AFTER_S = 25 * 60.0
    _IDLE_NOTICE_KEY = "IDLE_WATCHDOG"
    # Estados que o verificador de encerramento JÁ notifica (contrato de stop_verifier.py,
    # NOTIFIABLE): avisar de novo aqui seria a mesma sessão pingando duas vezes.
    _IDLE_STATES_JA_COBERTOS = ("COMPLETED", "COMPLETED_WITH_WARNINGS",
                                "COMPLETED_PENDING_SUGGESTIONS", "BLOCKED", "FAILED",
                                "PAUSED_BY_GOVERNOR")

    def _notice_idle_runs(self) -> None:
        """UM aviso-rótulo por sessão ACTIVE parada além do prazo, com veredito não terminal.

        Rótulo, não conteúdo (mesma política da Fase 6): id curto + fases k/M + último estado.
        Dedup pelo livro `notified` do próprio manifesto (`claim_notification`) — à prova de
        reinício do daemon, e o release devolve o direito quando o envio falha (SUB-09).

        `event="completion"` de propósito: desligar a preferência de conclusão cala TAMBÉM
        este watchdog — quem não quer aviso de fim de sessão não quer aviso de sessão inativa.
        Decisão consciente, não carona acidental (INFO 2 do painel de compatibilidade).
        """
        agora = self._clock()
        ultimo = getattr(self, "_last_idle_notice_check", 0.0)
        if ultimo and agora - ultimo < self.IDLE_NOTICE_CHECK_S:
            return
        self._last_idle_notice_check = agora
        try:
            # Governor pausado: a inatividade é a pausa, e a pausa já foi avisada.
            if self._store.read().is_paused():
                return
        except Exception:
            pass
        try:
            from suite_core.run_manifest import ManifestStore, manifest_path
            loja = ManifestStore()
            for manifesto in loja.open_runs():
                if manifesto.state in self._IDLE_STATES_JA_COBERTOS:
                    continue
                try:
                    # mtime, não relógio interno: qualquer escrita no manifesto (veredito novo,
                    # fase registrada) é atividade — e é wall clock, como o arquivo.
                    idade_s = time.time() - manifest_path(manifesto.session_id).stat().st_mtime
                except OSError:
                    continue
                if idade_s < self.IDLE_NOTICE_AFTER_S:
                    continue
                if not loja.claim_notification(manifesto.session_id, self._IDLE_NOTICE_KEY):
                    continue
                feitas = sum(1 for f in manifesto.phases if f.status == "done")
                texto = tr("⏳ Sessão {sid} inativa há {min}min — fases {feitas}/{total}, "
                           "último estado: {estado}",
                           "⏳ Session {sid} idle for {min}min — phases {feitas}/{total}, "
                           "last state: {estado}",
                           sid=manifesto.session_id[:12], min=int(idade_s // 60), feitas=feitas,
                           total=len(manifesto.phases), estado=manifesto.state)
                enviado = False
                try:
                    from .remote import miniapp_notify_row
                    enviado = bool(self._remote.notify(texto, event="completion",
                                                       reply_markup=miniapp_notify_row("status")))
                except Exception:
                    enviado = False
                if not enviado:
                    loja.release_notification(manifesto.session_id, self._IDLE_NOTICE_KEY)
                else:
                    _log(self._config, f"[MANIFEST] aviso de inatividade enviado para "
                                       f"{manifesto.session_id[:12]}")
        except Exception as erro:
            _log(self._config, f"[MANIFEST] watchdog de inatividade falhou ({type(erro).__name__})")

    def _send_morning_digest(self) -> None:
        try:
            # Relidas a cada volta: o dono muda o horário com o monitor no ar.
            self._remote.reload_preferences()
            self._remote.send_digest()
        except Exception as erro:
            _log(self._config, f"[DIGEST] resumo falhou ({type(erro).__name__})")

    def _clean_up_daily(self) -> None:
        try:
            from suite_core import housekeeping
            if housekeeping.due(time.time()):
                feito = housekeeping.run()
                _log(self._config, f"[CLEANUP] {feito['runs']} plano(s) e {feito['leftovers']} sobra(s) removidos")
        except Exception as erro:
            _log(self._config, f"[CLEANUP] limpeza falhou ({type(erro).__name__})")

    def _check_for_updates(self) -> None:
        """Verifica uma vez por dia e avisa uma vez por versao. NUNCA aplica.

        Aplicar sozinho faria codigo novo passar a decidir sobre os comandos do dono sem ele ter
        olhado — e numa instalacao de repositorio ainda arriscaria trabalho local nao commitado.
        O aviso da o mesmo beneficio sem nenhum dos dois riscos.
        """
        try:
            from suite_core.manifest import ManifestStore as InstallManifest
            from suite_core.update import due, mark_notified, refresh, should_notify
            if due():
                manifesto = InstallManifest().read()
                refresh(manifesto.version if manifesto else "0.0.0")
            nova = should_notify()
            if nova:
                self._notify(
                    tr("⬆ Gatekeeper Suite {v} disponível.\n"
                       "Aplicar continua sendo um comando seu: `gatekeeper-suite update --apply`.",
                       "⬆ Gatekeeper Suite {v} is available.\n"
                       "Applying it stays your command: `gatekeeper-suite update --apply`.", v=nova),
                    "update")
                mark_notified(nova)
        except Exception as erro:
            _log(self._config, f"[UPDATE] verificacao falhou ({type(erro).__name__})")

    def run_once(self) -> None:
        self._ensure_broker_if_hybrid()
        self._ensure_miniapp_if_enabled()
        self._ensure_local_services()
        self._serve_config_ui()
        self._sweep_abandoned_runs()
        self._notice_idle_runs()
        self._check_for_updates()
        self._clean_up_daily()
        self._send_morning_digest()
        if not governor_enabled():
            self._stand_down()
            return
        try:
            snapshot = self._provider.fetch_usage()
        except MetricsUnavailable as error:
            self._metrics_failure(error)
            return
        self._saw_metrics()
        self._metrics_failures = 0
        try:
            self._provider.note_success()
        except Exception:
            pass
        # Liveness and build stamp before anything reads the state, so a mismatch is visible
        # to every other process within one cycle.
        try:
            self._store.touch_monitor(package_version(), pid=os.getpid())
        except Exception:
            pass
        observed_at = snapshot.fetched_at_wall.isoformat()
        events = {name: self._detector(name).observe(window) for name, window in snapshot.windows.items()}
        maximum = snapshot.max_utilization()
        if maximum is None:
            self._metrics_failure(MetricsUnavailable("no utilization"))
            return
        current = self._store.read()
        utilizations, minutes_by_window = self._sample_windows(snapshot)
        self._last_seen_utilizations = dict(utilizations)
        # Cost of work already dispatched, and how stale the reading is. Both feed the margin:
        # running calls will consume until the next reading (what they already consumed is in
        # the usage figure — GATE-20261104-01), and a sample is up to one poll interval old.
        rates = [r for r in self.burn_rates().values() if r is not None]
        inflight_cost = self._engine.inflight_cost(
            count=self._inflight.count(),
            burn_rate_per_min=max(rates) if rates else None,
        )
        metrics_age_s = max(
            0.0, (datetime.now(timezone.utc) - snapshot.fetched_at_wall).total_seconds())
        report = self._window_report(snapshot, minutes_by_window, inflight_cost, metrics_age_s)
        if not current.is_paused():
            self._burn.add_sample(maximum)
            decision = self._engine.decide_windows(
                utilizations, minutes_by_window, self._inflight.count(),
                inflight_cost=inflight_cost, metrics_age_s=metrics_age_s)
            # The pause names the window that caused it, not whichever is merely highest.
            pressure = decision.window or self._pressure_window(snapshot)
            minutes = decision.minutes_to_100
            if decision.should_pause:
                window = snapshot.window(pressure)
                reset_at = self._reset_at_iso(window)
                self._store.request_pause(decision.reason, decision.effective_utilization, reset_at, pressure, observed_at,
                                          pause_ceiling=self._engine.threshold_for(pressure))
                self._store.mark_waiting_for_reset(decision.effective_utilization, reset_at, pressure, observed_at, windows=report)
                self._last_heartbeat = self._clock()
                self._pause_started_at = self._clock()
                record_event("governor_pause", {"reason": decision.reason, "window": pressure, "usagePercentage": round(decision.effective_utilization, 2)})
                _log(self._config, f"PAUSE reason={decision.reason} window={pressure} util={decision.effective_utilization:.1f} reset_at={reset_at}")
                # An override suspends enforcement at the barrier, not the decision here. Say
                # so, or the log claims a protection that is not being applied.
                if self._store.read().override_active():
                    _log(self._config, "PAUSE nao aplicada: override manual ativo")
                    record_event("governor_pause_suppressed", {
                        "reason": decision.reason, "window": pressure,
                        "usagePercentage": round(decision.effective_utilization, 2),
                    })
                self._notify(self._pause_text(
                    reason=decision.reason, window=pressure,
                    utilization=decision.effective_utilization, reset_at=reset_at), "pause")
            else:
                self._store.record_windows(report)
            return

        # Paused. `_sample_windows` above already fed every calculator: with work stopped the
        # trends flatten on their own, and that decay is what lets a predictive pause lift
        # without inventing a static rule.
        pressure = current.pressure_window or self._pressure_window(snapshot)
        self._burn.add_sample(maximum)
        window = snapshot.window(pressure)
        event = events.get(pressure) if pressure else None
        reset_detected = bool(event and event.detected)
        resource_status = self._detector(pressure or "").resource_status(window) if pressure else "unknown"
        minutes = minutes_by_window.get(pressure)
        dwelled = (
            self._pause_started_at is None
            or (self._clock() - self._pause_started_at) * 1000.0 >= self._config.pause_min_dwell_ms
        )
        # A confirmed reset of the pressure window is not enough on its own: another window may
        # still be exhausted, and resuming would release execution straight into that limit.
        others_clear = self._engine.may_resume_windows(
            current.reason or "", utilizations, minutes_by_window, self._inflight.count(),
            inflight_cost=inflight_cost)
        # `resource_status == "unknown"` keeps the pause: missing data is never evidence of
        # capacity. A confirmed reset overrides the dwell — the window genuinely rolled.
        condition_cleared = dwelled and resource_status != "unknown" and others_clear
        if condition_cleared and not reset_detected and self._reset_previsto_passou(current):
            # Rodada 11: o detector vive em memoria. Monitor reiniciado ou maquina que dormiu
            # perdem a amostra anterior, e um reset real virava `condition_cleared` sem aviso.
            # O instante previsto gravado na pausa ja passou: isso e o reset.
            reset_detected = True
        if (reset_detected and others_clear) or condition_cleared:
            # A contagem vem ANTES de limpar: depois do `clear` ela é sempre zero, e a mensagem
            # diria "0 chamadas liberadas" justamente quando havia trabalho retido.
            released = self._inflight.count()
            erro_retomada = ""
            try:
                self._store.mark_resuming()
                self._burn.reset()
                self._store.mark_running(last_metrics_at=observed_at)
                self._inflight.clear()
            except Exception as erro:
                # A retomada continua valendo; o que não pode é ser anunciada como limpa.
                erro_retomada = f"{type(erro).__name__}: {erro}"
            teto_subiu = (current.pause_ceiling is not None and pressure is not None
                          and self._engine.threshold_for(pressure) > current.pause_ceiling)
            _log(self._config, f"RESUME reason={'reset' if reset_detected else 'condition_cleared'} "
                               f"window={pressure} util={maximum} minutes_to_100={minutes}"
                               f"{' ceiling_raised' if teto_subiu else ''}")
            # Avisar so quando o limite mudou de fato: a janela girou, ou o dono subiu o teto.
            # Sem isso, cada oscilacao em torno do teto e cada restart do monitor viravam um
            # "execucao retomada" no Telegram (14 em 40 min em 30/09).
            if reset_detected or teto_subiu or erro_retomada:
                self._notify(self._resume_text(
                    reset_detected=reset_detected, window=pressure, utilization=maximum,
                    released=released, erro=erro_retomada, teto_subiu=teto_subiu), "resume")
            duration_ms = None if self._pause_started_at is None else max(0.0, (self._clock() - self._pause_started_at) * 1000.0)
            record_event("governor_resume", {
                "reason": "reset" if reset_detected else "condition_cleared",
                "window": pressure,
                "durationMs": duration_ms,
                "usagePercentage": round(maximum, 2),
                "minutesTo100": None if minutes is None else round(minutes, 2),
            })
            self._pause_started_at = None
            self._last_heartbeat = None
            try:
                # So um reset real tem algo a recuperar; antes saia em toda retomada.
                self._recovery.check_and_notify(reset_detected)
            except Exception:
                pass
            return

        # Crucial behavior: missing window/data remains paused until positive evidence or explicit timeout.
        if resource_status == "unknown":
            _log(self._config, f"still paused; pressure window {pressure!r} missing from snapshot")
        else:
            _log(self._config, f"still paused window={pressure} util={window.utilization if window else None}")
        now = self._clock()
        if self._config.heartbeat_interval_ms and self._last_heartbeat is not None and (now - self._last_heartbeat) * 1000.0 >= self._config.heartbeat_interval_ms:
            self._last_heartbeat = now
            # O ISO cru ia direto para o Telegram: `reset=2026-07-31T16:45:00+00:00`, em UTC e com
            # carimbo de maquina no meio de uma frase escrita para uma pessoa. Agora e a mesma
            # formatacao da notificacao de pausa, no fuso local e por extenso.
            _reset = self._reset_at_iso(window) or current.expected_reset_at
            _uso = f"{window.utilization:.0f}%" if window else tr("indisponível", "unavailable")
            self._notify(
                tr("⏳ Governor: ainda pausado.\nRecurso: janela {janela} em {uso}\n"
                   "Reset previsto: {quando}",
                   "⏳ Governor: still paused.\nResource: {janela} window at {uso}\n"
                   "Expected reset: {quando}",
                   janela=self._window_label(pressure), uso=_uso, quando=self._clock_text(_reset)),
                "heartbeat",
            )

    def run(self) -> int:
        lock = SingleInstanceLock(self._config.lock_file_path)
        if not lock.acquire():
            _log(self._config, "another instance is running; exiting")
            return 0
        def handle(_signum, _frame):
            self._stop = True
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, handle)
            except (ValueError, OSError):
                pass
        _log(self._config, f"monitor started interval={self.next_interval_s()}s "
                           f"build={package_version()}")
        # O modo com que ESTE processo subiu, gravado para o doctor comparar com o configurado:
        # o modo e congelado por processo, e um daemon antigo rodando legado depois de o dono
        # trocar para hibrido e invisivel sem este arquivo (ETAPA-B, Fase 4).
        try:
            from suite_core.paths import atomic_write_json, suite_dir
            from suite_core.remote import remote_mode
            atomic_write_json(suite_dir() / "governor-mode.json",
                              {"mode": remote_mode().value, "pid": os.getpid()}, mode=0o600)
        except Exception as erro:
            _log(self._config, f"[REMOTE] registro de modo nao gravado ({type(erro).__name__})")
        # O menu do bot e publicado no start e RE-TENTADO por ciclo ate suceder
        # (SUB-ETAPA-B-20260814-01-04): no hibrido o broker pode ainda nao ter subido no start —
        # o transporte levanta RemoteTransportUnavailable e a publicacao falhava em silencio,
        # para sempre (celula B8 do GATE-20260814-02). `setMyCommands` e idempotente; reenviar
        # apos sucesso seria inofensivo, mas o flag evita a chamada.
        menu_publicado = self._publicar_menu_do_bot(primeira=True)
        try:
            while not self._stop:
                if not menu_publicado:
                    menu_publicado = self._publicar_menu_do_bot()
                try:
                    self.run_once()
                except Exception as error:
                    _log(self._config, f"cycle error ({type(error).__name__}: {error}); continuing")
                # Recomputed each cycle: a refused probe has to be retried more slowly, or the
                # retries are what keep it refused.
                interval = self.next_interval_s()
                deadline = self._clock() + interval
                while not self._stop and self._clock() < deadline:
                    self._close_answered_at_terminal()
                    time.sleep(min(1.0, max(0.0, deadline - self._clock())))
        finally:
            lock.release()
            _log(self._config, "monitor stopped")
        return 0

    def _publicar_menu_do_bot(self, primeira: bool = False) -> bool:
        """Publica o menu de comandos; devolve True só com `ok` do transporte.

        Loga o sucesso sempre (é o evento que fecha o retry) e a falha só na primeira
        tentativa — o retry é por ciclo e uma linha por ciclo seria outra tempestade."""
        try:
            from .config_trigger import register_commands
            if register_commands():
                # Arco C: Menu Button junto do menu de comandos. Falha aqui nao derruba o menu —
                # e best-effort e re-tentado quando o menu de comandos e re-tentado.
                try:
                    from .config_trigger import register_menu_button
                    if not register_menu_button():
                        _log(self._config, "[MINIAPP] menu button nao publicado; segue no proximo ciclo")
                except Exception as erro:
                    _log(self._config, f"[MINIAPP] menu button falhou ({type(erro).__name__})")
                _log(self._config, "[CONFIG] menu de comandos do bot publicado")
                return True
            if primeira:
                _log(self._config, "[CONFIG] menu nao publicado; re-tentando por ciclo")
            return False
        except Exception as erro:
            if primeira:
                _log(self._config, f"[CONFIG] menu nao publicado ({type(erro).__name__}); "
                                   "re-tentando por ciclo")
            return False


def stop_running_monitor(timeout: float = 10.0) -> Optional[int]:
    """Terminates the monitor holding the lock. Returns the pid it stopped, if any.

    Needed because the daemon loads its modules once and `spawn_detached` refuses to replace a
    live instance: the process behind the incident ran for five days with stale code while the
    fix sat on disk.
    """
    config = load_config()
    lock = SingleInstanceLock(config.lock_file_path)
    pid = lock.existing_pid()
    if not pid or pid == os.getpid() or not _pid_alive(pid) or _pid_reused(pid, config.lock_file_path):
        return None
    try:
        if os.name == "nt":
            from suite_core.no_window import run_kwargs
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, timeout=timeout, check=False, **run_kwargs())
        else:
            os.kill(pid, signal.SIGTERM)
    except (OSError, subprocess.SubprocessError):
        return None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and _pid_alive(pid):
        time.sleep(0.2)
    if not _pid_alive(pid):
        try:
            os.unlink(config.lock_file_path)
        except OSError:
            pass
        _log(config, f"stopped monitor pid={pid} for replacement")
        return pid
    return None


def restart_daemon() -> str:
    """Reinicia o daemon (usado pela tela /config e pela Mini App). Nunca levanta.

    Extraido de `ConfigSession._restart` (Arco C, 6a) para que a API da Mini App reaproveite o
    MESMO gesto sem instanciar a tela de chat."""
    try:
        stop_running_monitor()
        return "daemon reiniciado" if spawn_detached() else "daemon nao reiniciou"
    except Exception as erro:
        return f"falha ao reiniciar: {type(erro).__name__}"


def needs_restart() -> bool:
    """True when no live monitor is stamping the state, or it runs a different build."""
    config = load_config()
    state = GlobalPauseStateStore(config).read()
    if monitor_is_stale(state, config):
        return True
    return bool(state.monitor_version and state.monitor_version != package_version())


def _ambiente_do_filho() -> Dict[str, str]:
    """`{**os.environ, **settings.json:env}` — a MESMA composição que `health.py` e
    `observability.py` usam para ler o modo (SUB-ETAPA-B-20260814-01-05).

    Sem isto, restart de PowerShell puro subia o daemon em `legacy` com
    `GATEKEEPER_REMOTE_MODE=hybrid` gravado no arquivo — e a remediação do doctor ("Reinicie o
    daemon") reproduzia o problema que apontava (medido na preparação do Bloco B do
    GATE-20260814-02). Valores viram `str`: `Popen(env=...)` recusa não-string no Windows."""
    ambiente = dict(os.environ)
    try:
        from suite_core.paths import load_json, settings_path
        bloco = (load_json(settings_path(), {}) or {}).get("env")
        if isinstance(bloco, dict):
            ambiente.update({str(k): str(v) for k, v in bloco.items()})
    except Exception:
        pass
    return ambiente


def spawn_detached() -> bool:
    config = load_config()
    ensure_governor_dir()
    lock = SingleInstanceLock(config.lock_file_path)
    if lock.is_another_instance_running():
        # A live process is not necessarily a useful one. Recycle it when the state says it is
        # running a different build or has stopped stamping; otherwise leave it alone.
        if not needs_restart():
            return False
        if stop_running_monitor() is None:
            return False
    hooks_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    kwargs = {"cwd": hooks_root, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "env": _ambiente_do_filho()}
    # DETACHED_PROCESS anulava o CREATE_NO_WINDOW: o monitor ficava sem console e cada filho
    # (`claude update`, taskkill) abria uma janela visivel.
    from suite_core.no_window import service_kwargs
    kwargs.update(service_kwargs())
    subprocess.Popen([sys.executable, "-m", "governor.monitor", "--run"], **kwargs)
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    monitor = Monitor()
    if args.once:
        monitor.run_once()
        return 0
    return monitor.run()


if __name__ == "__main__":
    raise SystemExit(main())
