"""Itens do doctor para a Mini App (plano 00 Task 12 + probe da Fase 7)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import health  # noqa: E402

ESTADO_OK = {"announced": True, "pid": 7, "pid_alive": True, "healthy": True, "port": 47831}


class MiniAppItemsTests(unittest.TestCase):
    def _itens(self, *, enabled, static, estado, url, probe):
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=enabled), \
                mock.patch("suite_core.miniapp.flags.static_url", return_value=static), \
                mock.patch("suite_core.miniapp.api_process.miniapp_status", return_value=estado), \
                mock.patch("suite_core.miniapp.tunnel.public_url", return_value=url), \
                mock.patch("suite_core.miniapp.health_probe.is_available", return_value=probe):
            return {i.key: i for i in health._miniapp_items({})}

    def test_desligada_um_item_ok(self):
        itens = self._itens(enabled=False, static="", estado=ESTADO_OK, url="", probe=False)
        self.assertEqual(list(itens), ["miniapp"])
        self.assertEqual(itens["miniapp"].status, "ok")

    def test_ligada_saudavel_com_probe(self):
        itens = self._itens(enabled=True, static="https://p.test", estado=ESTADO_OK,
                            url="https://api.test", probe=True)
        self.assertEqual(itens["miniapp_api"].status, "ok")
        self.assertEqual(itens["miniapp_tunnel"].status, "ok")
        self.assertEqual(itens["miniapp_probe"].status, "ok")

    def test_probe_frio_e_warning_mesmo_com_api_ok(self):
        itens = self._itens(enabled=True, static="https://p.test", estado=ESTADO_OK,
                            url="https://api.test", probe=False)
        self.assertEqual(itens["miniapp_probe"].status, "warning")
        self.assertIn("auto", itens["miniapp_probe"].summary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
