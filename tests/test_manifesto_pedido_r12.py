"""Manifesto aberto por um pedido em lista, e medida de progresso (GATE-20261223-14)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core.run_manifest import ManifestStore  # noqa: E402

FASES = [{"id": "f1", "title": "um"}, {"id": "f2", "title": "dois"}]


class ManifestoPedidoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="pedido-r12-")
        self.addCleanup(shutil.rmtree, tmp, True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp})
        env.start()
        self.addCleanup(env.stop)
        self.loja = ManifestStore()

    def plano(self, caminho="/p/a.md"):
        return self.loja.open_run(session_id="s", goal="g", plan_path=caminho, phases=FASES,
                                  planned_tests=(), acceptance=())

    def test_pedido_abre_itens_e_o_escopo_confere(self):
        m = self.loja.open_request("s", ["corrigir o login", "criar a tela"])
        self.assertEqual([(p.title, p.status) for p in m.phases],
                         [("corrigir o login", "planned"), ("criar a tela", "planned")])
        self.assertEqual(m.source, "request")
        self.assertTrue(m.scope_intact())
        self.assertEqual(self.loja.load("s"), m)

    def test_plano_em_andamento_nunca_e_substituido(self):
        antes = self.plano()
        self.assertIsNone(self.loja.open_request("s", ["fazer isto", "fazer aquilo"]))
        self.assertEqual(self.loja.load("s"), antes)

    def test_plano_terminado_da_lugar_ao_pedido(self):
        self.plano()
        self.loja.close_run("s", "COMPLETED")
        self.assertEqual(self.loja.open_request("s", ["fazer isto", "fazer aquilo"]).source, "request")

    def test_segundo_pedido_soma_ao_que_ficou_aberto(self):
        m = self.loja.open_request("s", ["fazer isto", "fazer aquilo"])
        self.loja.record_phase("s", m.phases[0].id, "done", evidence=["x"])
        m = self.loja.open_request("s", ["fazer aquilo", "fazer outra coisa"])
        self.assertEqual([p.title for p in m.phases], ["fazer aquilo", "fazer outra coisa"])
        self.assertTrue(m.scope_intact())

    def test_plano_aprovado_substitui_o_pedido(self):
        self.loja.open_request("s", ["fazer isto", "fazer aquilo"])
        self.assertEqual((self.plano().source, len(self.loja.load("s").phases)), ("plan", 2))

    def test_plano_novo_volta_a_avisar_a_conclusao(self):
        self.plano()
        self.assertTrue(self.loja.claim_notification("s", "COMPLETED"))
        self.assertFalse(self.loja.claim_notification("s", "COMPLETED"))
        self.plano("/p/b.md")
        self.assertTrue(self.loja.claim_notification("s", "COMPLETED"))

    def test_progresso_zera_a_contagem_de_devolucoes(self):
        self.plano()
        self.assertEqual([self.loja.note_progress("s", m) for m in ("a", "a", "a", "b", "b")], [0, 1, 2, 0, 1])
        self.loja.clear_stall("s")
        self.assertEqual(self.loja.load("s").stalled, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
