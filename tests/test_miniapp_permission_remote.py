"""Permissao remota + Mini App (6d): teclado aditivo, card, decisao do card passa pelo CAS."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carrega():
    spec = importlib.util.spec_from_file_location("qg_miniapp_perm", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_miniapp_perm"] = mod
    spec.loader.exec_module(mod)
    return mod


class KeyboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def test_sem_card_teclado_identico(self):
        kb = self.qg._permission_keyboard("abcd1234")
        callbacks = [b["callback_data"] for b in kb["inline_keyboard"][0]]
        self.assertEqual(callbacks, ["a:abcd1234", "d:abcd1234", "l:abcd1234"])
        self.assertTrue(all("web_app" not in b for r in kb["inline_keyboard"] for b in r))

    def test_com_card_ultima_linha_e_web_app(self):
        with mock.patch("suite_core.miniapp.deeplink.web_app_row",
                        return_value=[{"text": "📱", "web_app": {"url": "https://x/#screen=permission&card=C"}}]):
            kb = self.qg._permission_keyboard("abcd1234", card_id="C" * 20)
        self.assertIn("web_app", kb["inline_keyboard"][-1][0])
        callbacks = [b["callback_data"] for b in kb["inline_keyboard"][0]]
        self.assertEqual(callbacks, ["a:abcd1234", "d:abcd1234", "l:abcd1234"])


class CardHelpersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carrega()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="perm-mini-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_flag_chat_nao_posta_card(self):
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="chat"):
            resultado = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        self.assertEqual(resultado, "")

    def test_flag_miniapp_posta_card_com_opcoes_adl(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n0nce", "texto redigido", "Bash", "high", "motivo")
        self.assertTrue(cid)
        card = inbox.read(cid)
        self.assertEqual(card["options"], ["a", "d", "l"])
        self.assertEqual(card["payload"]["nonce"], "n0nce")
        self.assertEqual(card["payload"]["tool"], "Bash")

    def test_payload_inclui_estado_autonomo_atual(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
             mock.patch.object(self.qg, "_is_autonomous", return_value=True), \
             mock.patch.object(self.qg, "_auto_floor", return_value="balanced"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r", session_id="sid1")
        card = inbox.read(cid)
        self.assertEqual(card["payload"]["auto"], True)
        self.assertEqual(card["payload"]["floor"], "balanced")

    def test_payload_sem_session_id_usa_estado_padrao(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        card = inbox.read(cid)
        self.assertEqual(card["payload"]["auto"], False)

    def test_take_devolve_so_codigos_validos(self):
        from suite_core.miniapp import decision_inbox as inbox
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid = self.qg._miniapp_permission_card("n", "t", "Bash", "high", "r")
        inbox.answer(cid, {"decision": "X"}, "1")
        self.assertEqual(self.qg._miniapp_take_permission(cid), "")
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"):
            cid2 = self.qg._miniapp_permission_card("n2", "t", "Bash", "high", "r")
        inbox.answer(cid2, {"decision": "d"}, "1")
        self.assertEqual(self.qg._miniapp_take_permission(cid2), "d")
        self.assertEqual(self.qg._miniapp_take_permission(""), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
