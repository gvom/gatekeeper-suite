"""Rotas read-only da Mini App: mesmos dados do /status e do /config do chat, mascarados."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.miniapp import routes_read as rr  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

V = VerifiedInitData(user_id=1, auth_date=1)


class StatusRouteTests(unittest.TestCase):
    def test_devolve_to_dict_do_collect(self):
        from suite_core import session_status as ss
        retrato = ss.SessionStatus(state="running", session_id="abcdefghijklmnop")
        with mock.patch("suite_core.session_status.default_payload", return_value={}), \
                mock.patch("suite_core.session_status.collect", return_value=retrato), \
                mock.patch("suite_core.i18n.language", return_value="pt"):
            status, corpo = rr.status_handler(V, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["ok"], True)
        self.assertEqual(corpo["lang"], "pt")
        self.assertEqual(corpo["status"]["state"], "running")
        self.assertEqual(corpo["status"]["sessionId"], "abcdefghijkl")


class ConfigRouteTests(unittest.TestCase):
    def setUp(self):
        self._cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = tempfile.mkdtemp(prefix="routes-cfg-")
        # Isola do idioma real do processo (pode estar setado no ambiente da maquina que roda o
        # teste): a forma esperada aqui e a rotulagem em ingles, nao o idioma efetivo do dono.
        self._lang_patch = mock.patch("suite_core.i18n.language", return_value="en")
        self._lang_patch.start()

    def tearDown(self):
        self._lang_patch.stop()
        if self._cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._cfg

    def test_forma_e_mascaramento(self):
        from suite_core import config_registry as reg
        status, corpo = rr.config_handler(V, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["ok"], True)
        self.assertEqual(corpo["categories"], reg.categories())
        chaves = {s["key"]: s for s in corpo["settings"]}
        self.assertIn("GATEKEEPER_MINIAPP_ENABLED", chaves)
        item = chaves["GATEKEEPER_MINIAPP_ENABLED"]
        for campo in ("key", "category", "group", "groupLabel", "kind", "value", "default", "source",
                      "editable", "needsRestart", "sensitivity", "choices", "description", "help", "essential"):
            self.assertIn(campo, item, campo)
        self.assertEqual(item["group"], "miniapp/geral")
        self.assertEqual(item["groupLabel"], "Mini App › General")
        self.assertGreater(len(item["help"]), len(item["description"]))
        # Segredo nunca integro.
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_TOKEN": "123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}):
            _s, corpo2 = rr.config_handler(V, {})
        token = {s["key"]: s for s in corpo2["settings"]}["GATEKEEPER_REMOTE_TOKEN"]
        self.assertNotIn("AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx", token["value"])

    def test_deprecadas_ficam_fora(self):
        from suite_core import config_registry as reg
        deprecadas = {s.key for s in reg._INVENTORY if s.deprecated}
        _s, corpo = rr.config_handler(V, {})
        self.assertTrue(deprecadas.isdisjoint({s["key"] for s in corpo["settings"]}))

    def test_essenciais_sao_as_remotas(self):
        from suite_core import config_registry as reg
        _s, corpo = rr.config_handler(V, {})
        self.assertEqual(corpo["essentials"], [s.key for s in reg.essentials(remote_only=True)])


class ProvidersRouteTests(unittest.TestCase):
    def test_backend_conhecido_devolve_probe(self):
        # Fase 16 do redesign de UX (Rodada 3): mock em probe_provider -- o teste nao bate rede de
        # verdade, so confere que a rota liga o backend certo e devolve o formato de sempre.
        from suite_core.providers import ProviderProbe
        fake = ProviderProbe(backend="ollama", configured=True, reachable=True, latency_ms=12.0,
                              selected_model="qwen2.5", selected_available=True,
                              models=("qwen2.5", "llama3"), detail="ok")
        with mock.patch("suite_core.providers.probe_provider", return_value=fake) as m:
            status, corpo = rr.providers_models(V, {}, "ollama")
        self.assertEqual(status, 200)
        self.assertTrue(corpo["ok"])
        self.assertEqual(corpo["backend"], "ollama")
        self.assertEqual(corpo["models"], ["qwen2.5", "llama3"])
        self.assertTrue(corpo["reachable"])
        m.assert_called_once()
        self.assertEqual(m.call_args.args[0], "ollama")

    def test_backend_desconhecido_e_404(self):
        status, corpo = rr.providers_models(V, {}, "nao-existe")
        self.assertEqual(status, 404)
        self.assertFalse(corpo["ok"])
        self.assertEqual(corpo["code"], "unknown_backend")


class RegisterTests(unittest.TestCase):
    def test_registra_duas_rotas_get(self):
        servidor = mock.MagicMock()
        rr.register(servidor)
        servidor.add_route.assert_any_call("GET", rr.ROUTE_STATUS, rr.status_handler)
        servidor.add_route.assert_any_call("GET", rr.ROUTE_CONFIG, rr.config_handler)
        self.assertEqual(servidor.add_route.call_count, 2)

    def test_registra_rota_prefixada_de_providers(self):
        servidor = mock.MagicMock()
        rr.register(servidor)
        servidor.add_prefix_route.assert_any_call("GET", rr.ROUTE_PROVIDERS_PREFIX,
                                                    rr.providers_models)


if __name__ == "__main__":
    unittest.main(verbosity=2)
