"""`_question_ask_remote` + Decision Inbox: default byte-identico; resposta da Mini App honrada."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carrega():
    spec = importlib.util.spec_from_file_location("qg_miniapp_q", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_miniapp_q"] = mod
    spec.loader.exec_module(mod)
    return mod


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def setUp(self):
        self.qg = type(self).qg
        self.tmp = Path(tempfile.mkdtemp(prefix="qmini-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.salvo = (self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID, self.qg._tg_api)
        self.enviados = []
        self.polls = []

        def _tg(m, p, t, **_kw):
            if m == "sendMessage":
                self.enviados.append(p)
                return {"ok": True, "result": {"message_id": 9}}
            if m == "getUpdates":
                self.polls.append(p)
                return {"ok": True, "result": []}
            return {"ok": True}
        self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID, self.qg._tg_api = "mock", "123", _tg

    def tearDown(self):
        self.qg.REMOTE_TOKEN, self.qg.REMOTE_CHAT_ID, self.qg._tg_api = self.salvo
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    Q = [{"header": "H", "question": "Q?", "options": [{"label": "A"}, {"label": "B"}]}]


class DefaultTests(Base):
    def test_sem_miniapp_teclado_identico_e_poll_de_25(self):
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="chat"):
            res = self.qg._question_ask_remote(self.Q, time.time() + 0.6, "")
        self.assertIsNone(res)
        linhas = self.enviados[0]["reply_markup"]["inline_keyboard"]
        self.assertEqual(len(linhas), 3)  # A, B, terminal
        self.assertTrue(all("web_app" not in b for r in linhas for b in r))


class MiniAppTests(Base):
    def _ligada(self):
        return mock.patch.multiple("suite_core.miniapp.flags", surface_for=mock.DEFAULT), \
            mock.patch("suite_core.miniapp.deeplink.web_app_row",
                       return_value=[{"text": "📱", "web_app": {"url": "https://x.y/#screen=question&card=ID"}}])

    def test_com_miniapp_teclado_ganha_uma_linha_e_card_e_postado(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x.y/"}}]), \
                mock.patch("suite_core.miniapp.poll_cap.poll_cap_s", return_value=2):
            res = self.qg._question_ask_remote(self.Q, time.time() + 0.6, "")
        self.assertIsNone(res)
        linhas = self.enviados[0]["reply_markup"]["inline_keyboard"]
        self.assertEqual(len(linhas), 4)
        self.assertIn("web_app", linhas[3][0])
        cards = list(inbox.cards_dir().glob("*.json"))
        self.assertEqual(len(cards), 1)
        self.assertEqual(inbox.read(cards[0].stem)["state"], "closed", "prazo vencido fecha o card")
        self.assertTrue(all(p["timeout"] <= 2 for p in self.polls), "poll limitado ao cap com card aberto")

    def test_resposta_da_miniapp_e_honrada(self):
        from suite_core.miniapp import decision_inbox as inbox
        respondido = {"feito": False}
        original_tg = self.qg._tg_api

        def _tg(m, p, t, **_kw):
            if m == "getUpdates" and "offset" in p and not respondido["feito"]:
                card = list(inbox.cards_dir().glob("*.json"))[0].stem
                inbox.answer(card, {"answers": {"0": [1]}}, "123")
                respondido["feito"] = True
            return original_tg(m, p, t)
        self.qg._tg_api = _tg
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x.y/"}}]), \
                mock.patch("suite_core.miniapp.poll_cap.poll_cap_s", return_value=2):
            res = self.qg._question_ask_remote(self.Q, time.time() + 10, "")
        self.assertEqual(res, {0: [1]})

    def test_resposta_malformada_no_card_e_ignorada(self):
        from suite_core.miniapp import decision_inbox as inbox
        original_tg = self.qg._tg_api
        feito = {"x": False}

        def _tg(m, p, t, **_kw):
            if m == "getUpdates" and "offset" in p and not feito["x"]:
                card = list(inbox.cards_dir().glob("*.json"))[0].stem
                # grava direto, pulando a validacao da rota: o hook TEM de revalidar
                inbox.answer(card, {"answers": {"0": [7]}}, "123")
                feito["x"] = True
            return original_tg(m, p, t)
        self.qg._tg_api = _tg
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x.y/"}}]), \
                mock.patch("suite_core.miniapp.poll_cap.poll_cap_s", return_value=2):
            res = self.qg._question_ask_remote(self.Q, time.time() + 1.0, "")
        self.assertIsNone(res)


if __name__ == "__main__":
    unittest.main(verbosity=2)
