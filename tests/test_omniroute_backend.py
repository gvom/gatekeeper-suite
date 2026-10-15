"""Rodada 11, Fase 4: OmniRoute como backend proprio da cadeia.

OmniRoute (`omniroute serve`, porta 20128) e um roteador local OpenAI-compativel. Antes nao havia
como colocar `omniroute` na cadeia: nome desconhecido era descartado.
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def _carregar():
    spec = importlib.util.spec_from_file_location(
        "qg_omniroute", str(RAIZ / "gatekeeper" / "gatekeeper.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["qg_omniroute"] = mod
    spec.loader.exec_module(mod)
    return mod


class GatekeeperOmniRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qg = _carregar()

    def test_omniroute_e_backend_conhecido_com_credencial_pela_url(self):
        self.assertIn("omniroute", self.qg._KNOWN_BACKENDS)
        self.assertTrue(self.qg._backend_has_credentials("omniroute"))
        with mock.patch.object(self.qg, "OMNIROUTE_URL", ""):
            self.assertFalse(self.qg._backend_has_credentials("omniroute"))

    def test_cadeia_aceita_omniroute(self):
        with mock.patch.object(self.qg, "_BACKEND_CHAIN_RAW", "omniroute,ollama"), \
             mock.patch.object(self.qg, "_disabled_backends", return_value=frozenset()):
            cadeia, _descartes = self.qg._build_backend_chain_verbose()
        self.assertEqual(cadeia[0], "omniroute")

    def test_despacho_usa_url_chave_e_modelo(self):
        capturado = {}

        def espiao(system, user, model, key, base, timeout, json_mode=True, **_kw):
            capturado.update(model=model, key=key, base=base, json_mode=json_mode)
            return "{}"

        with mock.patch.object(self.qg, "_call_openai_compat", espiao), \
             mock.patch.object(self.qg, "OMNIROUTE_URL", "http://localhost:20128/v1/"), \
             mock.patch.object(self.qg, "OMNIROUTE_API_KEY", "chave-x"), \
             mock.patch.object(self.qg, "OMNIROUTE_MODEL", "auto"):
            self.qg._dispatch_backend("omniroute", "sys", "user", 10)
        self.assertEqual(capturado, {"model": "auto", "key": "chave-x",
                                     "base": "http://localhost:20128/v1", "json_mode": False})

    def test_payload_e_redigido_como_terceiro(self):
        # Roda local, mas repassa a provedores de terceiros.
        self.assertIn("omniroute", self.qg.THIRD_PARTY_BACKENDS)
        self.assertFalse(self.qg._is_local_backend("omniroute"))


class SuiteOmniRouteTests(unittest.TestCase):
    def test_providers_conhece_omniroute(self):
        from suite_core import providers
        spec = providers.SPECS["omniroute"]
        self.assertEqual(spec.default_model, "auto")
        url, cabecalhos = providers._models_endpoint(
            "omniroute", {"GATEKEEPER_OMNIROUTE_API_KEY": "k"})
        self.assertEqual(url, "http://localhost:20128/v1/models")
        self.assertEqual(cabecalhos["Authorization"], "Bearer k")

    def test_chave_e_segredo_e_registro_tem_as_entradas(self):
        from suite_core import config_registry, secrets
        self.assertTrue(secrets.is_secret_name("GATEKEEPER_OMNIROUTE_API_KEY"))
        nomes = set(config_registry.SETTINGS)
        for chave in ("GATEKEEPER_OMNIROUTE_URL", "GATEKEEPER_OMNIROUTE_API_KEY",
                      "GATEKEEPER_OMNIROUTE_MODEL"):
            self.assertIn(chave, nomes)

    def test_lista_de_backends_espelhada_no_hook_budget(self):
        from suite_core import hook_budget
        qg = _carregar()
        self.assertEqual(tuple(hook_budget.KNOWN_BACKENDS), tuple(qg._KNOWN_BACKENDS))


if __name__ == "__main__":
    unittest.main()
