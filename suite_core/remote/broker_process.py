"""Ciclo de vida do processo do broker: `ensure/start/stop/status`.

Regras do plano (Fase 3), nos pontos de uso:

- `FileLease("telegram-broker-start")` serializa APENAS a partida; o lease de vida é o
  `telegram-poll`, que o próprio servidor adquire e renova;
- o double-check de `/v1/health` acontece DENTRO do lease de partida — sem isso duas sessões
  sobem dois pollers e o 409 volta;
- quem encontra o lease de partida ocupado espera pelo menos `GATEKEEPER_HYBRID_BROKER_START_TIMEOUT`
  antes de aplicar a política degradada: partida concorrente não é degradação;
- órfão que responde `/v1/health` é ADOTADO, nunca morto; só é substituído quem não responde e
  cujo PID morreu;
- `ensure_broker` recusa com diagnóstico enquanto um poller direto (legado) detém `telegram-poll`
  — modo misto declarado no plano: perda de função aceita durante a transição, não bug.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import Callable, Optional

from ..i18n import tr
from ..locks import FileLease, pid_alive, pid_reused
from ..paths import atomic_write_json, load_json, suite_dir
from .broker_client import BrokerClient
from .broker_server import PORT_FILE, POLL_LEASE
from .hybrid_config import hybrid_settings

START_LEASE = "telegram-broker-start"
_HEALTH_STEP_S = 0.2

# Pausa persistente que o ressuscitador respeita (SUB-ETAPA-B-20260814-01-08): o gate mediu que
# matar/encerrar o broker não adianta — o daemon do governor o ressuscita em ~11s. O hold tem
# PRAZO obrigatório: uma flag eterna seria o daemon recusando em silêncio para sempre, a mesma
# classe de bug que o critério de stale do `_poll_lease_de_outro` existe para impedir.
HOLD_FILE = "broker-hold.json"
HOLD_DEFAULT_S = 600.0
HOLD_MAX_S = 3600.0


def hold_broker(base_dir=None, *, for_s: float = HOLD_DEFAULT_S, reason: str = "",
                clock: Callable[[], float] = time.time) -> dict:
    """Grava a pausa. Devolve o registro gravado (com `until` já clampado ao teto)."""
    base = base_dir or suite_dir()
    try:
        duracao = min(HOLD_MAX_S, max(1.0, float(for_s)))
    except (TypeError, ValueError):
        duracao = HOLD_DEFAULT_S
    registro = {"until": clock() + duracao, "pid": os.getpid(), "reason": str(reason or "")[:200]}
    atomic_write_json(base / HOLD_FILE, registro, mode=0o600)
    return registro


def resume_broker(base_dir=None) -> bool:
    """Desfaz a pausa. True se não há mais hold no disco."""
    base = base_dir or suite_dir()
    try:
        (base / HOLD_FILE).unlink(missing_ok=True)
        return True
    except OSError:
        return False


def broker_hold_active(base_dir=None, *, clock: Callable[[], float] = time.time) -> Optional[dict]:
    """Registro do hold se ainda vigente; None se ausente, expirado ou ilegível.

    O LEITOR não apaga (painel de concorrência, 2026-08-17): o unlink de um hold expirado
    corre com um `hold_broker` novo entre o load e o unlink — e apagaria a pausa recém-gravada
    de outro processo. Resíduo vencido é inofensivo (todo leitor o ignora por prazo) e morre
    sobrescrito pelo próximo `hold_broker` ou apagado pelo `resume_broker`."""
    base = base_dir or suite_dir()
    dados = load_json(base / HOLD_FILE, None)
    if not isinstance(dados, dict):
        return None
    try:
        until = float(dados.get("until") or 0)
    except (TypeError, ValueError):
        until = 0.0
    if clock() < until:
        return dados
    return None


def _porta_anunciada(base) -> Optional[dict]:
    dados = load_json(base / PORT_FILE, None)
    return dados if isinstance(dados, dict) else None


_POLL_LEASE_STALE_S = 600.0


def _poll_lease_de_outro(base) -> Optional[int]:
    """PID vivo que detém `telegram-poll`, se não formos nós. É o poller legado (ou um broker).

    Respeita o MESMO critério de stale do `FileLease` (idade E pid): um lock de dez horas cujo
    pid foi reciclado pelo SO passaria por "poller vivo" e bloquearia o híbrido para sempre, com
    diagnóstico convincente e falso.
    """
    caminho = (base or suite_dir()) / f"{POLL_LEASE}.lock"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        pid = int(dados.get("pid") or 0)
        criado = float(dados.get("createdAt") or 0)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None
    if (time.time() - criado) >= _POLL_LEASE_STALE_S:
        return None
    if pid and pid != os.getpid() and pid_alive(pid):
        return pid
    return None


def start_broker(base_dir=None) -> Optional[int]:
    """Processo destacado nos dois SOs; stdin fechado; stdout/stderr no log do broker.

    Devolve o PID ou None. NÃO espera health — quem espera é `ensure_broker`, dentro do lease.
    """
    base = base_dir or suite_dir()
    log_path = base / "broker.log"
    comando = [sys.executable, "-m", "suite_core.remote.broker_server"]
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    kwargs: dict = {
        "cwd": raiz,
        "stdin": subprocess.DEVNULL,
    }
    try:
        saida = open(log_path, "a", encoding="utf-8")
        kwargs["stdout"] = saida
        kwargs["stderr"] = subprocess.STDOUT
    except OSError:
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
    # Console oculto e grupo proprio: sobrevive ao terminal e nao recebe o Ctrl+C do pai. Sem
    # DETACHED_PROCESS: sem console, cada filho de console abria uma janela visivel.
    from suite_core.no_window import service_kwargs
    kwargs.update(service_kwargs())
    try:
        processo = subprocess.Popen(comando, **kwargs)
    except OSError:
        return None
    return processo.pid


def ensure_broker(base_dir=None, *,
                  client: Optional[BrokerClient] = None,
                  starter: Callable[[], Optional[int]] = None,
                  clock: Callable[[], float] = time.time,
                  sleep: Callable[[float], None] = time.sleep) -> dict:
    """Garante um broker saudável, ou diz por que não. Devolve um dict de diagnóstico.

    Chaves: `ok` (bool), `reason` (str), `adopted` (bool). Único ponto do sistema que INICIA o
    broker — hooks usam só o client.
    """
    base = base_dir or suite_dir()
    cli = client or BrokerClient(base)
    # Hold ANTES de qualquer coisa, inclusive do health: durante a pausa o daemon não adota nem
    # sobe — adotar um broker em dreno de shutdown seria contar como "ok" um processo que o
    # próprio dono está encerrando. `code: held` fica FORA do cooldown do monitor (contrato de
    # `monitor.py`: só spawn_failed/spawn_unhealthy armam o freio).
    pausa = broker_hold_active(base, clock=clock)
    if pausa is not None:
        try:
            ate = time.strftime("%H:%M", time.localtime(float(pausa.get("until") or 0)))
        except (TypeError, ValueError, OSError, OverflowError):
            ate = "?"
        return {"ok": False, "adopted": False, "code": "held",
                "reason": tr("broker pausado pelo dono até {hora}",
                             "broker paused by the owner until {hora}", hora=ate)}
    if cli.health():
        # Orfao (ou o nosso de ciclos anteriores) saudavel: adotado, nunca morto.
        return {"ok": True, "code": "adopted", "adopted": True,
                "reason": tr("broker saudável adotado", "healthy broker adopted")}
    dono_poll = _poll_lease_de_outro(base)
    anunciado_agora = _porta_anunciada(base)
    pid_anunciado = int(anunciado_agora.get("pid") or 0) if anunciado_agora else 0
    if dono_poll is not None and dono_poll != pid_anunciado:
        # Lease de polling com um processo vivo que NAO e o broker anunciado: o poller legado.
        # Subir o broker agora duelaria o getUpdates — e um RESIDUO de anuncio morto nao pode
        # desligar esta recusa: sem a comparacao de pid, ensure_broker limparia o residuo,
        # subiria um broker condenado (start falha no lease) e devolveria "nao ficou saudavel",
        # um diagnostico errado, uma vez por ciclo do daemon. Modo misto: recusa diagnosticada.
        return {"ok": False, "adopted": False, "code": "refused_legacy_poller",
                "reason": tr("poller direto vivo (pid {pid}) detém o lease telegram-poll; "
                             "feche as sessões legadas antes de usar o híbrido",
                             "a live direct poller (pid {pid}) holds the telegram-poll lease; "
                             "close the legacy sessions before using hybrid mode", pid=dono_poll)}
    prazo_partida = hybrid_settings().broker_start_timeout
    partida = FileLease(START_LEASE, clock=clock, sleep=sleep)
    # Partida concorrente nao e degradacao: espera pelo menos o orcamento de partida na fila do
    # lease — o outro lado provavelmente esta subindo o broker que vamos adotar.
    if not partida.acquire(timeout=prazo_partida):
        if cli.health():
            return {"ok": True, "code": "adopted", "adopted": True,
                    "reason": tr("broker subiu pelo concorrente",
                                 "broker was started by the concurrent process")}
        return {"ok": False, "adopted": False, "code": "start_lease_busy",
                "reason": tr("lease de partida ocupado além do prazo e sem health",
                             "start lease held past the deadline and there is no health answer")}
    try:
        # Re-check do HOLD dentro do lease (painel de concorrência, 2026-08-17): um
        # `stop_broker(hold_for_s=...)` que grava a pausa depois do check lá de cima, enquanto
        # este processo espera o lease, subiria um broker com hold já no disco — exatamente a
        # ressurreição que o hold existe para impedir.
        pausa = broker_hold_active(base, clock=clock)
        if pausa is not None:
            return {"ok": False, "adopted": False, "code": "held",
                    "reason": tr("broker pausado pelo dono (visto dentro do lease de partida)",
                                 "broker paused by the owner (seen inside the start lease)")}
        # Double-check DENTRO do lease: o concorrente pode ter concluido antes de soltarmos.
        if cli.health():
            return {"ok": True, "code": "adopted", "adopted": True,
                    "reason": tr("broker saudável adotado (double-check)",
                                 "healthy broker adopted (double-check)")}
        anunciado = _porta_anunciada(base)
        if anunciado is not None:
            pid = int(anunciado.get("pid") or 0)
            if pid and pid_alive(pid) and not pid_reused(pid, base / PORT_FILE):
                # Anunciado, vivo e sem health: pode estar primando (health 503 ate a primeira
                # pesca). Espera o orcamento antes de declarar defeito.
                prazo = clock() + prazo_partida
                while clock() < prazo:
                    if cli.health():
                        return {"ok": True, "code": "adopted", "adopted": True,
                                "reason": tr("broker respondeu dentro do prazo",
                                             "broker answered in time")}
                    sleep(_HEALTH_STEP_S)
                return {"ok": False, "adopted": False, "code": "announced_unhealthy",
                        "reason": tr("broker anunciado (pid {pid}) vivo mas sem health OK",
                                     "announced broker (pid {pid}) alive but without health OK",
                                     pid=pid)}
            # Anunciado e MORTO: residuo. Limpa e sobe um novo.
            try:
                (base / PORT_FILE).unlink(missing_ok=True)
            except OSError:
                pass
        pid_novo = (starter or (lambda: start_broker(base)))()
        if pid_novo is None:
            return {"ok": False, "adopted": False, "code": "spawn_failed",
                    "reason": tr("start do processo falhou", "process start failed")}
        prazo = clock() + prazo_partida
        while clock() < prazo:
            if cli.health():
                return {"ok": True, "code": "spawned", "adopted": False,
                        "reason": tr("broker iniciado (pid {pid})", "broker started (pid {pid})",
                                     pid=pid_novo)}
            sleep(_HEALTH_STEP_S)
        return {"ok": False, "adopted": False, "code": "spawn_unhealthy",
                "reason": tr("broker iniciado (pid {pid}) não ficou saudável no prazo",
                             "broker started (pid {pid}) did not become healthy in time", pid=pid_novo)}
    finally:
        partida.release()


def stop_broker(base_dir=None, *, client: Optional[BrokerClient] = None,
                clock: Callable[[], float] = time.time,
                sleep: Callable[[float], None] = time.sleep,
                retry_for_s: float = 75.0,
                hold_for_s: Optional[float] = None) -> bool:
    """Encerramento educado via /v1/shutdown (que drena). Sem kill: leitura aberta e uma
    permissao esperando o dono, e cortar por cima dela e o que o dreno existe para impedir.

    Retenta ate `retry_for_s` (maior que o prazo do dreno do servidor, DRAIN_RECENT_S*2=60s):
    desistir no primeiro 409 tornaria o dreno permanente com qualquer consumidor polando a cada
    <30s — e nao existiria mais caminho educado de encerrar o broker.

    `hold_for_s` e o "parar de verdade" (SUB-ETAPA-B-20260814-01-08): grava a pausa ANTES do
    shutdown, senao o daemon do governor ressuscita o broker em segundos (medido no gate:
    taskkill 12:00:36, renascido 12:00:47) e o encerramento nunca e observavel.
    """
    from .broker_client import BrokerUnavailable
    base = base_dir or suite_dir()
    cli = client or BrokerClient(base)
    if hold_for_s is not None:
        hold_broker(base, for_s=hold_for_s, reason="stop_broker", clock=clock)
    prazo = clock() + max(0.0, float(retry_for_s))
    while True:
        try:
            if cli.shutdown():
                return True
        except BrokerUnavailable:
            # `BrokerUnavailable` cobre DOIS casos que nao podem ter a mesma resposta
            # (achado do diagnostico do SUB-08): (a) nao ha broker — metadado ausente ou pid
            # anunciado morto — e o estado desejado ja esta satisfeito, True; (b) ha um broker
            # anunciado VIVO que nao respondeu ao POST local (soluco de transporte) — reportar
            # sucesso aqui mascara a falha, False.
            anunciado = _porta_anunciada(base)
            pid = int(anunciado.get("pid") or 0) if anunciado else 0
            if pid and pid_alive(pid) and not pid_reused(pid, base / PORT_FILE):
                return False
            return True
        except Exception:
            return False
        if clock() >= prazo:
            return False
        sleep(2.0)


def broker_status(base_dir=None, *, client: Optional[BrokerClient] = None) -> dict:
    """Para o doctor: anunciado? vivo? saudavel? quem detem o lease de polling?"""
    base = base_dir or suite_dir()
    cli = client or BrokerClient(base)
    anunciado = _porta_anunciada(base)
    pid = int(anunciado.get("pid") or 0) if anunciado else 0
    pausa = broker_hold_active(base)
    return {
        "announced": anunciado is not None,
        "pid": pid or None,
        "pid_alive": bool(pid and pid_alive(pid) and not pid_reused(pid, base / PORT_FILE)),
        "healthy": cli.health(),
        "poll_lease_other_pid": _poll_lease_de_outro(base),
        # Visibilidade da pausa no doctor: um daemon recusando ressuscitar SEM isto aqui seria
        # indistinguivel de defeito (o pior modo de falha do hold).
        "held_until": float(pausa.get("until")) if pausa else None,
    }
