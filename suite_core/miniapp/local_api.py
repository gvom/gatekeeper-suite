"""API local do painel do Claude Code (GATE-20261223-16).

Porta propria em 127.0.0.1, sorteada a cada partida e fora do tunel. Quem chama e o mod da suite: prova
que le a chave da suite assinando cada pedido, e confere a assinatura da resposta, porque outro programa
pode ocupar uma porta que ficou livre. Um pedido vale uma vez e por um minuto.

`Origin` presente ou `Host` diferente do proprio endereco e pagina de navegador: recusado. Toda recusa e
404 sem corpo. Escrita so das chaves de `writable()`: nada que mude quem decide, o quanto o guardiao
bloqueia ou o que a Mini App pode abrir. Avisos e espelhamento no Telegram entram, so pelo clique do dono.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler
from typing import Callable, Dict, Optional, Tuple

from ..paths import atomic_write_json, suite_dir
from .api_server import _Bucket, _ServidorSilencioso

DOMAIN = "panel-v1"
DOMAIN_REPLY = "panel-reply-v1"
PORT_FILE = "local-api.json"
PREFIX = "/v1/panel/"
ROUTE_HOME = PREFIX + "home"
ROUTE_CONFIG = PREFIX + "config"
ROUTE_WHY = PREFIX + "why"
H_TS, H_NONCE, H_MAC = "X-Gatekeeper-Ts", "X-Gatekeeper-Nonce", "X-Gatekeeper-Mac"
MAX_AGE_S = 60.0
MAX_BODY = 4096
LIMIT_PER_MIN = 240       # varias sessoes consultam a cada poucos segundos
HOME_CACHE_S = 3.0
MAX_CONNECTIONS = 16      # conexao sem assinatura tambem ocupa uma thread
_NONCE = re.compile(r"[0-9a-f]{32}")
_CATEGORIES = ("interface", "notificacoes")
_ALSO = ("GATEKEEPER_LIVE", "GATEKEEPER_LIVE_THROTTLE", "GATEKEEPER_REMOTE_TIMEOUT", "GATEKEEPER_DUAL_SURFACE",
         "GATEKEEPER_CLOSE_ON_LOCAL")

Route = Callable[[dict], Tuple[int, dict]]


def writable() -> Tuple[str, ...]:
    """As chaves que o painel altera: aviso, idioma e espelhamento. O resto e na Mini App ou na CLI."""
    from ..config_registry import SETTINGS
    return tuple(k for k, s in SETTINGS.items()
                 if s.remote_editable and s.sensitivity == "normal" and not s.deprecated
                 and (s.category in _CATEGORIES or k in _ALSO))


def _config(_corpo: dict) -> Tuple[int, dict]:
    from .routes_read import config_handler
    _status, tudo = config_handler(None, {})
    permitidas = set(writable())
    campos = ("key", "kind", "value", "default", "choices", "ladder", "description", "groupLabel", "needsRestart")
    itens = [{**{c: i.get(c) for c in campos}, "writable": i["key"] in permitidas}
             for i in tudo["settings"] if i["key"] in permitidas or i["essential"]]
    return 200, {"ok": True, "lang": tudo["lang"], "settings": itens}


def _config_set(corpo: dict) -> Tuple[int, dict]:
    from .. import settings_writer
    from .routes import _write_result_payload
    chave = str(corpo.get("key") or "")
    if chave not in writable():
        return 403, {"ok": False, "code": "not_writable"}
    resultado = settings_writer.set_key(chave, str(corpo.get("value", "")).strip(), require_editable=True)
    return (200 if resultado.ok else 400), _write_result_payload(resultado)


def _home(_corpo: dict) -> Tuple[int, dict]:
    from ..file_collision import plain, recent
    from .routes import dashboard
    from .routes_read import _lang
    _status, tudo = dashboard(None, {})
    campos = ("sessionId", "name", "goal", "currentPhase", "status", "activity", "outcome", "pending", "auto")
    sessoes = [{**{c: s.get(c) for c in campos},
                "name": plain(s.get("name")),
                "project": plain(os.path.basename(str(s.get("cwd") or "").rstrip("/\\")))} for s in tudo["sessions"]]
    nomes = {s["sessionId"]: s["name"] or s["project"] for s in sessoes}
    colisoes = [{"file": arquivo, "sessions": [a, b], "names": [nomes[a], nomes[b]]}
                for a, b, arquivo in recent() if a in nomes and b in nomes]
    return 200, {"ok": True, "lang": _lang(), "usage": tudo["usage"], "governorEnabled": tudo["governorEnabled"],
                 "waitingReset": tudo["waitingReset"], "sessions": sessoes, "collisions": colisoes}


def _why(corpo: dict) -> Tuple[int, dict]:
    """O motivo do pedido de permissao aberto desta sessao, para a mesma ferramenta e entrada."""
    from . import decision_inbox
    from ..file_collision import plain
    sid, ferramenta, entrada = (str(corpo.get(c) or "") for c in ("sid", "tool", "inputHash"))
    for card in decision_inbox.list_open():
        if card.get("kind") != "permission" or not sid or card.get("sessionId") != sid:
            continue
        dados = (decision_inbox.read(card["id"]) or {}).get("payload") or {}
        if entrada and dados.get("tool") == ferramenta and dados.get("input_hash") == entrada:
            return 200, {"ok": True, "reason": plain(dados.get("reason"), 300), "tier": plain(dados.get("tier"))}
    return 200, {"ok": True, "reason": "", "tier": ""}


def _suite_key() -> Optional[str]:
    from ..session_inbox import _key_text
    return _key_text()


def _sign(chave: str, *partes: str) -> str:
    return hmac.new(chave.encode("utf-8"), "|".join(partes).encode("utf-8"), hashlib.sha256).hexdigest()


class _Server(_ServidorSilencioso):
    def __init__(self, *args) -> None:
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*args)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


class LocalApi:
    def __init__(self, *, base_dir=None, key: Callable[[], Optional[str]] = _suite_key,
                 clock: Callable[[], float] = time.time, log: Callable[[str], None] = lambda _m: None) -> None:
        self._base = base_dir or suite_dir()
        self._key = key
        self._clock = clock
        self._log = log
        self._bucket = _Bucket(LIMIT_PER_MIN, clock)
        self._nonces: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._home_cache: Tuple[float, Optional[Tuple[int, dict]]] = (0.0, None)
        self._httpd: Optional[_Server] = None
        self._routes: Dict[Tuple[str, str], Route] = {
            ("GET", ROUTE_HOME): self._home_cached, ("GET", ROUTE_CONFIG): _config,
            ("POST", ROUTE_CONFIG): _config_set, ("POST", ROUTE_WHY): _why}

    def start(self) -> int:
        self._httpd = _Server(("127.0.0.1", 0), self._handler())
        self._httpd._miniapp_log = self._log
        porta = int(self._httpd.server_address[1])
        threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.5},
                         name="panel-api", daemon=True).start()
        atomic_write_json(self._base / PORT_FILE, {"port": porta, "pid": os.getpid()}, mode=0o600)
        return porta

    def stop(self) -> None:
        httpd, self._httpd = self._httpd, None
        if httpd is None:
            return
        httpd.shutdown()
        httpd.server_close()
        try:
            (self._base / PORT_FILE).unlink(missing_ok=True)
        except OSError:
            pass

    def _home_cached(self, corpo: dict) -> Tuple[int, dict]:
        quando, pronto = self._home_cache
        if pronto is None or not 0 <= self._clock() - quando < HOME_CACHE_S:
            pronto = _home(corpo)
            self._home_cache = (self._clock(), pronto)
        return pronto

    def _first_use(self, nonce: str) -> bool:
        agora = self._clock()
        with self._lock:
            self._nonces = {n: t for n, t in self._nonces.items() if agora - t <= 2 * MAX_AGE_S}
            if nonce in self._nonces:
                return False
            self._nonces[nonce] = agora
            return True

    def _authentic(self, metodo: str, caminho: str, cab, corpo: bytes, chave: str, porta: int) -> bool:
        ts, nonce = str(cab.get(H_TS) or ""), str(cab.get(H_NONCE) or "")
        if not re.fullmatch(r"\d{10,16}", ts) or not _NONCE.fullmatch(nonce):
            return False
        if abs(self._clock() - int(ts) / 1000.0) > MAX_AGE_S:
            return False
        esperado = _sign(chave, DOMAIN, str(porta), metodo, caminho, ts, nonce, hashlib.sha256(corpo).hexdigest())
        recebido = str(cab.get(H_MAC) or "").encode("utf-8", "replace")
        # O nonce so e gasto por quem assinou certo: estranho nao enche a lista.
        return hmac.compare_digest(recebido, esperado.encode("ascii")) and self._first_use(nonce)

    def _handler(self):
        api = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 5

            def log_message(self, _fmt, *_args):  # noqa: N802
                return

            def send_error(self, *_args, **_kw):  # noqa: N802
                self._refuse()  # metodo desconhecido ou pedido torto: a mesma resposta

            def _refuse(self) -> None:
                self.request_version = "HTTP/1.0"
                self.send_response_only(404)
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True

            def _serve(self) -> None:
                chave, porta = api._key(), self.server.server_address[1]
                if self.headers.get("Origin") is not None or self.headers.get("Host") != f"127.0.0.1:{porta}":
                    return self._refuse()
                tamanho = str(self.headers.get("Content-Length") or "0")
                if not chave or not re.fullmatch(r"[0-9]{1,5}", tamanho) or int(tamanho) > MAX_BODY:
                    return self._refuse()
                bruto = self.rfile.read(int(tamanho))
                if not api._authentic(self.command, self.path, self.headers, bruto, chave, porta):
                    return self._refuse()
                rota = api._routes.get((self.command, self.path))
                if rota is None or not api._bucket.permitir():
                    return self._refuse()
                try:
                    corpo = json.loads(bruto.decode("utf-8")) if bruto else {}
                    status, resposta = rota(corpo if isinstance(corpo, dict) else {})
                except Exception as erro:
                    api._log(f"[PANEL] {self.command} {self.path} -> 500 ({type(erro).__name__})")
                    status, resposta = 500, {"ok": False}
                self._reply(int(status), resposta, chave)

            def _reply(self, status: int, resposta: dict, chave: str) -> None:
                dados = json.dumps(resposta, ensure_ascii=False).encode("utf-8")
                self.send_response_only(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(dados)))
                self.send_header(H_MAC, _sign(chave, DOMAIN_REPLY, str(self.headers.get(H_NONCE)), str(status),
                                              hashlib.sha256(dados).hexdigest()))
                self.end_headers()
                self.wfile.write(dados)

            do_GET = do_POST = _serve  # noqa: N815

        return Handler
