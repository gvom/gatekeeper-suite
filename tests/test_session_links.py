"""Links entre sessões (Rodada 10, Fase 8).

Baseline: não havia como uma sessão falar com outra pelo gatekeeper. As rotas e o relay não
existiam.
"""
import json
import os
import secrets
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import session_links as sl  # noqa: E402
from suite_core.miniapp import routes_sessions  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

VERIFIED = VerifiedInitData(user_id=1, auth_date=1)


def registra_viva(base: Path, sid: str) -> None:
    pasta = base / "sessions"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{sid}.json").write_text(json.dumps({
        "pid": os.getpid(), "sessionId": sid, "cwd": "C:\\p", "kind": "interactive",
        "entrypoint": "cli", "status": "idle", "startedAt": 1, "name": "nome-" + sid}),
        encoding="utf-8")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="links-"))
        self.env = dict(os.environ)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        (self.tmp / "gatekeeper_secret.key").write_text("e" * 64, encoding="utf-8")
        sl._nonces.clear()
        sl._por_link.clear()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp)

    def link_remoto(self, **extra):
        link = {"id": "r1", "kind": "remote", "local_sid": "s1", "peer_sid": "p1",
                "peer_url": "https://peer.example", "peer_name": "backend",
                "secret": "c" * 64, "active": True, "created": 1}
        link.update(extra)
        sl.save(link)
        return link

    def mensagem(self, link, texto="oi", ts=None, nonce=None):
        ts = int(1_000_000 * 1000) if ts is None else ts
        nonce = nonce or secrets.token_hex(16)
        return {"id": link["id"], "ts": ts, "nonce": nonce, "from_sid": link["peer_sid"],
                "text": texto, "mac": sl.relay_mac(link["secret"], link["id"], ts, nonce,
                                                   link["peer_sid"], texto)}


class LocalTests(_Base):
    def test_criar_listar_fechar_sem_vazar_segredo(self):
        registra_viva(self.tmp, "a")
        registra_viva(self.tmp, "b")
        st, corpo = routes_sessions.links_create(VERIFIED, {"a": "a", "b": "b"})
        self.assertEqual(st, 200)
        link_id = corpo["link"]["id"]
        self.assertEqual(routes_sessions.links_create(VERIFIED, {"a": "b", "b": "a"})[1]["link"]["id"],
                         link_id)
        _st, lista = routes_sessions.links_list(VERIFIED, {})
        self.assertEqual([l["id"] for l in lista["links"]], [link_id])
        routes_sessions.links_close(VERIFIED, {}, link_id)
        self.assertEqual(routes_sessions.links_list(VERIFIED, {})[1]["links"], [])

    def test_sessao_fechada_ou_igual(self):
        registra_viva(self.tmp, "a")
        self.assertEqual(routes_sessions.links_create(VERIFIED, {"a": "a", "b": "morta"})[0], 404)
        with self.assertRaises(sl.LinkError):
            sl.create_local("a", "a")


class RelayMensagemTests(_Base):
    def setUp(self):
        super().setUp()
        self.entregues = []

    def entrega(self, sid, kind, texto, extra=None):
        self.entregues.append((sid, kind, texto, extra))

    def envia(self, corpo, agora=1_000_000.0):
        return sl.relay_message(corpo, clock=lambda: agora, deliver=self.entrega)

    def test_mensagem_valida_vai_para_o_inbox_da_sessao_local(self):
        link = self.link_remoto()
        self.assertTrue(self.envia(self.mensagem(link, "terminei")))
        self.assertEqual(self.entregues, [("s1", "link", "terminei", {"from": "backend", "link": "r1"})])

    def test_recusas(self):
        link = self.link_remoto()
        ruins = [dict(self.mensagem(link), mac="0" * 64),
                 dict(self.mensagem(link), text="adulterado"),
                 dict(self.mensagem(link), from_sid="outro"),
                 self.mensagem(link, ts=int((1_000_000 - 120) * 1000)),
                 dict(self.mensagem(link), id="../x"),
                 dict(self.mensagem(link), nonce="curto")]
        for corpo in ruins:
            self.assertFalse(self.envia(corpo), corpo)
        self.assertEqual(self.entregues, [])

    def test_replay_e_recusado(self):
        corpo = self.mensagem(self.link_remoto())
        self.assertTrue(self.envia(corpo))
        self.assertFalse(self.envia(corpo))

    def test_link_fechado_nao_entrega(self):
        link = self.link_remoto(active=False)
        self.assertFalse(self.envia(self.mensagem(link)))

    def test_bucket_por_link(self):
        link = self.link_remoto()
        aceitas = sum(self.envia(self.mensagem(link)) for _ in range(sl.RELAY_PER_LINK_PER_MIN + 3))
        self.assertEqual(aceitas, sl.RELAY_PER_LINK_PER_MIN)


