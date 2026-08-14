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

from ..locks import FileLease, pid_alive
from ..paths import load_json, suite_dir
from .broker_client import BrokerClient
from .broker_server import PORT_FILE, POLL_LEASE
from .hybrid_config import hybrid_settings

START_LEASE = "telegram-broker-start"
_HEALTH_STEP_S = 0.2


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
    if os.name == "nt":
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: sobrevive ao terminal e nao recebe o
        # Ctrl+C do pai.
        kwargs["creationflags"] = 0x00000008 | 0x00000200
    else:
        kwargs["start_new_session"] = True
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
    if cli.health():
        # Orfao (ou o nosso de ciclos anteriores) saudavel: adotado, nunca morto.
        return {"ok": True, "code": "adopted", "reason": "broker saudavel adotado", "adopted": True}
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
                "reason": f"poller direto vivo (pid {dono_poll}) detem o lease telegram-poll; "
                          "feche as sessoes legadas antes de usar o hibrido"}
    prazo_partida = hybrid_settings().broker_start_timeout
    partida = FileLease(START_LEASE, clock=clock, sleep=sleep)
    # Partida concorrente nao e degradacao: espera pelo menos o orcamento de partida na fila do
    # lease — o outro lado provavelmente esta subindo o broker que vamos adotar.
    if not partida.acquire(timeout=prazo_partida):
        if cli.health():
            return {"ok": True, "code": "adopted", "reason": "broker subiu pelo concorrente", "adopted": True}
        return {"ok": False, "adopted": False, "code": "start_lease_busy",
                "reason": "lease de partida ocupado alem do orcamento e sem health"}
    try:
        # Double-check DENTRO do lease: o concorrente pode ter concluido antes de soltarmos.
        if cli.health():
            return {"ok": True, "code": "adopted", "reason": "broker saudavel adotado (double-check)",
                    "adopted": True}
        anunciado = _porta_anunciada(base)
        if anunciado is not None:
            pid = int(anunciado.get("pid") or 0)
            if pid and pid_alive(pid):
                # Anunciado, vivo e sem health: pode estar primando (health 503 ate a primeira
                # pesca). Espera o orcamento antes de declarar defeito.
                prazo = clock() + prazo_partida
                while clock() < prazo:
                    if cli.health():
                        return {"ok": True, "code": "adopted", "reason": "broker primou dentro do orcamento",
                                "adopted": True}
                    sleep(_HEALTH_STEP_S)
                return {"ok": False, "adopted": False, "code": "announced_unhealthy",
                        "reason": f"broker anunciado (pid {pid}) vivo mas sem health OK"}
            # Anunciado e MORTO: residuo. Limpa e sobe um novo.
            try:
                (base / PORT_FILE).unlink(missing_ok=True)
            except OSError:
                pass
        pid_novo = (starter or (lambda: start_broker(base)))()
        if pid_novo is None:
            return {"ok": False, "adopted": False, "code": "spawn_failed", "reason": "start do processo falhou"}
        prazo = clock() + prazo_partida
        while clock() < prazo:
            if cli.health():
                return {"ok": True, "code": "spawned", "reason": f"broker iniciado (pid {pid_novo})",
                        "adopted": False}
            sleep(_HEALTH_STEP_S)
        return {"ok": False, "adopted": False, "code": "spawn_unhealthy",
                "reason": f"broker iniciado (pid {pid_novo}) nao ficou saudavel no orcamento"}
    finally:
        partida.release()


def stop_broker(base_dir=None, *, client: Optional[BrokerClient] = None,
                clock: Callable[[], float] = time.time,
                sleep: Callable[[float], None] = time.sleep,
                retry_for_s: float = 75.0) -> bool:
    """Encerramento educado via /v1/shutdown (que drena). Sem kill: leitura aberta e uma
    permissao esperando o dono, e cortar por cima dela e o que o dreno existe para impedir.

    Retenta ate `retry_for_s` (maior que o prazo do dreno do servidor, DRAIN_RECENT_S*2=60s):
    desistir no primeiro 409 tornaria o dreno permanente com qualquer consumidor polando a cada
    <30s — e nao existiria mais caminho educado de encerrar o broker.
    """
    from .broker_client import BrokerUnavailable
    cli = client or BrokerClient(base_dir or suite_dir())
    prazo = clock() + max(0.0, float(retry_for_s))
    while True:
        try:
            if cli.shutdown():
                return True
        except BrokerUnavailable:
            # Nada para encerrar E sucesso: o estado desejado — broker parado — esta satisfeito.
            # Devolver False aqui faria o doctor reportar "nao consegui encerrar" de um broker
            # que nao existe.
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
    return {
        "announced": anunciado is not None,
        "pid": pid or None,
        "pid_alive": bool(pid and pid_alive(pid)),
        "healthy": cli.health(),
        "poll_lease_other_pid": _poll_lease_de_outro(base),
    }
