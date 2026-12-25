"""Rota `changes`: versao por secao, barata, sem falso "mudou" e sem mudanca perdida."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import changes, overview, routes, routes_read  # noqa: E402
from suite_core.miniapp import decision_inbox as inbox  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

V = VerifiedInitData(user_id=1, auth_date=1)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="changes-"))
        limpo = {k: v for k, v in os.environ.items() if not k.startswith(("GATEKEEPER_", "GOVERNOR_"))}
        self.env = mock.patch.dict(os.environ, {**limpo, "CLAUDE_CONFIG_DIR": str(self.tmp)}, clear=True)
        self.env.start()
        self.agora = 1_800_000_000.0
        self.relogio = mock.patch.object(changes, "_now", lambda: self.agora)
        self.relogio.start()
        changes.reset_cache()
        overview.reset_cache()

    def tearDown(self):
        self.relogio.stop()
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ver(self, **q):
        status, corpo = changes.changes_handler(V, q)
        self.assertEqual(status, 200)
        return corpo

    def sessao(self, sid="s1", status="idle", **extra):
        pasta = self.tmp / "sessions"
        pasta.mkdir(exist_ok=True)
        (pasta / f"{sid}.json").write_text(json.dumps({
            "pid": os.getpid(), "sessionId": sid, "cwd": "C:\\p\\projeto", "kind": "interactive",
            "entrypoint": "cli", "status": status, "startedAt": 1000, **extra}), encoding="utf-8")
        changes.reset_cache()


class ContratoTests(Base):
    def test_sem_since_devolve_as_secoes_basicas(self):
        corpo = self.ver()
        self.assertEqual(set(corpo["versions"]), {"home", "actions", "status", "config"})
        self.assertEqual(set(corpo["changed"]), set(corpo["versions"]))

    def test_so_calcula_o_que_a_tela_pede(self):
        with mock.patch.object(changes, "_home", side_effect=AssertionError("nao pedida")):
            corpo = self.ver(since="config:")
        self.assertEqual(list(corpo["versions"]), ["config"])

    def test_secao_igual_nao_aparece_em_changed(self):
        v = self.ver(since="config:")["versions"]["config"]
        self.assertEqual(self.ver(since="config:" + v)["changed"], [])

    def test_entrada_torta_e_ignorada(self):
        for ruim in ("nada:1", "::::", "config" * 500, "../../x:1", ",,,"):
            self.assertEqual(self.ver(since=ruim)["changed"], [], ruim[:20])

    def test_secao_ilegivel_some_em_vez_de_derrubar_as_outras(self):
        with mock.patch.dict(changes._SECOES, {"home": mock.Mock(side_effect=OSError("x"))}):
            corpo = self.ver(since="home:,config:")
        self.assertEqual(list(corpo["versions"]), ["config"])


class SecoesTests(Base):
    def test_config_muda_quando_o_arquivo_muda(self):
        v = self.ver(since="config:")["versions"]["config"]
        (self.tmp / "settings.json").write_text('{"env": {}}', encoding="utf-8")
        self.assertEqual(self.ver(since="config:" + v)["changed"], ["config"])

    def test_actions_muda_com_card_novo_e_com_prazo_vencido(self):
        v0 = self.ver(since="actions:")["versions"]["actions"]
        inbox.post_card("question", {}, [["x"]], 60.0, clock=lambda: self.agora)
        v1 = self.ver(since="actions:" + v0)
        self.assertEqual(v1["changed"], ["actions"])
        self.agora += 61  # vence sem nenhum arquivo mudar
        self.assertEqual(self.ver(since="actions:" + v1["versions"]["actions"])["changed"], ["actions"])

    def test_actions_nao_rele_card_que_nao_mudou(self):
        for _ in range(5):
            inbox.post_card("question", {}, [["x"]], 60.0, clock=lambda: self.agora)
        self.ver(since="actions:")
        with mock.patch.object(inbox, "_ler", side_effect=AssertionError("releu")):
            self.ver(since="actions:")

    def test_home_muda_com_estado_da_sessao_e_ignora_o_resto(self):
        self.sessao()
        v = self.ver(since="home:")["versions"]["home"]
        self.assertEqual(self.ver(since="home:" + v)["changed"], [])
        self.sessao(status="busy")
        self.assertEqual(self.ver(since="home:" + v)["changed"], ["home"])

    def test_card_decidido_fora_muda_a_secao_card(self):
        c = inbox.post_card("question", {}, [["x"]], 60.0, clock=lambda: self.agora)
        v = self.ver(since="card:", card=c.id)["versions"]["card"]
        self.assertEqual(self.ver(since="card:" + v, card=c.id)["changed"], [])
        inbox.answer(c.id, {"answers": {}}, "1", clock=lambda: self.agora)
        self.assertEqual(self.ver(since="card:" + v, card=c.id)["changed"], ["card"])

    def test_card_e_live_sem_alvo_valido_nao_abrem_caminho(self):
        for alvo in ("", "..", "../../settings", "nao-existe-aqui-nada"):
            corpo = self.ver(since="card:,live:", card=alvo, session=alvo)
            self.assertEqual(set(corpo["versions"]), {"card", "live"})

    def test_live_muda_quando_o_transcript_cresce(self):
        self.sessao()
        pasta = self.tmp / "projects" / "p"
        pasta.mkdir(parents=True)
        arq = pasta / "s1.jsonl"
        arq.write_text("{}\n", encoding="utf-8")
        v = self.ver(since="live:", session="s1")["versions"]["live"]
        self.assertEqual(self.ver(since="live:" + v, session="s1")["changed"], [])
        with open(arq, "a", encoding="utf-8") as f:
            f.write("{}\n")
        self.assertEqual(self.ver(since="live:" + v, session="s1")["changed"], ["live"])


class RegistroTests(Base):
    class Srv:
        def __init__(self):
            self.rotas, self.pref = {}, {}

        def add_route(self, m, p, h):
            self.rotas[(m, p)] = h

        def add_prefix_route(self, m, p, h):
            self.pref[(m, p)] = h

        def wrap_route(self, m, p, f):
            alvo = self.pref if (m, p) in self.pref else self.rotas
            alvo[(m, p)] = f(alvo[(m, p)])

    def test_resposta_da_secao_leva_a_versao_lida_antes_dos_dados(self):
        s = self.Srv()
        routes_read.register(s)
        routes.register_all(s, authorized_chat_id="1")
        overview.register(s)
        from suite_core.miniapp import routes_decisions, routes_sessions
        routes_decisions.register(s)
        routes_sessions.register_all(s)
        changes.register(s)
        for rota, secao in ((routes.ROUTE_PENDING, "actions"), (routes_read.ROUTE_CONFIG, "config"),
                            (routes.ROUTE_DASHBOARD, "home"), (overview.ROUTE_OVERVIEW, "status")):
            _st, corpo = s.rotas[("GET", rota)](V, {})
            self.assertEqual(self.ver(since=f"{secao}:{corpo['version']}")["changed"], [], secao)
        c = inbox.post_card("question", {}, [["x"]], 60.0, clock=lambda: self.agora)
        _st, corpo = s.pref[("GET", routes.ROUTE_CARDS_PREFIX)](V, {}, c.id)
        self.assertEqual(self.ver(since="card:" + corpo["version"], card=c.id)["changed"], [])
        self.assertIn(("GET", changes.ROUTE_CHANGES), s.rotas)


if __name__ == "__main__":
    unittest.main(verbosity=2)
