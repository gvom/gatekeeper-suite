"""`web_app_row`: a UNICA fabrica de botao web_app. None sempre que o chat deve ficar como esta."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import deeplink as dl  # noqa: E402

STATIC = "https://exemplo.github.io/gk/"
API = "https://abc.trycloudflare.com"


class WebAppRowTests(unittest.TestCase):
    def _ligada(self, surface="miniapp"):
        return mock.patch.multiple(
            dl,
            _surface_for=lambda flow, available=None: surface,
            _static_url=lambda: STATIC,
            _public_url=lambda: API,
            _lang=lambda: "pt",
        )

    def test_chat_devolve_none(self):
        with self._ligada(surface="chat"):
            self.assertIsNone(dl.web_app_row("plan"))

    def test_sem_url_estatica_devolve_none_mesmo_miniapp(self):
        with self._ligada(), mock.patch.object(dl, "_static_url", lambda: ""):
            self.assertIsNone(dl.web_app_row("plan"))

    def test_linha_com_url_no_fragmento(self):
        with self._ligada():
            row = dl.web_app_row("plan", card_id="abc123")
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]["text"], "📱 Abrir na Mini App")
        url = row[0]["web_app"]["url"]
        self.assertTrue(url.startswith(STATIC + "#"), url)
        self.assertIn("screen=plan", url)
        self.assertIn("card=abc123", url)
        self.assertIn("api=https%3A%2F%2Fabc.trycloudflare.com", url)
        self.assertNotIn("?", url, "nada em query string: fragmento nunca chega ao servidor estatico")

    def test_flow_explicito_vence_o_mapa(self):
        vistos = []
        def sf(flow, available=None):
            vistos.append(flow)
            return "miniapp"
        with self._ligada(), mock.patch.object(dl, "_surface_for", sf):
            dl.web_app_row("status", flow="notify")
        self.assertEqual(vistos, ["notify"])

    def test_screen_desconhecida_sem_flow_devolve_none(self):
        with self._ligada():
            self.assertIsNone(dl.web_app_row("banana"))

    def test_idioma_en(self):
        with self._ligada(), mock.patch.object(dl, "_lang", lambda: "en"):
            self.assertEqual(dl.web_app_row("status")[0]["text"], "📱 Open in Mini App")

    def test_excecao_devolve_none(self):
        def explode(*a, **k):
            raise RuntimeError("x")
        with self._ligada(), mock.patch.object(dl, "_surface_for", explode):
            self.assertIsNone(dl.web_app_row("plan"))

    def test_available_e_repassado(self):
        vistos = {}
        def sf(flow, available=None):
            vistos["available"] = available
            return "miniapp"
        with self._ligada(), mock.patch.object(dl, "_surface_for", sf):
            dl.web_app_row("plan", available=True)
        self.assertIs(vistos["available"], True)


class RotuloTests(unittest.TestCase):
    def test_catalogo_tem_o_rotulo_nos_dois_idiomas(self):
        from suite_core import i18n
        self.assertEqual(i18n.GATEKEEPER["btn_open_miniapp"],
                         {"pt": "📱 Abrir na Mini App", "en": "📱 Open in Mini App"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
