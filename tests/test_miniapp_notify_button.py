"""notify(): sem reply_markup o sendMessage e byte-identico ao de antes; com, ganha o teclado."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class NotifyTests(unittest.TestCase):
    def setUp(self):
        self._cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="notify-")
        from governor.remote import RemoteInteractionBridge
        self.chamadas = []

        def transporte(metodo, params, timeout):
            self.chamadas.append((metodo, params, timeout))
            return {"ok": True}
        self.bridge = RemoteInteractionBridge(enabled=True, transport=transporte, chat_id="123", timeout=5)

    def tearDown(self):
        if self._cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._cfg

    def test_snapshot_sem_reply_markup(self):
        self.assertTrue(self.bridge.notify("oi", event="pause"))
        self.assertEqual(self.chamadas, [("sendMessage", {"chat_id": "123", "text": "oi"}, 15)])

    def test_reply_markup_none_explicito_e_identico(self):
        self.bridge.notify("oi", event="pause", reply_markup=None)
        self.assertEqual(self.chamadas[0][1], {"chat_id": "123", "text": "oi"})

    def test_com_reply_markup(self):
        teclado = {"inline_keyboard": [[{"text": "x", "web_app": {"url": "https://a/#s"}}]]}
        self.bridge.notify("oi", event="pause", reply_markup=teclado)
        self.assertEqual(self.chamadas[0][1], {"chat_id": "123", "text": "oi", "reply_markup": teclado})


class MiniappNotifyRowTests(unittest.TestCase):
    def test_none_quando_web_app_row_e_none(self):
        from governor import remote
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=None):
            self.assertIsNone(remote.miniapp_notify_row("status"))

    def test_embrulha_a_linha(self):
        from governor import remote
        linha = [{"text": "x", "web_app": {"url": "https://a/#s"}}]
        with mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=linha) as war:
            self.assertEqual(remote.miniapp_notify_row("status"), {"inline_keyboard": [linha]})
        war.assert_called_once_with("status", flow="notify")

    def test_import_falhando_devolve_none(self):
        from governor import remote
        with mock.patch.dict(sys.modules, {"suite_core.miniapp.deeplink": None}):
            self.assertIsNone(remote.miniapp_notify_row("status"))


class MonitorNotifyTests(unittest.TestCase):
    def test_monitor_notify_passa_reply_markup(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._remote = mock.MagicMock()
        teclado = {"inline_keyboard": [[{"text": "x", "web_app": {"url": "https://a/#s"}}]]}
        with mock.patch("governor.remote.miniapp_notify_row", return_value=teclado):
            m._notify("texto", "pause", critical=False)
        m._remote.notify.assert_called_once_with("texto", event="pause", critical=False, reply_markup=teclado)

    def test_monitor_notify_sem_miniapp_passa_none(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._remote = mock.MagicMock()
        with mock.patch("governor.remote.miniapp_notify_row", return_value=None):
            m._notify("texto", "pause")
        m._remote.notify.assert_called_once_with("texto", event="pause", critical=False, reply_markup=None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
