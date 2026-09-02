from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

LINHA = [{"text": "📱 Abrir na Mini App", "web_app": {"url": "https://p/#screen=config&card=&api="}}]


class ConfigHomeTests(unittest.TestCase):
    def setUp(self):
        self._cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="cfg-home-")

    def tearDown(self):
        if self._cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._cfg

    def _home(self):
        from governor.config_ui import ConfigSession
        sessao = ConfigSession(chat_id="1", transport=lambda *a, **k: {"ok": True, "result": {"message_id": 1}})
        _texto, teclado = sessao._render_home()
        return teclado["inline_keyboard"]

    def test_snapshot_sem_miniapp(self):
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=None):
            sem = self._home()
        self.assertTrue(all("web_app" not in b for linha in sem for b in linha))

    def test_com_miniapp_e_o_snapshot_mais_uma_linha(self):
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=None):
            sem = self._home()
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=LINHA):
            com = self._home()
        self.assertEqual(len(com), len(sem) + 1)
        self.assertEqual(com[1], LINHA, "logo abaixo de Essenciais")
        self.assertEqual([l for l in com if l != LINHA], sem)


class StatusTests(unittest.TestCase):
    def _envia(self, linha):
        from governor import config_trigger as ct
        chamadas = []
        def t(metodo, params, timeout):
            chamadas.append(params); return {"ok": True}
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=linha), \
                mock.patch("suite_core.session_status.collect"), \
                mock.patch("suite_core.session_status.render", return_value="txt"):
            ct._send_status("1", t)
        return chamadas[0]

    def test_snapshot_sem_miniapp(self):
        p = self._envia(None)
        self.assertEqual(p, {"chat_id": "1", "text": "txt", "parse_mode": "HTML", "disable_web_page_preview": True})

    def test_com_miniapp(self):
        p = self._envia(LINHA)
        self.assertEqual(p["reply_markup"], {"inline_keyboard": [LINHA]})
        self.assertEqual(p["text"], "txt")


if __name__ == "__main__":
    unittest.main(verbosity=2)
