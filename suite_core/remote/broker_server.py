"""O servidor do broker: um processo, um poller, um cursor por consumidor.

Biblioteca padrão só (`ThreadingHTTPServer`), bind `127.0.0.1`, porta dinâmica. As decisões que a
implementação NÃO pode escolher vieram do plano aprovado (ETAPA-B-20260814-01, Fase 3) e estão
marcadas nos pontos de uso:

- o segredo Bearer nasce a cada `start` (`secrets.token_urlsafe(32)`), mora em arquivo próprio com
  `mode=0o600`, nunca é logado; o arquivo da porta tem a mesma proteção;
- todo endpoint exceto `/v1/health` exige `Authorization: Bearer`;
- `/v1/bot-api` respeita a allowlist do protocolo e recusa `sendMessage` para chat diferente do
  configurado; `getUpdates` não passa por aqui (porta única: `/v1/updates/read`);
- o log nunca inclui o header `Authorization` nem corpo bruto de erro do Telegram;
- o broker adquire e MANTÉM pela vida o lease `telegram-poll` (renovado a cada ciclo — a cadência
  de ~25s é muito menor que o `stale_after` de 600s), e recusa subir se um poller legado o detém;
- a pesca segue o contrato de primagem do `BrokerState` (invariante 6): `offset=-1` primeiro,
  `mark_primed(empty=...)` depois, e SEM `allowed_updates` (invariante 1 — o filtro é da leitura);
- `/v1/shutdown` drena: recusa enquanto houver consumidor com leitura aberta ou atividade recente;
- falha de persistência recorrente aparece no log (o `commit` não propaga a dele por contrato).
"""
from __future__ import annotations

import hmac
import json
import secrets as _secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional

from ..locks import FileLease
from ..paths import atomic_write_json, suite_dir
from .telegram_direct import classify_telegram_response
from .broker_protocol import (
    ENDPOINT_BOT_API,
    ENDPOINT_HEALTH,
    ENDPOINT_SHUTDOWN,
    ENDPOINT_UPDATES_READ,
    PROTOCOL_VERSION,
    BrokerProtocolError,
    CursorGap,
    TelegramUnreachable,
    UpdatesReadRequest,
    UpdatesReadResponse,
    error_payload,
    validate_bot_api_method,
)
from .broker_state import BrokerState

POLL_LEASE = "telegram-poll"
POLL_WAIT_S = 25
GC_EVERY_S = 60.0
# Sem UMA resposta ok da Bot API por este prazo, o broker encerra e SOLTA o lease: um broker com
# token revogado que renovasse o lease para sempre mataria também o fallback legado — o dono
# ficaria sem remoto nos dois modos até matar o processo à mão.
NO_SUCCESS_MAX_S = 300.0
# Um tique a cada TICK_S; salto maior que SUSPEND_GAP_S entre dois deles e o computador suspenso.
TICK_S = 5.0
SUSPEND_GAP_S = 30.0
# Fora de alcance (GATE-20261223-26): falhas de rede seguidas por este tempo, ou silencio maior que
# um long-poll inteiro. Uma oscilacao de poucos segundos nao desvia ninguem para o terminal.
REACH_FAIL_S = 5.0
REACH_SILENCE_S = 45.0
# Depois de uma falha, a pesca seguinte e curta: confirma a queda em segundos, nao em outro long-poll.
CONFIRM_TIMEOUT_S = 5
POLL_WAIT_HTTP_MAX_S = 35.0
# Cadência do long-poll interno do /v1/updates/read enquanto espera update novo.
READ_WAIT_STEP_S = 0.2
# "Atividade recente" para o dreno do shutdown: leitura aberta agora, ou heartbeat neste prazo.
DRAIN_RECENT_S = 30.0

SECRET_FILE = "broker-secret.txt"
PORT_FILE = "broker-port.json"
STATE_FILE = "broker-state.json"


def _classifica_excecao(erro: BaseException) -> str:
    """Classe da exceção + classe da causa (`URLError/TimeoutError`), nunca corpo bruto.

    `URLError` carrega a causa em `.reason` (o gate mediu uma tempestade de `URLError` que o
    nome sozinho não distinguia: DNS? timeout? recusa?); fora dela, `__cause__` cobre exceções
    encadeadas. Só nomes de classe entram no log — a mensagem pode conter URL/host."""
    nome = type(erro).__name__
    causa = getattr(erro, "reason", None)
    if not isinstance(causa, BaseException):
        causa = erro.__cause__
    if isinstance(causa, BaseException) and type(causa) is not type(erro):
        return f"{nome}/{type(causa).__name__}"
    return nome


