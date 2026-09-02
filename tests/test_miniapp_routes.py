"""Handlers HTTP da Mini App, testados como funcoes puras (sem socket)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402
from suite_core.miniapp import routes  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

PLANO = "# Plano\n\nfazer.\n"
UID = 987654321
VERIFIED = VerifiedInitData(user_id=UID, auth_date=1)


class PlanCurrentRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_plano_e_404_com_code(self):
        status, corpo = routes.plan_current(VERIFIED, {})
        self.assertEqual(status, 404)
        self.assertEqual(corpo, {"ok": False, "code": "no_cycle"})

    def test_com_plano_devolve_texto_e_hash(self):
        arquivo = self.tmp / "p.md"
        arquivo.write_text(PLANO, encoding="utf-8")
        ciclo, rev, _ = self.store.capture(session_id="s", prompt_id="p", cwd="", plan=PLANO,
                                           plan_file_path=str(arquivo))
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.store.close()
        status, corpo = routes.plan_current(VERIFIED, {})
        self.assertEqual(status, 200)
        self.assertEqual(corpo["hash"], rev.revision_hash)
        self.assertEqual(corpo["plan"], PLANO)
        self.assertEqual(corpo["round"], 1)
        self.assertTrue(corpo["ok"])

    def test_register_all_registra_plan_current(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("GET", "/v1/miniapp/plan/current"), s.rotas)


class ConfigRoutesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="routes-cfg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        os.environ.pop("GATEKEEPER_LIVE", None)
        self.set = routes.make_config_set(str(UID))
        self.undo = routes.make_config_undo(str(UID))

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_toggle_bool_editavel_grava(self):
        status, corpo = self.set(VERIFIED, {"value": "true"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 200, corpo)
        self.assertTrue(corpo["ok"])
        from suite_core import config_registry as reg
        self.assertEqual(reg.effective("GATEKEEPER_LIVE")[0], "true")

    def test_chave_nao_editavel_e_403(self):
        status, corpo = self.set(VERIFIED, {"value": "x"}, "GATEKEEPER_REMOTE_CHAT_ID")
        self.assertEqual(status, 403)
        self.assertFalse(corpo["ok"])

    def test_chave_desconhecida_e_404(self):
        status, _c = self.set(VERIFIED, {"value": "x"}, "GATEKEEPER_NAO_EXISTE")
        self.assertEqual(status, 404)

    def test_critica_sem_confirm_e_409(self):
        status, corpo = self.set(VERIFIED, {"value": "balanced"}, "GATEKEEPER_AUTO_FLOOR")
        self.assertEqual(status, 409)
        self.assertEqual(corpo["code"], "confirm_required")

    def test_critica_com_confirm_grava(self):
        status, corpo = self.set(VERIFIED, {"value": "balanced", "confirm": True}, "GATEKEEPER_AUTO_FLOOR")
        self.assertEqual(status, 200, corpo)

    def test_usuario_diferente_do_autorizado_e_403(self):
        outro = VerifiedInitData(user_id=1, auth_date=1)
        status, _c = self.set(outro, {"value": "true"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 403)

    def test_valor_invalido_e_400(self):
        status, corpo = self.set(VERIFIED, {"value": "talvez"}, "GATEKEEPER_LIVE")
        self.assertEqual(status, 400)
        self.assertFalse(corpo["ok"])

    def test_undo_reaplica_o_anterior(self):
        self.set(VERIFIED, {"value": "true"}, "GATEKEEPER_LIVE")
        status, corpo = self.undo(VERIFIED, {"index": 0})
        self.assertEqual(status, 200, corpo)
        from suite_core import config_registry as reg
        self.assertEqual(reg.effective("GATEKEEPER_LIVE")[0], "false")

    def test_undo_indice_invalido_e_404(self):
        status, _c = self.undo(VERIFIED, {"index": 99})
        self.assertEqual(status, 404)

    def test_daemon_restart_chama_monitor(self):
        with mock.patch("governor.monitor.restart_daemon", return_value="daemon reiniciado") as r:
            status, corpo = routes.daemon_restart(VERIFIED, {})
        self.assertEqual((status, corpo), (200, {"ok": True, "detail": "daemon reiniciado"}))
        r.assert_called_once()

    def test_register_all_registra_config(self):
        class Srv:
            def __init__(self): self.rotas = {}
            def add_route(self, m, p, h): self.rotas[(m, p)] = h
            def add_prefix_route(self, m, p, h): self.rotas[(m, p + "*")] = h
        s = Srv()
        routes.register_all(s, authorized_chat_id=str(UID))
        self.assertIn(("POST", "/v1/miniapp/config/*"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/config/undo"), s.rotas)
        self.assertIn(("POST", "/v1/miniapp/daemon/restart"), s.rotas)


if __name__ == "__main__":
    unittest.main(verbosity=2)
