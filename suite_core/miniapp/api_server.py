"""Servidor HTTP da Mini App: um processo, bind 127.0.0.1, porta fixa, sem Bearer.

Diferente do broker, a credencial de cada request e o proprio `initData` (header
`X-Telegram-Init-Data`), verificado por HMAC a cada chamada — sem sessao, sem cookie. Este
processo NUNCA fala com a Bot API; o token do bot so existe aqui como chave do HMAC.

Pipeline por request, nesta ordem (frente 2 §5): Origin exata -> initData -> user_id == chat_id ->
rate limit autenticado -> handler. Quem falha no initData ou nao e o dono gasta o balde anonimo,
que e um so para todos (429 acima do teto); o dono nunca gasta esse balde. Toda falha de auth e 404
SEM corpo (espelho do bot: remetente nao autorizado nao recebe resposta). Toda excecao de handler
e 500 `{"ok": false}`. Log: metodo, path sem query, status, classe do erro — nunca o initData,
nunca ids.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Deque, Dict, Optional, Tuple
from urllib.parse import parse_qsl, unquote, urlsplit

from ..paths import atomic_write_json, suite_dir
from ..redaction import redact_value
from .health_probe import write_status
from .initdata import InitDataInvalid, VerifiedInitData, verify_init_data

PROTOCOL_VERSION = 1
PORT_FILE = "miniapp-api.json"
LOG_FILE = "miniapp.log"
HEADER_INIT_DATA = "X-Telegram-Init-Data"
ROUTE_PREFIX = "/v1/miniapp/"
ROUTE_HEALTH = ROUTE_PREFIX + "health"
ROUTE_WHOAMI = ROUTE_PREFIX + "whoami"
# Rodada 10, Fase 8: relay entre hosts pareados. Nao passa pelo pipeline do dono (Origin +
# initData): quem chama e o outro host, autenticado pelo segredo do link ou pelo convite.
RELAY_PREFIX = "/v1/relay/"

MAX_BODY_BYTES = 64 * 1024
ANON_LIMIT_PER_MIN = 30
AUTH_READ_LIMIT_PER_MIN = 120
AUTH_WRITE_LIMIT_PER_MIN = 20
_TARPIT_S = 0.5
MAX_CONNECTIONS = 64  # cada conexao ocupa uma thread; acima disso, fecha na hora
TARPIT_SLOTS = 4  # esperas de castigo ao mesmo tempo; acima disso o 429 sai na hora

Handler = Callable[[VerifiedInitData, dict], Tuple[int, dict]]
_SUFFIX_RE = re.compile(r"^[A-Za-z0-9_\-.]{1,128}$")
PrefixHandler = Callable[[VerifiedInitData, dict, str], Tuple[int, dict]]


class _Bucket:
    """Janela deslizante de 60s em memoria. Reinicia com o processo — e um servidor de um dono."""

    def __init__(self, limite: int, clock: Callable[[], float]) -> None:
        self._limite = limite
        self._clock = clock
        self._marcas: Deque[float] = deque()
        self._lock = threading.Lock()

    def permitir(self) -> bool:
        agora = self._clock()
        with self._lock:
            while self._marcas and agora - self._marcas[0] >= 60.0:
                self._marcas.popleft()
            if len(self._marcas) >= self._limite:
                return False
            self._marcas.append(agora)
            return True


class _ServidorSilencioso(ThreadingHTTPServer):
    daemon_threads = True
    # Achado ao vivo (Rodada 5): `HTTPServer.allow_reuse_address` nasce `1`. No Linux/macOS isso
    # so agiliza reabrir a MESMA porta apos o processo anterior morrer (TIME_WAIT). No Windows,
    # SO_REUSEADDR tem semantica diferente: permite VARIOS processos ligarem na MESMA porta ao
    # mesmo tempo, sem erro nenhum -- se a `FileLease` de partida (api_process.py) falhar sob
    # concorrencia pesada e mais de uma instancia subir, elas convivem em silencio, e cada
    # requisicao cai numa ao acaso (medido: 27 instancias, respostas com dados de tuneis
    # diferentes). Desligar aqui faz a SEGUNDA partida falhar alto (erro de bind), visivel no
    # log, em vez de multiplicar silenciosamente.
    allow_reuse_address = False
    _miniapp_log = staticmethod(lambda _m: None)

    def __init__(self, *args, **kwargs) -> None:
        self._vagas = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):  # noqa: D102
        if not self._vagas.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._vagas.release()
            raise

    def process_request_thread(self, request, client_address):  # noqa: D102
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._vagas.release()

    def handle_error(self, request, client_address):  # noqa: D102
        try:
            erro = sys.exc_info()[1]
            self._miniapp_log(f"[MINIAPP] erro nao tratado no handler HTTP: "
                              f"{type(erro).__name__ if erro else 'desconhecida'}")
        except Exception:
            pass


class MiniAppServer:
    HEARTBEAT_S = 30.0

    def __init__(self, *, bot_token: str, chat_id: str, static_origin: str, port: int,
                 base_dir=None, log: Callable[[str], None] = lambda _m: None,
                 clock: Callable[[], float] = time.time, max_age_s: float = 3600.0,
                 public_url_provider: Callable[[], str] = lambda: "",
                 heartbeat_s: float = HEARTBEAT_S) -> None:
        self._token = str(bot_token)
        self._chat_id = str(chat_id or "").strip()
        self._origin = str(static_origin or "").rstrip("/")
        self._port = int(port)
        self._base = base_dir or suite_dir()
        self._log = log
        self._clock = clock
        self._max_age = float(max_age_s)
        self._public_url = public_url_provider
        self._rotas: Dict[Tuple[str, str], Handler] = {}
        self._prefixos: Dict[Tuple[str, str], PrefixHandler] = {}
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._anon = _Bucket(ANON_LIMIT_PER_MIN, clock)
        self._origem = _Bucket(ANON_LIMIT_PER_MIN, clock)
        self._castigo = threading.BoundedSemaphore(TARPIT_SLOTS)
        self._leitura = _Bucket(AUTH_READ_LIMIT_PER_MIN, clock)
        self._escrita = _Bucket(AUTH_WRITE_LIMIT_PER_MIN, clock)
        self._relay: Optional[Callable[[str, dict], Tuple[int, dict]]] = None
        # Bucket proprio: compartilhar o anonimo deixava quem conhece a URL do tunel esgotar o
        # limite da Mini App do dono com POSTs no relay (revisao de seguranca da Rodada 10).
        self._relay_bucket = _Bucket(ANON_LIMIT_PER_MIN, clock)
        self._heartbeat_s = max(0.01, float(heartbeat_s))
        self._parar = threading.Event()
        self._hb_thread: Optional[threading.Thread] = None
        self.add_route("GET", ROUTE_WHOAMI, self._whoami)

    # ── rotas ────────────────────────────────────────────────────────────────
    def add_route(self, method: str, path: str, handler: Handler) -> None:
        self._rotas[(method.upper(), path)] = handler

    def wrap_route(self, method: str, path: str, wrap: Callable) -> None:
        """Troca o handler ja registrado (exato ou por prefixo) por `wrap(handler)`."""
        chave = (method.upper(), path)
        tabela = self._prefixos if chave in self._prefixos else self._rotas
        tabela[chave] = wrap(tabela[chave])

    def set_relay_handler(self, handler: Callable[[str, dict], Tuple[int, dict]]) -> None:
        self._relay = handler

    def add_prefix_route(self, method: str, prefix: str, handler: PrefixHandler) -> None:
        """Rota por prefixo (`.../config/<KEY>`). Rota exata sempre vence; sufixo fora da forma
        `[A-Za-z0-9_-.]{1,128}` e 404 — o sufixo vira nome de chave/nonce, nunca caminho."""
        if not prefix.endswith("/"):
            prefix += "/"
        self._prefixos[(method.upper(), prefix)] = handler

    def _whoami(self, verified: VerifiedInitData, _corpo: dict) -> Tuple[int, dict]:
        from ..i18n import language
        return 200, {"ok": True, "api_url": str(self._public_url() or ""), "language": language(),
                     "protocol_version": PROTOCOL_VERSION}

    # ── ciclo de vida ────────────────────────────────────────────────────────
    def start(self) -> int:
        self._httpd = _ServidorSilencioso(("127.0.0.1", self._port), self._handler_factory())
        self._httpd._miniapp_log = self._log
        porta = int(self._httpd.server_address[1])
        atomic_write_json(self._base / PORT_FILE,
                          {"port": porta, "pid": os.getpid(), "protocol_version": PROTOCOL_VERSION},
                          mode=0o600)
        self._log(f"[MINIAPP] escutando em 127.0.0.1:{porta}")
        # Heartbeat para `SURFACE=auto` (Fase 7): o probe le este arquivo em vez de bater no tunel.
        self._parar.clear()
        self._hb_thread = threading.Thread(target=self._heartbeat_loop, name="miniapp-heartbeat",
                                           daemon=True)
        self._hb_thread.start()
        return porta

    def serve_forever(self) -> None:
        if self._httpd is not None:
            self._httpd.serve_forever(poll_interval=0.5)

    def stop(self) -> None:
        self._parar.set()
        httpd, self._httpd = self._httpd, None
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass
        try:
            (self._base / PORT_FILE).unlink(missing_ok=True)
        except OSError:
            pass
        try:
            from .health_probe import STATUS_FILE
            (self._base / STATUS_FILE).unlink(missing_ok=True)
        except OSError:
            pass

    def _heartbeat_loop(self) -> None:
        """Escreve `miniapp-status.json` na partida e a cada `heartbeat_s`. Falha de disco vai
        ao log classificada e NAO derruba a thread — um batimento perdido e tolerado pelo TTL."""
        while True:
            try:
                write_status(self._base, public_url=str(self._public_url() or ""), clock=self._clock)
            except Exception as erro:
                self._log(f"[MINIAPP] heartbeat falhou: {type(erro).__name__}")
            if self._parar.wait(self._heartbeat_s):
                return

    # ── HTTP ─────────────────────────────────────────────────────────────────
    def _handler_factory(self):
        servidor = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10
            server_version = ""
            sys_version = ""

            def log_message(self, _fmt, *_args):  # noqa: N802
                return

            def send_response(self, code, message=None):  # noqa: N802
                # `BaseHTTPRequestHandler.send_response` sempre manda o header `Server` (mesmo
                # com `version_string()` vazio, o header fica presente e vazio); pular direto
                # para `send_response_only` e so acrescentar `Date` e o jeito de omiti-lo de fato.
                self.log_request(code)
                self.send_response_only(code, message)
                self.send_header("Date", self.date_time_string())

            def _cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", servidor._origin)
                self.send_header("Vary", "Origin")

            def _padrao(self) -> None:
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")

            def _vazio(self, status: int, *, cors: bool = False) -> None:
                self.send_response(status)
                self._padrao()
                if cors:
                    self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _json(self, status: int, corpo: dict, *, cors: bool = True) -> None:
                dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self._padrao()
                if cors:
                    self._cors()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

            def _caminho(self) -> str:
                return urlsplit(self.path).path

            def _registrar(self, status: int, causa: str = "") -> None:
                linha = f"[MINIAPP] {self.command} {self._caminho()} -> {status}"
                if causa:
                    linha += f" ({causa})"
                servidor._log(redact_value(linha))

            def do_OPTIONS(self):  # noqa: N802
                if str(self.headers.get("Origin") or "").rstrip("/") != servidor._origin:
                    self._vazio(403)
                    return
                self.send_response(204)
                self._padrao()
                self._cors()
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", f"Content-Type, {HEADER_INIT_DATA}")
                self.send_header("Access-Control-Max-Age", "600")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):  # noqa: N802
                if self._caminho() == ROUTE_HEALTH:
                    self._json(200, {"ok": True}, cors=False)
                    return
                self._despachar("GET")

            def do_POST(self):  # noqa: N802
                if self._caminho().startswith(RELAY_PREFIX):
                    self._relay()
                    return
                self._despachar("POST")

            def _relay(self) -> None:
                """Pipeline proprio do relay: rate limit anonimo + tarpit, corpo pequeno, e 404
                uniforme para qualquer falha — quem sonda nao aprende o que errou."""
                if servidor._relay is None or not servidor._relay_bucket.permitir():
                    time.sleep(_TARPIT_S)
                    self._vazio(404)
                    self._registrar(404, "relay_limit")
                    return
                try:
                    tamanho = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    tamanho = -1
                from ..session_links import relay_body_limit
                if not 0 < tamanho <= relay_body_limit(self._caminho()):
                    self._vazio(404)
                    self._registrar(404, "relay_size")
                    return
                try:
                    corpo = json.loads(self.rfile.read(tamanho).decode("utf-8"))
                except (OSError, ValueError):
                    corpo = None
                if not isinstance(corpo, dict):
                    self._vazio(404)
                    self._registrar(404, "relay_body")
                    return
                try:
                    status, resposta = servidor._relay(self._caminho(), corpo)
                except Exception:
                    status, resposta = 404, {}
                if int(status) != 200:
                    time.sleep(_TARPIT_S)
                    self._vazio(404)
                    self._registrar(404, "relay_refused")
                    return
                self._json(200, resposta, cors=False)
                self._registrar(200, "relay")

            def _corpo(self) -> Optional[dict]:
                try:
                    tamanho = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    return {}
                if tamanho > MAX_BODY_BYTES:
                    return None
                if tamanho <= 0:
                    return {}
                try:
                    dados = json.loads(self.rfile.read(tamanho).decode("utf-8"))
                    return dados if isinstance(dados, dict) else {}
                except (OSError, ValueError):
                    return {}

            def _consulta(self) -> dict:
                try:
                    return dict(parse_qsl(urlsplit(self.path).query, max_num_fields=8))
                except ValueError:
                    return {}

            def _recusar_anonimo(self, causa: str) -> None:
                """404 sem corpo ate o teto global por minuto; acima dele, 429 com castigo."""
                if servidor._anon.permitir():
                    self._vazio(404, cors=True)
                    self._registrar(404, causa)
                    return
                if servidor._castigo.acquire(blocking=False):
                    try:
                        time.sleep(_TARPIT_S)
                    finally:
                        servidor._castigo.release()
                self._vazio(429, cors=True)
                self._registrar(429, "anon_limit")

            def _despachar(self, metodo: str) -> None:
                # 1. Origin exata, antes de ler qualquer coisa.
                if str(self.headers.get("Origin") or "").rstrip("/") != servidor._origin:
                    if servidor._origem.permitir():
                        self._vazio(403)
                        self._registrar(403, "origin")
                    else:  # sem log: quem insiste nao pode encher o disco
                        self._vazio(429)
                    return
                # 2. initData.
                bruto = str(self.headers.get(HEADER_INIT_DATA) or "")
                try:
                    verified = verify_init_data(bruto, bot_token=servidor._token,
                                                now=servidor._clock(), max_age_s=servidor._max_age)
                except InitDataInvalid as erro:
                    self._recusar_anonimo(erro.code)
                    return
                # 3. Binding ao dono.
                if str(verified.user_id) != servidor._chat_id:
                    self._recusar_anonimo("uid_mismatch")
                    return
                # 4. Rate limit autenticado.
                balde = servidor._escrita if metodo == "POST" else servidor._leitura
                if not balde.permitir():
                    self._vazio(429, cors=True)
                    self._registrar(429, "auth_limit")
                    return
                # 5. Rota: exata primeiro, prefixo depois.
                caminho = self._caminho()
                handler = servidor._rotas.get((metodo, caminho))
                sufixo = None
                if handler is None:
                    for (m, prefixo), h in servidor._prefixos.items():
                        if m == metodo and caminho.startswith(prefixo):
                            bruto = unquote(caminho[len(prefixo):])
                            if not _SUFFIX_RE.match(bruto):
                                self._vazio(404, cors=True)
                                self._registrar(404, "bad_suffix")
                                return
                            handler, sufixo = h, bruto
                            break
                if handler is None:
                    self._vazio(404, cors=True)
                    self._registrar(404, "no_route")
                    return
                corpo = self._corpo()
                if corpo is not None and metodo == "GET":
                    corpo = {**corpo, **self._consulta()}
                if corpo is None:
                    self._vazio(413, cors=True)
                    self._registrar(413, "body_too_large")
                    return
                try:
                    if sufixo is None:
                        status, resposta = handler(verified, corpo)
                    else:
                        status, resposta = handler(verified, corpo, sufixo)
                except Exception as erro:
                    self._json(500, {"ok": False})
                    self._registrar(500, type(erro).__name__)
                    return
                self._json(int(status), resposta if isinstance(resposta, dict) else {"ok": False})
                self._registrar(int(status))

        return Handler


def _log_para_arquivo(caminho) -> Callable[[str], None]:
    from ..support import append_log

    def _log(mensagem: str) -> None:
        append_log(caminho, f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {mensagem}\n")
    return _log


def main() -> int:
    """Entry point do processo destacado: `python -m suite_core.miniapp.api_server`."""
    from ..config_registry import effective
    from ..secrets import SecretStore
    from . import flags
    from .tunnel import public_url

    env = dict(os.environ)
    try:
        env.update(SecretStore().read())
    except Exception:
        pass
    token = str(env.get("GATEKEEPER_REMOTE_TOKEN") or "").strip()
    chat = str(env.get("GATEKEEPER_REMOTE_CHAT_ID") or "").strip()
    if not token or not chat:
        print("miniapp: credenciais ausentes (token/chat)")
        return 1
    if not flags.miniapp_enabled():
        print("miniapp: GATEKEEPER_MINIAPP_ENABLED=false; nada a servir")
        return 1
    origem = flags.static_url()
    if not origem:
        print("miniapp: GATEKEEPER_MINIAPP_STATIC_URL ausente ou sem https")
        return 1
    partes = urlsplit(origem)
    origem_exata = f"{partes.scheme}://{partes.netloc}"
    try:
        porta = int(effective("GATEKEEPER_MINIAPP_API_PORT")[0])
    except (TypeError, ValueError):
        porta = 47831
    try:
        max_age = float(effective("GATEKEEPER_MINIAPP_INITDATA_MAX_AGE")[0])
    except (TypeError, ValueError):
        max_age = 3600.0
    log = _log_para_arquivo(suite_dir() / LOG_FILE)
    servidor = MiniAppServer(bot_token=token, chat_id=chat, static_origin=origem_exata, port=porta,
                             log=log, max_age_s=max_age, public_url_provider=public_url)
    # Rotas por fase (Arco C). Cada modulo registra as suas; o servidor so conhece o pipeline.
    from .routes_read import register as _register_read
    _register_read(servidor)
    from .routes import register_all as _register_all
    _register_all(servidor, authorized_chat_id=chat)
    from .routes_sessions import register_all as _register_sessions
    _register_sessions(servidor)
    from .routes_decisions import register as _register_decisions
    _register_decisions(servidor)
    from .overview import register as _register_overview
    _register_overview(servidor)
    from .changes import register as _register_changes
    _register_changes(servidor)  # por ultimo: acrescenta a versao as rotas ja registradas
    from ..session_links import relay_dispatch as _relay_dispatch
    servidor.set_relay_handler(_relay_dispatch)
    try:
        servidor.start()
    except OSError as erro:
        log(f"[MINIAPP] bind falhou: {type(erro).__name__}")
        return 1
    from .local_api import LocalApi
    painel = LocalApi(log=log)
    try:
        painel.start()
    except OSError as erro:
        log(f"[PANEL] bind falhou: {type(erro).__name__}")  # sem painel, a Mini App segue
    try:
        servidor.serve_forever()
    finally:
        painel.stop()
        servidor.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