class _ServidorSilencioso(ThreadingHTTPServer):
    """`handle_error` default imprime traceback cru no stderr — que o `main()` redireciona para
    o broker.log. Caminho de arquivo e linha no log violam a política literal deste módulo
    ("classificação, nunca corpo bruto"); aqui vira uma linha classificada."""

    _broker_log = staticmethod(lambda _m: None)

    def handle_error(self, request, client_address):  # noqa: D102
        try:
            # `sys.exc_info()` porque `handle_error` roda DENTRO do except do socketserver — a
            # exceção ativa é a que derrubou o handler. Só a classe (com a classe da causa,
            # quando houver): desconexão benigna do cliente (ConnectionAbortedError no Windows)
            # precisa ser distinguível de bug real sem violar "classificação, nunca corpo bruto".
            erro = sys.exc_info()[1]
            classe = _classifica_excecao(erro) if erro is not None else "desconhecida"
            self._broker_log(f"[BROKER] erro nao tratado no handler HTTP: {classe}")
        except Exception:
            pass


def _write_secret(path, valor: str) -> None:
    # Mesmo rito do atomic_write_json (0o600, troca atômica), mas texto puro: o client lê uma
    # linha, não JSON — menos superfície de parse num arquivo que é credencial.
    from ..paths import atomic_write_text
    atomic_write_text(path, valor + "\n", 0o600)


