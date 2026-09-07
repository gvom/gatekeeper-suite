from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from governor import config_trigger as ct  # noqa: E402


class MenuButtonTests(unittest.TestCase):
    def _t(self):
        chamadas = []
        def transporte(metodo, params, timeout):
            chamadas.append((metodo, params))
            return {"ok": True}
        return transporte, chamadas

    def test_ligada_publica_web_app(self):
        t, chamadas = self._t()
        with mock.patch.object(ct, "_enabled", return_value=True), \
                mock.patch.object(ct, "_authorized_chat", return_value="123"), \
                mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True), \
                mock.patch("suite_core.miniapp.flags.static_url", return_value="https://p/"), \
                mock.patch("suite_core.miniapp.deeplink.build_url",
                           return_value="https://p/#screen=home&card=&api=") as bu:
            self.assertTrue(ct.register_menu_button(t))
        bu.assert_called_once_with("home")
        self.assertEqual(chamadas, [("setChatMenuButton", {
            "chat_id": "123",
            "menu_button": {"type": "web_app", "text": "Mini App",
                            "web_app": {"url": "https://p/#screen=home&card=&api="}}})])

    def test_desligada_restaura_default(self):
        t, chamadas = self._t()
        with mock.patch.object(ct, "_enabled", return_value=True), \
                mock.patch.object(ct, "_authorized_chat", return_value="123"), \
                mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False):
            self.assertTrue(ct.register_menu_button(t))
        self.assertEqual(chamadas, [("setChatMenuButton", {"chat_id": "123", "menu_button": {"type": "default"}})])

    def test_sem_remoto_nao_chama(self):
        t, chamadas = self._t()
        with mock.patch.object(ct, "_enabled", return_value=False):
            self.assertFalse(ct.register_menu_button(t))
        self.assertEqual(chamadas, [])

    def test_transporte_explode_devolve_false(self):
        def t(*a, **k):
            raise RuntimeError("x")
        with mock.patch.object(ct, "_enabled", return_value=True), \
                mock.patch.object(ct, "_authorized_chat", return_value="123"), \
                mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False):
            self.assertFalse(ct.register_menu_button(t))


class MonitorPublicaTests(unittest.TestCase):
    def test_publicar_menu_chama_os_dois(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("governor.config_trigger.register_commands", return_value=True) as rc, \
                mock.patch("governor.config_trigger.register_menu_button", return_value=True) as rmb, \
                mock.patch.object(mon, "_log"):
            self.assertTrue(m._publicar_menu_do_bot(primeira=True))
        rc.assert_called_once(); rmb.assert_called_once()

    def test_menu_button_falhando_nao_derruba_o_menu_de_comandos(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("governor.config_trigger.register_commands", return_value=True), \
                mock.patch("governor.config_trigger.register_menu_button", side_effect=RuntimeError("x")), \
                mock.patch.object(mon, "_log"):
            self.assertTrue(m._publicar_menu_do_bot())


if __name__ == "__main__":
    unittest.main(verbosity=2)
