"""Uso da conta vindo do mod (GATE-20261013-01, C).

Baseline: o governor so tinha `/api/oauth/usage`, endpoint nao documentado que devolve 429 a
cada ~6 min (66 vezes em 12/10).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from governor import metrics  # noqa: E402


class ModUsageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mod-usage-"))
        self.env = dict(os.environ)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp)

    def grava(self, idade_s, limites=None):
        caminho = Path(metrics.mod_usage_path())
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(json.dumps({"at": (time.time() - idade_s) * 1000, "rateLimits": limites or [
            {"kind": "seven_day", "percentUsed": 98.5, "resetsAt": "2026-10-13T16:00:00Z"},
            {"kind": "five_hour", "percentUsed": 12.0, "resetsAt": None},
            {"kind": "spend_limit", "percentUsed": 3}]}), encoding="utf-8")

    def test_leitura_recente(self):
        self.grava(10)
        snap = metrics.read_mod_usage()
        self.assertEqual(snap.seven_day.utilization, 98.5)
        self.assertEqual(snap.five_hour.utilization, 12.0)
        self.assertNotIn("spend_limit", snap.windows)
        self.assertEqual(snap.seven_day.resets_at.hour, 16)

    def test_velha_malformada_ou_vazia_cai_no_endpoint(self):
        self.grava(metrics.MOD_USAGE_MAX_AGE_S + 5)
        self.assertIsNone(metrics.read_mod_usage())
        self.grava(1, limites=[{"kind": "five_hour", "percentUsed": "x"}])
        self.assertIsNone(metrics.read_mod_usage())
        Path(metrics.mod_usage_path()).write_text("{meio", encoding="utf-8")
        self.assertIsNone(metrics.read_mod_usage())

    def test_provider_usa_o_mod_sem_chamar_o_endpoint(self):
        self.grava(5)
        provider = metrics.UsageMetricsProvider.__new__(metrics.UsageMetricsProvider)
        provider._config = mock.Mock(metrics_cache_ttl_ms=0)
        provider._cache = None
        with mock.patch.object(metrics, "read_access_token") as token:
            snap = provider.fetch_usage()
        token.assert_not_called()
        self.assertEqual(snap.seven_day.utilization, 98.5)

    @unittest.skipUnless(shutil.which("node"), "node ausente")
    def test_mod_e_python_usam_o_mesmo_arquivo(self):
        mod = (RAIZ / "mods" / "gatekeeper-session" / "hooks" / "register.mjs").as_uri()
        codigo = (f"import * as m from '{mod}'; console.log(m.usagePath(m.configDir(process.env)));"
                  f"console.log(m.usagePayload([{{kind:'seven_day',percentUsed:97,resetsAt:'2026-10-13T16:00:00Z'}}], {int(time.time()*1000)}))")
        saida = subprocess.run(["node", "--input-type=module", "-e", codigo], capture_output=True,
                               text=True, timeout=60, env=dict(os.environ))
        caminho, payload = saida.stdout.strip().splitlines()
        self.assertEqual(Path(caminho).resolve(), Path(metrics.mod_usage_path()).resolve())
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        Path(caminho).write_text(payload, encoding="utf-8")
        self.assertEqual(metrics.read_mod_usage().seven_day.utilization, 97.0)


if __name__ == "__main__":
    unittest.main()