class BrokerServer:
    """Instância única por `config_base_dir`. `run()` bloqueia até `shutdown`."""

    def __init__(self, *,
                 transport: Callable[..., dict],
                 chat_id: str,
                 base_dir=None,
                 state: Optional[BrokerState] = None,
                 log: Callable[[str], None] = lambda _m: None,
                 clock: Callable[[], float] = time.time,
                 poll_wait_s: int = POLL_WAIT_S,
                 drain_deadline_s: float = DRAIN_RECENT_S * 2,
                 drain_series_gap_s: float = 6.0) -> None:
        self._transport = transport
        self._chat_id = str(chat_id or "").strip()
        self._base = base_dir or suite_dir()
        self._log = log
        self._clock = clock
        self._poll_wait = int(poll_wait_s)
        self._state = state if state is not None else BrokerState(
            self._base / STATE_FILE, clock=clock, log=log)
        # Plano, Fase 3: segredo novo a cada start, arquivo próprio, nunca logado.
        self._secret = _secrets.token_urlsafe(32)
        self._parar = threading.Event()
        self._lease: Optional[FileLease] = None
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._threads: list = []
        self._stop_lock = threading.Lock()
        self._stopped = False
        self._anunciado = False
        # Primeiro pedido de shutdown com dreno recusado: depois de DRAIN_DEADLINE_S a recusa
        # vira aceite — um consumidor polando a cada <30s tornaria o dreno permanente e nao
        # existiria mais caminho educado de encerrar o broker (que seguiria renovando o lease e
        # matando tambem o fallback legado).
        self._drain_desde: Optional[float] = None
        self._drain_ultimo_pedido: Optional[float] = None
        self._drain_deadline = float(drain_deadline_s)
        self._drain_series_gap = float(drain_series_gap_s)
        # Supressão da tempestade medida no gate (URLError ~1/min por 48min): a 1ª falha de cada
        # classe loga, as repetições contam, e marcos (10ª, 100ª, a cada 1000) reafirmam que o
        # problema segue — sem afogar o log e sem silenciar de vez.
        self._falha_pesca_classe = ""
        self._falhas_pesca_seguidas = 0
        # Tempo sem resposta descontando o computador suspenso (ver `_sem_resposta_s`).
        self._relogio_lock = threading.Lock()
        self._ultimo_ok = self._ultimo_tique = clock()
        self._suspenso_s = 0.0
        # Ultima resposta de qualquer tipo, 409 e 429 inclusive: prova de rede, nao de fila lida.
        self._ultimo_contato = self._ultimo_ok
        self._suspenso_contato_s = 0.0
        self._falhas_rede = 0
        self._rede_fora_desde = 0.0
        self.port: Optional[int] = None

    # ── ciclo de vida ────────────────────────────────────────────────────────

    def start(self) -> bool:
        """Sobe HTTP + poller + GC. Devolve False (sem levantar) se o lease de polling está com
        outro processo — um poller legado vivo; subir junto seria recriar o 409."""
        # Defesa em profundidade do hold (SUB-08, painel de concorrência): a janela residual do
        # `ensure_broker` — hold gravado DEPOIS do re-check e ANTES do spawn — fecha aqui: o
        # broker recém-spawnado vê a pausa no próprio start e não sobe. Import tardio para não
        # criar ciclo (broker_process importa deste módulo).
        try:
            from .broker_process import broker_hold_active
            if broker_hold_active(self._base, clock=self._clock) is not None:
                self._log("[BROKER] pausado pelo dono (broker-hold); nao subo")
                return False
        except ImportError:
            pass
        # `directory=self._base`, como STATE/SECRET/PORT_FILE já fazem — só o lease destoava.
        # NO-OP em produção (self._base default = suite_dir(), o mesmo default do FileLease);
        # em teste, isola o lease no tmpdir: sem isto os brokers de TESTE competiam pelo
        # telegram-poll REAL da máquina e podiam derrubar o broker de produção (flakes medidos,
        # achado registrado no SUBGAPS-20260817-01).
        self._lease = FileLease(POLL_LEASE, directory=self._base, clock=self._clock)
        if not self._lease.acquire():
            self._log("[BROKER] lease telegram-poll com outro processo; nao subo (poller legado vivo?)")
            return False
        try:
            self._httpd = _ServidorSilencioso(("127.0.0.1", 0), self._handler_factory())
            self._httpd._broker_log = self._log
        except OSError as erro:
            self._lease.release()
            self._log(f"[BROKER] bind falhou: {type(erro).__name__}")
            return False
        self.port = int(self._httpd.server_address[1])
        _write_secret(self._base / SECRET_FILE, self._secret)
        # A porta só é anunciada com o segredo já no lugar: um client que leia a porta sem
        # segredo correspondente receberia 401 e trataria como broker alheio.
        atomic_write_json(self._base / PORT_FILE, {
            "port": self.port,
            "pid": __import__("os").getpid(),
            "protocol_version": PROTOCOL_VERSION,
        }, mode=0o600)
        # So quem ANUNCIOU limpa: uma instancia cujo start falhou por lease ocupado nao pode,
        # no stop() de limpeza do chamador, apagar a porta e o segredo do broker VIVO.
        self._anunciado = True
        for alvo in (self._httpd.serve_forever, self._poll_loop, self._gc_loop, self._tick_loop):
            t = threading.Thread(target=alvo, daemon=True)
            t.start()
            self._threads.append(t)
        self._log(f"[BROKER] no ar em 127.0.0.1:{self.port}")
        return True

    def run(self) -> int:
        if not self.start():
            return 1
        try:
            while not self._parar.wait(0.5):
                pass
        finally:
            self.stop()
        return 0

    def stop(self) -> None:
        # Idempotente: o handler do /v1/shutdown e o finally do run() chamam isto em paralelo,
        # e o par ler-comparar-desatar do release() nao e atomico entre dois stops.
        with self._stop_lock:
            if self._stopped:
                return
            self._stopped = True
        self._parar.set()
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
        # Limpeza ANTES de soltar o lease, e so do que ESTA instancia anunciou: com o lease
        # ainda na mao ninguem sobe no meio, e o unlink tardio de uma instancia falhada nao
        # apaga as credenciais de um broker vivo. O segredo nao fica no disco depois do
        # encerramento — residuo de credencial e residuo de credencial.
        if self._anunciado:
            for residual in (PORT_FILE, SECRET_FILE):
                try:
                    (self._base / residual).unlink(missing_ok=True)
                except OSError:
                    pass
        if self._lease is not None:
            self._lease.release()

    # ── tempo acordado ───────────────────────────────────────────────────────

    def _tick_loop(self) -> None:
        while not self._parar.wait(TICK_S):
            self._tique()

    def _lacuna_s(self, agora: float) -> float:
        """Salto entre dois tiques: com o processo rodando ele nunca passa de poucos segundos."""
        lacuna = agora - self._ultimo_tique
        return lacuna if lacuna > SUSPEND_GAP_S else 0.0

    def _tique(self) -> None:
        with self._relogio_lock:
            agora = self._clock()
            lacuna = self._lacuna_s(agora)
            self._suspenso_s += lacuna
            self._suspenso_contato_s += lacuna
            self._ultimo_tique = agora

    def _marca_pesca_ok(self) -> None:
        with self._relogio_lock:
            self._ultimo_ok = self._ultimo_tique = self._ultimo_contato = self._clock()
            self._suspenso_s = self._suspenso_contato_s = 0.0

    def _sem_resposta_s(self) -> float:
        """Segundos acordado sem resposta do Telegram. Hibernar nao e poller travado: encerrar ali
        deixava o celular sem backend justamente quando o computador voltava."""
        with self._relogio_lock:
            agora = self._clock()
            return agora - self._ultimo_ok - self._suspenso_s - self._lacuna_s(agora)

    def _registra_contato(self) -> None:
        """O Telegram respondeu, ainda que com erro: ha rede."""
        self._falhas_rede = 0
        with self._relogio_lock:
            agora = self._clock()
            # Consome a lacuna antes de mexer no tique, senao hibernar viraria silencio.
            self._suspenso_s += self._lacuna_s(agora)
            self._ultimo_contato = self._ultimo_tique = agora
            self._suspenso_contato_s = 0.0

    def _silencio_s(self) -> float:
        """Segundos acordado sem resposta nenhuma do Telegram."""
        with self._relogio_lock:
            agora = self._clock()
            return agora - self._ultimo_contato - self._suspenso_contato_s - self._lacuna_s(agora)

    def _prazo_sonda_s(self) -> float:
        """Prazo da sonda durante a queda; cresce ate o normal, para uma rede lenta conseguir voltar."""
        return min(CONFIRM_TIMEOUT_S * 2 ** max(0, self._falhas_rede - 1), POLL_WAIT_HTTP_MAX_S)

    def telegram_unreachable(self) -> bool:
        if self._falhas_rede >= 2 and self._clock() - self._rede_fora_desde >= REACH_FAIL_S:
            return True
        return self._silencio_s() > REACH_SILENCE_S

    # ── poller ───────────────────────────────────────────────────────────────

    def _poll_loop(self) -> None:
        self._marca_pesca_ok()
        while not self._parar.is_set():
            try:
                offset = self._state.poll_offset()
                # A pesca de primagem nao espera update novo — ela olha a CABECA da fila. Com
                # timeout de 25s e fila vazia (o estado estacionario), o health so viraria OK
                # depois do long-poll inteiro, e o orcamento de partida (5s) degradaria SEMPRE
                # a primeira subida. A chave e "NAO-PRIMADO", nunca "offset == -1": primado sem
                # chao duravel (fila vazia) o offset SEGUE -1, e timeout 0 ali viraria laco
                # quente — 5-20 req/s na Bot API e uma reescrita do lock por iteracao, ate o
                # dono mandar algo.
                primado = bool(self._state.snapshot().get("primed"))
                espera_ciclo = 0 if not primado or self._falhas_rede else self._poll_wait
                prazo_http = self._prazo_sonda_s() if self._falhas_rede else espera_ciclo + 10
                # Invariante 1: SEM allowed_updates — a união. O filtro é da leitura.
                resposta = self._transport(
                    "getUpdates", {"timeout": espera_ciclo, "offset": offset}, prazo_http)
                ok = isinstance(resposta, dict) and resposta.get("ok") is True
                if not ok:
                    # Resposta de ERRO nao e "fila verificada vazia": primar aqui reabriria o
                    # backlog (consumidor nascendo em 1) e o health mentiria 200 com um broker
                    # que nao fala com o Telegram. Classifica, loga (o 409 no hibrido e o
                    # sintoma que a Etapa B existe para eliminar — nao pode ser invisivel) e
                    # espera o que o classificador mandar.
                    self._registra_contato()
                    classe, espera = classify_telegram_response(resposta)
                    codigo = resposta.get("error_code") if isinstance(resposta, dict) else None
                    self._log(f"[BROKER] pesca recusada: {classe} (error_code={codigo})")
                    self._parar.wait(max(1.0, float(espera or 0)))
                else:
                    self._marca_pesca_ok()
                    self._registra_pesca_ok()
                    lote = resposta.get("result")
                    lote = lote if isinstance(lote, list) else []
                    if offset == -1:
                        # Pesca de primagem. Ingerir ANTES de primar: com o lote persistido
                        # existe chao duravel; se a persistencia falhar, mark_primed(empty=False)
                        # recusa e o ciclo re-prima — ver invariante 6 do estado.
                        try:
                            self._state.ingest(lote)
                        except Exception as erro:
                            self._log("[BROKER] persistencia da primagem falhou: "
                                      f"{type(erro).__name__}")
                        if not self._state.mark_primed(empty=not lote):
                            # Fila NAO-vazia sem chao duravel: o getUpdates(-1) seguinte volta
                            # na hora — sem este freio o laco bateria quente na Bot API.
                            self._log("[BROKER] primagem sem chao duravel (disco?); "
                                      "nao primo neste ciclo")
                            self._parar.wait(1.0)
                    elif lote:
                        self._state.ingest(lote)
            except Exception as erro:
                # Sem corpo bruto no log — classificacao apenas (politica da Fase 3), com
                # supressao de repeticao (SUB-ETAPA-B-20260814-01-01).
                self._registra_pesca_falha(erro)
                self._parar.wait(1.0)
            finally:
                # NENHUM caminho do corpo pode pular a renovacao (o `continue` de uma versao
                # anterior pulava — e o lease envelhecia ate ser roubado por um poller legado).
                # Cadencia de ciclo (<= ~25s) muito abaixo do stale_after (600s).
                sem_resposta = self._sem_resposta_s()
                if sem_resposta > NO_SUCCESS_MAX_S:
                    self._log("[BROKER] sem resposta ok ha "
                              f"{int(sem_resposta)}s; encerrando e soltando o lease")
                    self._parar.set()
                if not self._parar.is_set() and self._lease is not None \
                        and not self._lease.renew():
                    self._log("[BROKER] lease telegram-poll perdido; encerrando para nao duelar")
                    self._parar.set()

    def _registra_pesca_falha(self, erro: BaseException) -> None:
        """Loga a 1ª falha de cada classe; repetições contam e só marcos reaparecem no log.

        Sem isto o gate mediu ~1 linha/min por 48min da MESMA classe — ruído que esconde o
        sinal. Com isto: mudança de classe fecha a série anterior com o total ("xN"), e a série
        corrente reafirma presença na 10ª, na 100ª e a cada 1000 repetições."""
        if not self._falhas_rede:
            self._rede_fora_desde = self._clock()
        self._falhas_rede += 1
        classe = _classifica_excecao(erro)
        if classe != self._falha_pesca_classe:
            if self._falhas_pesca_seguidas > 1:
                self._log(f"[BROKER] ciclo de pesca falhou: {self._falha_pesca_classe} "
                          f"(x{self._falhas_pesca_seguidas} seguidas)")
            self._falha_pesca_classe = classe
            self._falhas_pesca_seguidas = 1
            self._log(f"[BROKER] ciclo de pesca falhou: {classe}")
            return
        self._falhas_pesca_seguidas += 1
        n = self._falhas_pesca_seguidas
        if n in (10, 100) or n % 1000 == 0:
            self._log(f"[BROKER] ciclo de pesca falhou: {classe} "
                      f"(x{n} seguidas; suprimindo repeticoes)")

    def _registra_pesca_ok(self) -> None:
        """Fecha a série de falhas com o total — a recuperação precisa ser tão visível quanto a
        falha, senão o log termina numa linha de erro que já não é verdade."""
        self._falhas_rede = 0
        if self._falhas_pesca_seguidas > 1:
            self._log(f"[BROKER] pesca normalizou apos {self._falhas_pesca_seguidas} "
                      f"falha(s) {self._falha_pesca_classe}")
        self._falha_pesca_classe = ""
        self._falhas_pesca_seguidas = 0

    def _gc_loop(self) -> None:
        while not self._parar.wait(GC_EVERY_S):
            try:
                self._state.gc()
            except Exception as erro:
                self._log(f"[BROKER] gc falhou: {type(erro).__name__}")

    # ── HTTP ─────────────────────────────────────────────────────────────────

    def _handler_factory(self):
        servidor = self

        class Handler(BaseHTTPRequestHandler):
            # Slowloris local: sem timeout de socket, um chamador que anuncie Content-Length e
            # nunca termine o corpo prende UMA thread por conexao parada, sem teto. Com o
            # timeout, o rfile.read() vira TimeoutError (subclasse de OSError) e cai no
            # tratamento defensivo de _corpo().
            timeout = 10

            # Sem o log padrao do BaseHTTPRequestHandler: ele escreve linha por request no
            # stderr com path e origem — ruido, e um lugar a mais para vazar por acidente.
            def log_message(self, _fmt, *_args):  # noqa: N802
                return

            def _json(self, status: int, corpo: dict) -> None:
                dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            def _autorizado(self) -> bool:
                # Todo endpoint exceto /v1/health exige o Bearer. O header nunca e logado.
                # compare_digest: `==` de string nao e tempo-constante, e o unico atacante
                # possivel num loopback — outro processo local sem o segredo — e exatamente
                # quem mede timing.
                header = str(self.headers.get("Authorization") or "")
                return hmac.compare_digest(header, f"Bearer {servidor._secret}")

            def _corpo(self) -> dict:
                try:
                    tamanho = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    return {}
                if tamanho <= 0 or tamanho > 1_000_000:
                    return {}
                try:
                    bruto = self.rfile.read(tamanho)
                    dados = json.loads(bruto.decode("utf-8"))
                    return dados if isinstance(dados, dict) else {}
                except (OSError, ValueError):
                    return {}

            def do_GET(self):  # noqa: N802
                if self.path != ENDPOINT_HEALTH:
                    self._json(404, {"ok": False})
                    return
                # Health sem auth devolve SO {"ok": ...}: sem pid, porta ou versao (plano). E so
                # responde OK depois de primado — contrato do invariante 6 com o processo.
                primado = bool(servidor._state.snapshot().get("primed"))
                self._json(200 if primado else 503, {"ok": primado})

            def do_POST(self):  # noqa: N802
                if not self._autorizado():
                    self._json(401, {"ok": False, "error_code": "unauthorized"})
                    return
                if self.path == ENDPOINT_BOT_API:
                    self._bot_api()
                elif self.path == ENDPOINT_UPDATES_READ:
                    self._updates_read()
                elif self.path == ENDPOINT_SHUTDOWN:
                    self._shutdown()
                else:
                    self._json(404, {"ok": False})

            def _fora_de_alcance(self) -> bool:
                if not servidor.telegram_unreachable():
                    return False
                self._json(503, error_payload(TelegramUnreachable(
                    "o computador nao consegue falar com o Telegram")))
                return True

            def _bot_api(self) -> None:
                corpo = self._corpo()
                try:
                    metodo = validate_bot_api_method(corpo.get("method"))
                    params = corpo.get("params")
                    params = dict(params) if isinstance(params, dict) else {}
                    if metodo == "sendMessage":
                        destino = str(params.get("chat_id") or "")
                        if destino != servidor._chat_id:
                            raise BrokerProtocolError(
                                "sendMessage para chat diferente do configurado")
                    try:
                        timeout = min(60, max(1, int(corpo.get("timeout") or 20)))
                    except (TypeError, ValueError):
                        timeout = 20
                except BrokerProtocolError as erro:
                    self._json(403, error_payload(erro))
                    return
                if self._fora_de_alcance():
                    return
                try:
                    resposta = servidor._transport(metodo, params, timeout)
                except Exception as erro:
                    # Classificacao, nunca o corpo do erro do Telegram (politica de log).
                    self._json(502, {"ok": False, "error_code": "transport_error",
                                     "description": type(erro).__name__})
                    return
                self._json(200, resposta if isinstance(resposta, dict) else {"ok": False})

            def _updates_read(self) -> None:
                try:
                    pedido = UpdatesReadRequest.from_dict(self._corpo())
                except BrokerProtocolError as erro:
                    self._json(403, error_payload(erro))
                    return
                prazo = servidor._clock() + pedido.timeout_s
                try:
                    with servidor._state.open_read(pedido.consumer):
                        while True:
                            updates, prox = servidor._state.read(
                                pedido.consumer, offset=pedido.offset,
                                allowed_updates=pedido.allowed_updates or None,
                                limit=pedido.limit)
                            if updates or servidor._clock() >= prazo or servidor._parar.is_set() \
                                    or servidor.telegram_unreachable():
                                break
                            servidor._state.touch(pedido.consumer)
                            servidor._parar.wait(READ_WAIT_STEP_S)
                        # O offset do pedido JA confirmou o que veio antes dele — persiste o
                        # avanco para um restart nao reentregar (contrato do commit).
                        servidor._state.commit(pedido.consumer, pedido.offset)
                except CursorGap as erro:
                    self._json(409, error_payload(erro))
                    return
                except BrokerProtocolError as erro:
                    # Mesmo status que as outras portas dao ao mesmo erro tipado (403): dois
                    # status para um erro so e a divergencia que o broker_protocol existe
                    # para nao ter.
                    self._json(403, error_payload(erro))
                    return
                if not updates and self._fora_de_alcance():
                    return
                self._json(200, UpdatesReadResponse(
                    updates=tuple(updates), next_offset=prox).to_dict())

            def _shutdown(self) -> None:
                agora = servidor._clock()
                # Serie NOVA quando o intervalo entre pedidos supera a cadencia de retentativa
                # do stop_broker (2s): um pedido isolado abandonado (doctor expirado, chamador
                # morto) nao pode deixar o dreno desarmado para sempre — o proximo pedido, horas
                # depois, seria aceito NA HORA por cima de uma leitura aberta.
                ultimo = servidor._drain_ultimo_pedido
                if ultimo is None or (agora - ultimo) > servidor._drain_series_gap:
                    servidor._drain_desde = agora
                servidor._drain_ultimo_pedido = agora
                if servidor._drain_desde is None:
                    servidor._drain_desde = agora
                foto = servidor._state.snapshot()
                idade = foto.get("newest_heartbeat_age_s")
                recente = idade is not None and idade <= DRAIN_RECENT_S
                # O dreno tem PRAZO: consumidores polando a cada <30s (config-trigger em ciclo,
                # permissao pendente) tornariam a recusa permanente, e nao existiria caminho
                # educado de encerrar — o broker seguiria renovando o lease para sempre.
                vencido = (agora - servidor._drain_desde) >= servidor._drain_deadline
                if (foto.get("open_reads") or recente) and not vencido:
                    # Drenar, nao cortar: leitura aberta e uma permissao esperando o dono — e um
                    # consumidor entre dois polls (o vao de 0.2s do laco) nao tem leitura aberta,
                    # mas bateu ha instantes. Cortar nesse vao e a corrida que o dreno impede.
                    self._json(409, {"ok": False, "error_code": "draining",
                                     "description": "consumidores ativos (leitura aberta ou "
                                                    "batimento recente)"})
                    return
                # A causa no log ANTES de morrer (SUB-ETAPA-B-20260814-01-08): sem esta linha,
                # morte por /v1/shutdown, por kill e por crash eram indistinguiveis no
                # broker.log — foi o que fez o gate ler "shutdown aceito que nao para" de um
                # broker que morreu e renasceu pelo daemon.
                servidor._log("[BROKER] shutdown aceito; encerrando")
                self._json(200, {"ok": True})
                threading.Thread(target=servidor.stop, daemon=True).start()

        return Handler


def main() -> int:
    """Entry point do processo destacado: `python -m suite_core.remote.broker_server`."""
    import os

    from ..secrets import SecretStore
    from .telegram_direct import direct_telegram_api

    env = dict(os.environ)
    try:
        env.update(SecretStore().read())
    except Exception:
        pass
    token = str(env.get("GATEKEEPER_REMOTE_TOKEN") or "").strip()
    chat = str(env.get("GATEKEEPER_REMOTE_CHAT_ID") or "").strip()
    if not token or not chat:
        print("broker: credenciais ausentes (token/chat)")
        return 1

    def _transport(metodo: str, params: dict, timeout: int) -> dict:
        return direct_telegram_api(metodo, params, timeout, token=token)

    log_path = suite_dir() / "broker.log"

    def _log(mensagem: str) -> None:
        try:
            with open(log_path, "a", encoding="utf-8") as saida:
                saida.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {mensagem}\n")
        except OSError:
            pass

    return BrokerServer(transport=_transport, chat_id=chat, log=_log).run()


if __name__ == "__main__":
    raise SystemExit(main())
