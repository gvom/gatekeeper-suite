"""`gk status` usa o uso já lido pelo monitor (GATE-20261013-01, B).

Baseline: cada `gk status` chamava `/api/oauth/usage`, somando chamadas a um endpoint que já
devolvia 429 a cada ~6 min.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


def _gk():
    spec = importlib.util.spec_from_file_location("gk_status_cache", RAIZ / "gatekeeper" / "gatekeeper.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class StatusCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gk-status-"))
        self.env = dict(os.environ)
        self.estado = self.tmp / "state.json"
        os.environ["GOVERNOR_STATE_FILE_PATH"] = str(self.estado)
        self.gk = _gk()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp)

    def grava(self, idade_s):
        quando = (datetime.now(timezone.utc) - timedelta(seconds=idade_s)).isoformat()
        self.estado.write_text(json.dumps({"lastMetricsAt": quando, "windows": {
            "seven_day": {"utilization": 98.0, "resetsAt": "2026-10-13T16:00:00+00:00"},
            "five_hour": {"utilization": 12.0, "resetsAt": None}}}), encoding="utf-8")

    def test_leitura_recente_do_monitor_dispensa_o_endpoint(self):
        self.grava(30)
        with mock.patch.object(self.gk, "_fetch_oauth_usage") as fetch:
            texto = self.gk._status_report({"session_id": "s"})
        fetch.assert_not_called()
        self.assertIn("98", texto)

    def test_leitura_velha_cai_no_endpoint(self):
        self.grava(600)
        with mock.patch.object(self.gk, "_fetch_oauth_usage", return_value={"error": "x"}) as fetch:
            self.gk._status_report({"session_id": "s"})
        fetch.assert_called_once()

    def test_sem_estado_cai_no_endpoint(self):
        self.assertIsNone(self.gk._governor_usage_snapshot())


if __name__ == "__main__":
    unittest.main()
