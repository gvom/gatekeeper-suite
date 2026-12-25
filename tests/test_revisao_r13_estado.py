"""Revisão geral: manifesto, pedido aberto e locks (GATE-20261224-01)."""
import json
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

from governor.monitor import SingleInstanceLock  # noqa: E402
from suite_core import completion_check as cc, locks  # noqa: E402
from suite_core.run_manifest import ACTIVE, ManifestStore  # noqa: E402


class EstadoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="r13-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp)})
        p.start()
        self.addCleanup(p.stop)

    def abre(self, goal, titulo, chave):
        return ManifestStore().open_run(session_id="s", goal=goal, plan_path="/p/plano.md", planned_tests=(),
                                        phases=[{"id": "fase-1", "title": titulo}], acceptance=(), approval_key=chave)

    def test_plano_diferente_no_mesmo_arquivo_comeca_do_zero(self):
        self.abre("Plano A", "Login", "a")
        ManifestStore().record_phase("s", "fase-1", "done", evidence=["feito"])
        novo = self.abre("Plano B", "Pagamento", "b")
        self.assertEqual((novo.goal, novo.phases[0].status, novo.lifecycle), ("Plano B", "planned", ACTIVE))

    def test_mesmo_plano_aprovado_de_novo_preserva_o_progresso(self):
        self.abre("Plano A", "Login", "a")
        ManifestStore().record_phase("s", "fase-1", "done", evidence=["feito"])
        self.assertEqual(self.abre("Plano A", "Login", "b").phases[0].status, "done")

    def grava(self, **campos):
        (self.tmp / "gatekeeper_remote_asks.json").write_text(json.dumps({"asks": {"n": {
            "state": "pending", "ts": time.time(), "text": "Edit x.py", **campos}}}), encoding="utf-8")

    def test_pedido_aberto_de_outra_sessao_nao_conta(self):
        self.grava(session_id="outra")
        self.assertEqual(cc._pending_permission(time.time(), "s"), "")
        self.grava(session_id="s")
        self.assertIn("Edit", cc._pending_permission(time.time(), "s"))
        self.grava()
        self.assertIn("Edit", cc._pending_permission(time.time(), "s"), "registro antigo, sem sessao")

    def test_lock_recem_criado_e_ainda_vazio_nao_e_roubado(self):
        trava = locks.FileLease("x", directory=self.tmp)
        monitor = SingleInstanceLock(str(self.tmp / "m.lock"))
        for arquivo, tenta in ((trava.path, trava._try_once), (self.tmp / "m.lock", monitor.acquire)):
            with self.subTest(arquivo=arquivo.name):
                arquivo.write_text("", encoding="utf-8")
                self.assertFalse(tenta())
                os.utime(arquivo, (time.time() - 60,) * 2)
                self.assertTrue(tenta())


if __name__ == "__main__":
    unittest.main()
