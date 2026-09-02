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


if __name__ == "__main__":
    unittest.main(verbosity=2)