class ConviteTests(_Base):
    def test_pareamento_ida_e_volta_entre_dois_hosts(self):
        """Host A convida, host B aceita; os dois guardam o mesmo id e segredo."""
        dir_a, dir_b = self.tmp / "A", self.tmp / "B"
        os.environ["CLAUDE_CONFIG_DIR"] = str(dir_a)
        codigo = sl.create_invite("sa", "https://a.example")

        def post_para_a(url, corpo):
            self.assertEqual(url, "https://a.example/v1/relay/accept")
            os.environ["CLAUDE_CONFIG_DIR"] = str(dir_a)
            status, resp = sl.relay_dispatch("/v1/relay/accept", corpo)
            os.environ["CLAUDE_CONFIG_DIR"] = str(dir_b)
            return resp if status == 200 else None

        os.environ["CLAUDE_CONFIG_DIR"] = str(dir_b)
        lado_b = sl.accept_invite(codigo, "sb", "https://b.example", post=post_para_a)
        os.environ["CLAUDE_CONFIG_DIR"] = str(dir_a)
        lado_a = sl.load(lado_b["id"])
        self.assertEqual((lado_a["local_sid"], lado_a["peer_sid"]), ("sa", "sb"))
        self.assertEqual((lado_b["local_sid"], lado_b["peer_sid"]), ("sb", "sa"))
        self.assertEqual(lado_a["secret"], lado_b["secret"])
        self.assertEqual(lado_a["peer_url"], "https://b.example")

    def test_convite_de_uso_unico_e_com_validade(self):
        codigo = sl.create_invite("sa", "https://a.example", clock=lambda: 0.0)
        token = sl.decode_invite(codigo)["token"]
        self.assertEqual(sl.consume_invite(token, clock=lambda: 1.0), "sa")
        self.assertIsNone(sl.consume_invite(token, clock=lambda: 2.0))
        codigo = sl.create_invite("sa", "https://a.example", clock=lambda: 0.0)
        token = sl.decode_invite(codigo)["token"]
        self.assertIsNone(sl.consume_invite(token, clock=lambda: sl.INVITE_TTL_S + 1))

    def test_sem_url_publica_nao_gera_convite(self):
        with self.assertRaises(sl.LinkError):
            sl.create_invite("sa", "http://inseguro")

    def test_fechar_avisa_o_outro_lado_assinado(self):
        link = self.link_remoto()
        enviados = []
        sl.close_remote(link["id"], post=lambda url, corpo: enviados.append((url, corpo)) or {"ok": True})
        url, corpo = enviados[0]
        self.assertEqual(url, "https://peer.example/v1/relay/close")
        self.assertFalse(sl.load("r1")["active"])
        self.link_remoto()
        self.assertTrue(sl.relay_close(corpo, clock=lambda: corpo["ts"] / 1000.0))
        self.assertFalse(sl.load("r1")["active"])

    def test_dispatch_404_uniforme(self):
        for caminho, corpo in (("/v1/relay/accept", {"t": "x"}), ("/v1/relay/message", {}),
                               ("/v1/relay/close", {"id": "nao"}), ("/v1/relay/outra", {})):
            self.assertEqual(sl.relay_dispatch(caminho, corpo), (404, {}))
