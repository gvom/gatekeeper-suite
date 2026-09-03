"""`surface_for`: precedencia e fail-closed para 'chat' (Arco C, Fase 1)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import flags  # noqa: E402


def _effective_factory(valores: dict):
    """Simula config_registry.effective: devolve (valor, origem) do dict ou o default do registry."""
    from suite_core import config_registry as reg

    def _eff(key, *, cwd=""):
        if key in valores:
            return str(valores[key]), "settings.json:env"
        return reg.SETTINGS[key].default, "default"
    return _eff


LIGADA = {"GATEKEEPER_MINIAPP_ENABLED": "true",
          "GATEKEEPER_MINIAPP_STATIC_URL": "https://exemplo.github.io/miniapp/"}


class SurfaceForTests(unittest.TestCase):
    def _com(self, valores):
        return mock.patch.object(flags, "_effective", _effective_factory(valores))

    def test_tudo_default_e_chat_em_todo_fluxo(self):
        with self._com({}):
            for fluxo in flags.FLOWS:
                self.assertEqual(flags.surface_for(fluxo), "chat", fluxo)

    def test_fluxo_desconhecido_e_chat_mesmo_ligada(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "miniapp"}):
            self.assertEqual(flags.surface_for("elicitation"), "chat")
            self.assertEqual(flags.surface_for(""), "chat")

    def test_interruptor_desligado_vence_flag_do_fluxo(self):
        with self._com({"GATEKEEPER_MINIAPP_STATIC_URL": "https://x.y/",
                        "GATEKEEPER_MINIAPP_FLOW_PLAN": "miniapp"}):
            self.assertEqual(flags.surface_for("plan"), "chat")

    def test_url_vazia_ou_nao_https_vence(self):
        for url in ("", "http://inseguro.example/", "ftp://x/"):
            with self._com({"GATEKEEPER_MINIAPP_ENABLED": "true",
                            "GATEKEEPER_MINIAPP_STATIC_URL": url,
                            "GATEKEEPER_MINIAPP_SURFACE": "miniapp"}):
                self.assertEqual(flags.surface_for("plan"), "chat", url)

    def test_inherit_segue_a_global(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "miniapp"}):
            self.assertEqual(flags.surface_for("plan"), "miniapp")

    def test_flag_do_fluxo_sobrepoe_a_global(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "miniapp",
                        "GATEKEEPER_MINIAPP_FLOW_PLAN": "chat"}):
            self.assertEqual(flags.surface_for("plan"), "chat")
            self.assertEqual(flags.surface_for("status"), "miniapp")

    def test_auto_sem_disponibilidade_e_chat(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch.object(flags, "_probe_available", return_value=False):
            self.assertEqual(flags.surface_for("plan"), "chat")
            self.assertEqual(flags.surface_for("plan", available=False), "chat")

    def test_auto_sem_available_consulta_o_probe(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch.object(flags, "_probe_available", return_value=True) as probe:
            self.assertEqual(flags.surface_for("plan"), "miniapp")
        probe.assert_called_once()

    def test_available_explicito_nao_consulta_o_probe(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch.object(flags, "_probe_available", side_effect=AssertionError("nao devia")):
            self.assertEqual(flags.surface_for("plan", available=True), "miniapp")
            self.assertEqual(flags.surface_for("plan", available=False), "chat")

    def test_probe_que_explode_e_chat(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}), \
                mock.patch("suite_core.miniapp.health_probe.is_available", side_effect=OSError("disco")):
            self.assertEqual(flags.surface_for("plan"), "chat")

    def test_auto_com_disponibilidade_e_miniapp(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "auto"}):
            self.assertEqual(flags.surface_for("plan", available=True), "miniapp")

    def test_valor_invalido_gravado_a_mao_e_chat(self):
        with self._com({**LIGADA, "GATEKEEPER_MINIAPP_SURFACE": "banana"}):
            self.assertEqual(flags.surface_for("plan"), "chat")

    def test_excecao_no_registry_e_chat(self):
        def _explode(key, *, cwd=""):
            raise RuntimeError("disco sumiu")
        with mock.patch.object(flags, "_effective", _explode):
            self.assertEqual(flags.surface_for("plan"), "chat")

    def test_miniapp_enabled_e_static_url(self):
        with self._com(LIGADA):
            self.assertTrue(flags.miniapp_enabled())
            self.assertEqual(flags.static_url(), "https://exemplo.github.io/miniapp/")
        with self._com({}):
            self.assertFalse(flags.miniapp_enabled())
            self.assertEqual(flags.static_url(), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
