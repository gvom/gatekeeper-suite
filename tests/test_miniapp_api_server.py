"""Servidor da Mini App: pipeline de autorizacao, CORS e rotas minimas — sem rede externa."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import api_server as srv  # noqa: E402
from suite_core.miniapp import initdata as idm  # noqa: E402

TOKEN = "123456789:AAExampleTokenForTests_abcdefghijklmnop"
CHAT = "987654321"
ORIGIN = "https://exemplo.github.io"
NOW = 1_800_000_000.0


def _init(user_id=987654321, auth_date=None):
    return idm.sign_init_data({"query_id": "Q", "auth_date": str(int(auth_date or NOW) - 5),
                               "user": json.dumps({"id": user_id})}, bot_token=TOKEN)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="miniapp-srv-"))
        self.logs = []
        self.server = srv.MiniAppServer(bot_token=TOKEN, chat_id=CHAT, static_origin=ORIGIN,
                                        port=0, base_dir=self.base, log=self.logs.append,
                                        clock=lambda: NOW, max_age_s=3600,
                                        public_url_provider=lambda: "https://api.exemplo.test")
        self.port = self.server.start()
        import threading
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.stop()

    def _req(self, method, path, *, headers=None, body=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        dados = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=dados, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                corpo = resp.read()
                return resp.status, dict(resp.headers), (json.loads(corpo) if corpo else None)
        except urllib.error.HTTPError as erro:
            corpo = erro.read()
            return erro.code, dict(erro.headers), (json.loads(corpo) if corpo else None)

    def _auth(self, init=None):
        return {"Origin": ORIGIN, srv.HEADER_INIT_DATA: init or _init()}

    def test_origem_errada_tem_teto_e_para_de_escrever_no_log(self):
        for _ in range(srv.ANON_LIMIT_PER_MIN):
            self.assertEqual(self._req("GET", srv.ROUTE_WHOAMI)[0], 403)
        threading.Event().wait(0.3)  # a linha da última resposta é escrita depois que ela sai
        linhas = len(self.logs)
        self.assertEqual(self._req("GET", srv.ROUTE_WHOAMI)[0], 429)
        self.assertEqual(len(self.logs), linhas)
        self.assertEqual(self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())[0], 200)

    def test_conexoes_paradas_nao_acumulam_threads(self):
        import socket
        import time
        abertas = [socket.create_connection(("127.0.0.1", self.port)) for _ in range(srv.MAX_CONNECTIONS)]
        self.addCleanup(lambda: [s.close() for s in abertas])
        extra = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.addCleanup(extra.close)
        try:
            self.assertEqual(extra.recv(1), b"")  # recusada na hora
        except ConnectionError:
            pass
        for s in abertas:
            s.close()
        fim = time.time() + 5
        while time.time() < fim:
            try:
                if self._req("GET", srv.ROUTE_HEALTH)[0] == 200:
                    return
            except OSError:
                time.sleep(0.05)
        self.fail("as vagas nao voltaram")

    def test_health_sem_auth(self):
        status, _h, corpo = self._req("GET", srv.ROUTE_HEALTH)
        self.assertEqual((status, corpo), (200, {"ok": True}))

    def test_anuncio_da_porta(self):
        dados = json.loads((self.base / srv.PORT_FILE).read_text())
        self.assertEqual(dados["port"], self.port)
        self.assertEqual(dados["pid"], os.getpid())
        self.assertEqual(dados["protocol_version"], srv.PROTOCOL_VERSION)

    def test_whoami_autenticado(self):
        status, headers, corpo = self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())
        self.assertEqual(status, 200)
        self.assertEqual(corpo["ok"], True)
        self.assertEqual(corpo["api_url"], "https://api.exemplo.test")
        self.assertEqual(corpo["protocol_version"], srv.PROTOCOL_VERSION)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), ORIGIN)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertNotIn("Server", headers)

    def test_segunda_instancia_na_mesma_porta_falha_alto(self):
        # Achado ao vivo (Rodada 5): HTTPServer.allow_reuse_address nasce 1; no Windows isso deixa
        # VARIOS processos escutarem a MESMA porta sem erro nenhum (medido: 27 instancias, cada
        # requisicao caindo numa ao acaso). allow_reuse_address=False faz a SEGUNDA partida
        # estourar alto (bind falha) em vez de conviver em silencio com a primeira.
        outro = srv.MiniAppServer(bot_token=TOKEN, chat_id=CHAT, static_origin=ORIGIN,
                                  port=self.port, base_dir=self.base, log=lambda _m: None,
                                  clock=lambda: NOW, max_age_s=3600,
                                  public_url_provider=lambda: "https://outra.test")
        with self.assertRaises(OSError):
            outro.start()

    def test_sem_origin_e_403_sem_corpo(self):
        status, _h, corpo = self._req("GET", srv.ROUTE_WHOAMI,
                                      headers={srv.HEADER_INIT_DATA: _init()})
        self.assertEqual((status, corpo), (403, None))

    def test_origin_errada_e_403(self):
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI,
                                   headers={"Origin": "https://mal.example", srv.HEADER_INIT_DATA: _init()})
        self.assertEqual(status, 403)

    def test_initdata_ausente_e_404_sem_corpo(self):
        status, _h, corpo = self._req("GET", srv.ROUTE_WHOAMI, headers={"Origin": ORIGIN})
        self.assertEqual((status, corpo), (404, None))

    def test_initdata_forjado_e_404(self):
        forjado = _init().replace(CHAT, "111")
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth(forjado))
        self.assertEqual(status, 404)

    def test_outro_usuario_e_404(self):
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth(_init(user_id=42)))
        self.assertEqual(status, 404)

    def test_initdata_velho_e_404(self):
        status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI,
                                   headers=self._auth(_init(auth_date=NOW - 7200)))
        self.assertEqual(status, 404)

    def test_rota_desconhecida_autenticada_e_404(self):
        status, _h, _c = self._req("GET", "/v1/miniapp/nada", headers=self._auth())
        self.assertEqual(status, 404)

    def test_preflight_cors(self):
        status, headers, _c = self._req("OPTIONS", srv.ROUTE_WHOAMI, headers={"Origin": ORIGIN})
        self.assertEqual(status, 204)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), ORIGIN)
        self.assertIn("X-Telegram-Init-Data", headers.get("Access-Control-Allow-Headers", ""))
        self.assertNotIn("Access-Control-Allow-Credentials", headers)

    def test_rota_registrada_recebe_verified_e_corpo(self):
        visto = {}

        def handler(verified, corpo):
            visto["uid"] = verified.user_id
            visto["corpo"] = corpo
            return 200, {"ok": True, "eco": corpo.get("x")}
        self.server.add_route("POST", "/v1/miniapp/eco", handler)
        status, _h, corpo = self._req("POST", "/v1/miniapp/eco", headers=self._auth(), body={"x": 1})
        self.assertEqual((status, corpo), (200, {"ok": True, "eco": 1}))
        self.assertEqual(visto["uid"], int(CHAT))

    def test_handler_que_explode_e_500_generico(self):
        def handler(verified, corpo):
            raise RuntimeError("segredo: 987654321")
        self.server.add_route("GET", "/v1/miniapp/boom", handler)
        status, _h, corpo = self._req("GET", "/v1/miniapp/boom", headers=self._auth())
        self.assertEqual((status, corpo), (500, {"ok": False}))

    def test_prefix_route_recebe_sufixo(self):
        visto = {}
        def handler(verified, corpo, sufixo):
            visto["s"] = sufixo
            return 200, {"ok": True}
        self.server.add_prefix_route("POST", "/v1/miniapp/eco/", handler)
        status, _h, _c = self._req("POST", "/v1/miniapp/eco/GATEKEEPER_LIVE", headers=self._auth(), body={})
        self.assertEqual(status, 200)
        self.assertEqual(visto["s"], "GATEKEEPER_LIVE")

    def test_prefix_route_sufixo_invalido_e_404(self):
        self.server.add_prefix_route("POST", "/v1/miniapp/eco/", lambda v, c, s: (200, {"ok": True}))
        status, _h, _c = self._req("POST", "/v1/miniapp/eco/a%2Fb", headers=self._auth(), body={})
        self.assertEqual(status, 404)

    def test_rota_exata_vence_prefixo(self):
        self.server.add_prefix_route("POST", "/v1/miniapp/eco/", lambda v, c, s: (200, {"ok": True, "via": "prefix"}))
        self.server.add_route("POST", "/v1/miniapp/eco/undo", lambda v, c: (200, {"ok": True, "via": "exact"}))
        status, _h, corpo = self._req("POST", "/v1/miniapp/eco/undo", headers=self._auth(), body={})
        self.assertEqual(corpo["via"], "exact")

    def test_log_nunca_contem_initdata_nem_token(self):
        self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())
        self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth(_init(user_id=42)))
        # O servidor registra DEPOIS de responder; sem esperar, o teste lia o log antes da linha
        # da segunda chamada existir e falhava de forma intermitente.
        limite = time.time() + 2.0
        while "uid_mismatch" not in "\n".join(self.logs) and time.time() < limite:
            time.sleep(0.02)
        texto = "\n".join(self.logs)
        self.assertNotIn("hash=", texto)
        self.assertNotIn(TOKEN, texto)
        self.assertNotIn(CHAT, texto)
        self.assertIn("uid_mismatch", texto)

    def test_rate_limit_nao_autenticado(self):
        for _ in range(35):
            status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI, headers={"Origin": ORIGIN})
        self.assertEqual(status, 429)

    def test_dono_le_60_vezes_por_minuto_sem_429(self):
        # GATE-20261223-12: o balde anonimo contava as chamadas do dono e o prendia a 30/min.
        vistos = [self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())[0] for _ in range(60)]
        self.assertEqual(set(vistos), {200})

    def test_dono_continua_lendo_com_o_teto_anonimo_estourado(self):
        for _ in range(srv.ANON_LIMIT_PER_MIN + 5):
            status, _h, _c = self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth(_init(user_id=42)))
        self.assertEqual(status, 429)
        self.assertEqual(self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())[0], 200)

    def test_teto_autenticado_ainda_vale(self):
        with mock.patch.object(self.server._leitura, "_limite", 3):
            vistos = [self._req("GET", srv.ROUTE_WHOAMI, headers=self._auth())[0] for _ in range(4)]
        self.assertEqual(vistos, [200, 200, 200, 429])

    def test_poucas_esperas_de_castigo_ao_mesmo_tempo(self):
        # Trafego anonimo acima do teto nao pode prender uma thread por pedido.
        for _ in range(srv.ANON_LIMIT_PER_MIN):
            self.server._anon.permitir()
        dormindo, pico, trava = [0], [0], threading.Lock()

        def dorme(_s):
            with trava:
                dormindo[0] += 1
                pico[0] = max(pico[0], dormindo[0])
            threading.Event().wait(0.3)
            with trava:
                dormindo[0] -= 1
        with mock.patch.object(srv.time, "sleep", dorme):
            fios = [threading.Thread(target=self._req, args=("GET", srv.ROUTE_WHOAMI),
                                     kwargs={"headers": {"Origin": ORIGIN}}) for _ in range(20)]
            for f in fios:
                f.start()
            for f in fios:
                f.join()
        self.assertLessEqual(pico[0], srv.TARPIT_SLOTS)

    def test_get_entrega_a_consulta_ao_handler(self):
        self.server.add_route("GET", "/v1/miniapp/eco3", lambda v, c: (200, {"ok": True, "eco": c}))
        _s, _h, corpo = self._req("GET", "/v1/miniapp/eco3?since=home:ab&card=c1", headers=self._auth())
        self.assertEqual(corpo["eco"], {"since": "home:ab", "card": "c1"})

    def test_corpo_grande_e_413(self):
        self.server.add_route("POST", "/v1/miniapp/eco2", lambda v, c: (200, {"ok": True}))
        status, _h, _c = self._req("POST", "/v1/miniapp/eco2", headers=self._auth(),
                                   body={"x": "y" * 70_000})
        self.assertEqual(status, 413)


class HeartbeatTests(unittest.TestCase):
    def test_start_escreve_status_imediatamente_e_stop_para_a_thread(self):
        from suite_core.miniapp import health_probe as hp
        base = Path(tempfile.mkdtemp(prefix="miniapp-hb-"))
        server = srv.MiniAppServer(bot_token=TOKEN, chat_id=CHAT, static_origin=ORIGIN, port=0,
                                   base_dir=base, clock=lambda: NOW, max_age_s=3600,
                                   public_url_provider=lambda: "https://api.exemplo.test",
                                   heartbeat_s=0.05)
        server.start()
        # `httpd.shutdown()` trava para sempre sem um `serve_forever()` rodando (o Event interno
        # so e sinalizado dentro do loop) — mesmo padrao de ServerTests.setUp.
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            prazo = time.time() + 2.0
            while time.time() < prazo and not (base / hp.STATUS_FILE).exists():
                time.sleep(0.01)
            dados = json.loads((base / hp.STATUS_FILE).read_text(encoding="utf-8"))
            self.assertEqual(dados["public_url"], "https://api.exemplo.test")
            self.assertEqual(dados["ts"], NOW)
            self.assertEqual(dados["pid"], os.getpid())
        finally:
            server.stop()
        self.assertTrue(server._parar.is_set())
        vivas = [t for t in threading.enumerate() if t.name == "miniapp-heartbeat" and t.is_alive()]
        prazo = time.time() + 1.0
        while vivas and time.time() < prazo:
            time.sleep(0.02)
            vivas = [t for t in threading.enumerate() if t.name == "miniapp-heartbeat" and t.is_alive()]
        self.assertEqual(vivas, [])

    def test_heartbeat_reescreve_com_url_atual(self):
        from suite_core.miniapp import health_probe as hp
        base = Path(tempfile.mkdtemp(prefix="miniapp-hb2-"))
        urls = iter(["https://a.test", "https://b.test", "https://b.test", "https://b.test"])
        server = srv.MiniAppServer(bot_token=TOKEN, chat_id=CHAT, static_origin=ORIGIN, port=0,
                                   base_dir=base, clock=lambda: NOW, max_age_s=3600,
                                   public_url_provider=lambda: next(urls, "https://b.test"),
                                   heartbeat_s=0.05)
        server.start()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            prazo = time.time() + 2.0
            while time.time() < prazo:
                dados = hp.read_status(base)
                if dados.get("public_url") == "https://b.test":
                    break
                time.sleep(0.01)
            self.assertEqual(hp.read_status(base).get("public_url"), "https://b.test")
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)


class RelayPipelineTests(ServerTests):
    """Rodada 10, Fase 8: o relay entre hosts tem pipeline proprio e nao abre o do dono."""

    def setUp(self):
        super().setUp()
        self.vistos = []

        def relay(caminho, corpo):
            self.vistos.append((caminho, corpo))
            return (200, {"ok": True, "eco": corpo.get("x")}) if corpo.get("x") == "valido" else (404, {})
        self.server.set_relay_handler(relay)

    def test_relay_valido_passa_sem_origin_nem_initdata(self):
        status, headers, corpo = self._req("POST", "/v1/relay/message", body={"x": "valido"})
        self.assertEqual((status, corpo), (200, {"ok": True, "eco": "valido"}))
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_relay_recusado_e_404_vazio(self):
        status, _h, corpo = self._req("POST", "/v1/relay/message", body={"x": "outro"})
        self.assertEqual((status, corpo), (404, None))

    def test_corpo_grande_ou_vazio_404_sem_chamar_o_handler(self):
        status, _h, _c = self._req("POST", "/v1/relay/message", body={"x": "a" * 20000})
        self.assertEqual(status, 404)
        status, _h, _c = self._req("POST", "/v1/relay/message")
        self.assertEqual(status, 404)
        self.assertEqual(self.vistos, [])

    def test_relay_nao_libera_rotas_do_dono(self):
        # Sem Origin e initData, o resto da API continua fechado.
        status, _h, _c = self._req("POST", srv.ROUTE_PREFIX + "sessions-new", body={"x": "valido"})
        self.assertEqual(status, 403)

    def test_sem_handler_registrado_404(self):
        self.server.set_relay_handler(None)
        status, _h, _c = self._req("POST", "/v1/relay/accept", body={"x": "valido"})
        self.assertEqual(status, 404)
