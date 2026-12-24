"""API local do painel (GATE-20261223-16): so este computador, so com a chave da suite, lista fechada."""
import hashlib
import hmac
import http.client
import json
import tempfile
import shutil
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

from suite_core import config_registry as reg
from suite_core.miniapp import local_api as la

KEY = "k" * 64
NOW = 1_800_000_000.0


class LocalApiTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="local-api-"))
        self.logs = []
        self.server = la.LocalApi(base_dir=self.base, key=lambda: KEY, clock=lambda: NOW, log=self.logs.append)
        self.port = self.server.start()
        self.addCleanup(self.server.stop)

    def req(self, method="GET", path=la.ROUTE_CONFIG, body=None, *, nonce="ab" * 16, ts=NOW, key=KEY,
            headers=None, signed_path=None, host=None):
        dados = json.dumps(body).encode() if body is not None else b""
        texto = "|".join([la.DOMAIN, str(self.port), method, signed_path or path, str(int(ts * 1000)), nonce,
                          hashlib.sha256(dados).hexdigest()])
        cab = {la.H_TS: str(int(ts * 1000)), la.H_NONCE: nonce,
               la.H_MAC: hmac.new(key.encode(), texto.encode(), hashlib.sha256).hexdigest(), **(headers or {})}
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        con.putrequest(method, path, skip_host=True)
        con.putheader("Host", host or f"127.0.0.1:{self.port}")
        for nome, valor in {"Content-Length": str(len(dados)), **cab}.items():
            con.putheader(nome, valor)
        con.endheaders(dados)
        resp = con.getresponse()
        bruto = resp.read()
        con.close()
        return resp, bruto

    def test_assinado_le_a_configuracao_e_a_resposta_vem_assinada(self):
        resp, bruto = self.req()
        self.assertEqual(resp.status, 200)
        itens = json.loads(bruto)["settings"]
        self.assertIn("GATEKEEPER_NOTIFY_COMPLETION", [i["key"] for i in itens])
        texto = "|".join([la.DOMAIN_REPLY, "ab" * 16, "200", hashlib.sha256(bruto).hexdigest()])
        self.assertEqual(resp.headers[la.H_MAC], hmac.new(KEY.encode(), texto.encode(), hashlib.sha256).hexdigest())

    def test_recusas_sem_corpo(self):
        casos = {
            "chave errada": dict(key="x" * 64),
            "velho": dict(ts=NOW - la.MAX_AGE_S - 1),
            "futuro": dict(ts=NOW + la.MAX_AGE_S + 1),
            "nonce torto": dict(nonce="zz"),
            "outra rota assinada": dict(signed_path=la.ROUTE_HOME),
            "origin": dict(headers={"Origin": "https://exemplo.test"}),
            "host": dict(host="evil.test"),
            "host com outra porta": dict(host="127.0.0.1:1"),
        }
        for nome, caso in casos.items():
            with self.subTest(nome):
                resp, bruto = self.req(**caso)
                self.assertEqual((resp.status, bruto), (404, b""))

    def test_repetir_o_pedido_e_recusado(self):
        self.assertEqual(self.req()[0].status, 200)
        self.assertEqual(self.req()[0].status, 404)

    def test_corpo_grande_e_rota_desconhecida(self):
        self.assertEqual(self.req("POST", la.ROUTE_CONFIG, {"key": "x" * 9000})[0].status, 404)
        self.assertEqual(self.req("GET", "/v1/panel/outra", nonce="cd" * 16)[0].status, 404)

    def test_escrita_so_da_lista_fechada(self):
        with mock.patch("suite_core.settings_writer.set_key") as grava:
            for i, chave in enumerate(("GOVERNOR_ENABLED", "GATEKEEPER_AUTO_FLOOR", "GATEKEEPER_REMOTE_MODE",
                                       "GATEKEEPER_MINIAPP_SPAWN", "GATEKEEPER_GEMINI_API_KEY",
                                       "GATEKEEPER_OPENAI_BASE_URL", "GATEKEEPER_TIMEOUT", "INEXISTENTE")):
                resp, _ = self.req("POST", la.ROUTE_CONFIG, {"key": chave, "value": "x"}, nonce=f"{i:032x}")
                self.assertEqual(resp.status, 403, chave)
            grava.assert_not_called()
            grava.return_value = mock.Mock(ok=True, key="GATEKEEPER_LIVE", detail="", needs_restart=False, shadowed=False)
            resp, _ = self.req("POST", la.ROUTE_CONFIG, {"key": "GATEKEEPER_LIVE", "value": "true"}, nonce="ef" * 16)
            self.assertEqual(resp.status, 200)
            self.assertEqual(grava.call_args.args, ("GATEKEEPER_LIVE", "true"))

    def test_lista_fechada_nao_tem_chave_sensivel(self):
        for chave in la.writable():
            s = reg.SETTINGS[chave]
            self.assertTrue(s.remote_editable and s.sensitivity == "normal", chave)
            self.assertNotRegex(chave, r"^GOVERNOR_|FLOOR|MODE$|SPAWN|KEY|URL|TOKEN|MINIAPP")

    def test_motivo_e_do_pedido_da_propria_sessao(self):
        abertos = [{"id": "c1", "kind": "permission", "sessionId": "s2"},
                   {"id": "c2", "kind": "permission", "sessionId": "s1"}]
        cartas = {"c1": {"payload": {"tool": "Bash", "reason": "de outra", "input_hash": "h"}},
                  "c2": {"payload": {"tool": "Bash", "reason": "apaga\na pasta", "tier": "high", "input_hash": "h"}}}
        with mock.patch("suite_core.miniapp.decision_inbox.list_open", return_value=abertos), \
                mock.patch("suite_core.miniapp.decision_inbox.read", side_effect=cartas.get):
            _, bruto = self.req("POST", la.ROUTE_WHY, {"sid": "s1", "tool": "Bash", "inputHash": "h"})
            self.assertEqual(json.loads(bruto), {"ok": True, "reason": "apaga a pasta", "tier": "high"})
            for i, corpo in enumerate(({"sid": "s1", "tool": "Edit", "inputHash": "h"},
                                       {"sid": "s1", "tool": "Bash", "inputHash": "outro"}, {"sid": "s1", "tool": "Bash"})):
                _, bruto = self.req("POST", la.ROUTE_WHY, corpo, nonce=f"{i:032x}")
                self.assertEqual(json.loads(bruto)["reason"], "")

    def test_metodo_estranho_e_tamanho_torto_dao_a_mesma_recusa(self):
        for i, (metodo, cab) in enumerate((("PUT", {}), ("OPTIONS", {}), ("GET", {"Content-Length": "\xb2"}))):
            with self.subTest(metodo):
                resp, bruto = self.req(metodo, nonce=f"{i:032x}", headers=cab)
                self.assertEqual((resp.status, bruto), (404, b""))
        self.assertEqual(self.logs, [])

    def test_conexoes_paradas_tem_teto(self):
        import socket
        presas = [socket.create_connection(("127.0.0.1", self.port)) for _ in range(la.MAX_CONNECTIONS)]
        time.sleep(0.3)
        extra = socket.create_connection(("127.0.0.1", self.port), timeout=3)
        try:
            self.assertEqual(extra.recv(1), b"")
        except ConnectionError:
            pass
        for s in (*presas, extra):
            s.close()
        time.sleep(0.3)
        self.assertEqual(self.req()[0].status, 200)

    def test_porta_propria_anunciada_e_apagada_ao_parar(self):
        anuncio = json.loads((self.base / la.PORT_FILE).read_text(encoding="utf-8"))
        self.assertEqual(anuncio["port"], self.port)
        self.server.stop()
        self.assertFalse((self.base / la.PORT_FILE).exists())

    def test_sem_chave_da_suite_nada_responde(self):
        self.server._key = lambda: None
        self.assertEqual(self.req()[0].status, 404)

    def test_limite_por_minuto(self):
        for i in range(la.LIMIT_PER_MIN):
            self.server._bucket.permitir()
        self.assertEqual(self.req()[0].status, 404)

    def test_erro_do_handler_e_generico(self):
        with mock.patch.dict(self.server._routes, {("GET", la.ROUTE_CONFIG): lambda c: 1 / 0}):
            resp, bruto = self.req()
        self.assertEqual((resp.status, json.loads(bruto)), (500, {"ok": False}))


