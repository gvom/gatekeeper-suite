"""O relatorio de status parte das sessoes vivas, com ou sem plano (GATE-20261223-15)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from governor.inflight import InflightTracker  # noqa: E402
from suite_core import session_registry, session_status as ss  # noqa: E402
from suite_core.run_manifest import ManifestStore  # noqa: E402


def viva(sid, status):
    return session_registry.LiveSession(sid, 1, "/p", "n", status, 0, "cli")


class StatusVivaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="status-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)
        for sid, idade in (("velha", 500), ("nova", 5)):
            t = self.tmp / "projects" / "p" / f"{sid}.jsonl"
            t.parent.mkdir(parents=True, exist_ok=True)
            t.write_text("", encoding="utf-8")
            os.utime(t, (time.time() - idade,) * 2)

    def com(self, *sessoes):
        return mock.patch.object(session_registry, "live_sessions", return_value=list(sessoes))

    def test_sessao_viva_sem_plano_e_identificada(self):
        with self.com(viva("nova", "busy")):
            r = ss.collect(ss.default_payload())
        self.assertEqual((r.session_id, r.state), ("nova", ss.RUNNING))

    def test_sessao_viva_vence_manifesto_de_sessao_morta(self):
        ManifestStore().open_run(session_id="morta", goal="g", plan_path="p", phases=[{"id": "f"}],
                                 planned_tests=(), acceptance=())
        with self.com(viva("nova", "idle")):
            self.assertEqual(ss.default_payload()["session_id"], "nova")

    def test_trabalhando_vence_a_parada_mais_recente(self):
        with self.com(viva("nova", "idle"), viva("velha", "busy")):
            self.assertEqual(ss.default_payload()["session_id"], "velha")
        with self.com(viva("nova", "idle"), viva("velha", "idle")):
            self.assertEqual(ss.default_payload()["session_id"], "nova")

    def test_parada_nao_aparece_executando(self):
        with self.com(viva("nova", "idle")):
            self.assertEqual(ss.collect(ss.default_payload()).state, ss.IDLE)

    def test_ferramenta_de_outra_sessao_nao_conta(self):
        InflightTracker().record_start("outra")
        with self.com(viva("nova", "idle")):
            r = ss.collect(ss.default_payload())
        self.assertEqual((r.inflight_tools, r.inflight_age_s, r.state), (0, 0.0, ss.IDLE))


if __name__ == "__main__":
    unittest.main(verbosity=2)