@unittest.skipUnless(shutil.which("node"), "node ausente")
class InputHashTests(unittest.TestCase):
    def test_o_mod_e_o_guardiao_resumem_a_entrada_igual(self):
        from suite_core.miniapp.decision_inbox import input_hash
        raiz = Path(__file__).resolve().parent.parent
        entrada = {"command": "echo \"olá\"\n", "z": [1, True, None, {"b": 2, "a": "é"}], "a": {}}
        codigo = (f"import {{ canonical }} from {json.dumps((raiz / 'mods/gatekeeper-session/hooks/panel.mjs').as_uri())};"
                  "import {createHash} from 'node:crypto';"
                  f"console.log(createHash('sha256').update(canonical({json.dumps(entrada)})).digest('hex'))")
        saida = subprocess.run(["node", "--input-type=module", "-e", codigo], capture_output=True, text=True, timeout=60)
        self.assertEqual(saida.stdout.strip(), input_hash(entrada), saida.stderr)


@unittest.skipUnless(shutil.which("node"), "node ausente")
class RealClientTests(unittest.TestCase):
    def test_o_mod_le_e_recebe_recusa_do_servidor_de_verdade(self):
        base = Path(tempfile.mkdtemp(prefix="painel-"))
        servidor = la.LocalApi(base_dir=base / "gatekeeper-suite", key=lambda: KEY, clock=time.time)
        servidor.start()
        self.addCleanup(servidor.stop)
        cliente = Path(__file__).resolve().parent.parent / "tests-node" / "helpers" / "panel_client.mjs"

        def chama(chave, passos):
            saida = subprocess.run(["node", str(cliente), str(base), chave], input=json.dumps(passos), text=True,
                                   capture_output=True, encoding="utf-8", timeout=60)
            self.assertEqual(saida.returncode, 0, saida.stderr)
            return json.loads(saida.stdout)

        lida, negada = chama(KEY, [{"method": "GET", "name": "config"},
                                   {"method": "POST", "name": "config", "body": {"key": "GOVERNOR_ENABLED", "value": "não"}}])
        self.assertTrue(lida["data"]["settings"])
        self.assertEqual((negada["status"], negada["data"]["code"]), (403, "not_writable"))
        self.assertEqual(chama("z" * 64, [{"method": "GET", "name": "config"}]), [{"error": "bad_reply"}])
        servidor.stop()
        self.assertEqual(chama(KEY, [{"method": "GET", "name": "config"}]), [{"error": "off"}])


class PublicPortTests(unittest.TestCase):
    def test_a_porta_do_tunel_nao_tem_rotas_do_painel(self):
        from suite_core.miniapp import api_server, routes, routes_read, routes_sessions
        s = api_server.MiniAppServer(bot_token="1:x", chat_id="1", static_origin="https://a.test", port=0,
                                     base_dir=Path(tempfile.mkdtemp()))
        routes_read.register(s)
        routes.register_all(s, authorized_chat_id="1")
        routes_sessions.register_all(s)
        self.assertFalse([r for _, r in [*s._rotas, *s._prefixos] if "panel" in r])


if __name__ == "__main__":
    unittest.main()
