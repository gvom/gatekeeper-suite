"""Leitura do plano integral para a Mini App: ciclo WAITING_USER + arquivo conferido pelo hash."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402
from suite_core.miniapp import plan_reader as pr  # noqa: E402

PLANO = "# Plano\n\n## Etapa 1\nFazer a coisa.\n"


class CurrentPlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-mini-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()
        self.arquivo = self.tmp / "plano.md"
        self.arquivo.write_text(PLANO, encoding="utf-8")

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _captura(self, plano=PLANO, prompt_id="p1", caminho=None):
        ciclo, rev, _novo = self.store.capture(
            session_id="s1", prompt_id=prompt_id, cwd=str(self.tmp), plan=plano,
            plan_file_path=str(self.arquivo if caminho is None else caminho))
        return ciclo, rev

    def test_sem_ciclo_e_no_cycle(self):
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "no_cycle")

    def test_ciclo_capturado_mas_nao_esperando_e_no_cycle(self):
        self._captura()
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "no_cycle")

    def test_waiting_user_devolve_o_plano_inteiro(self):
        ciclo, rev = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        atual = pr.current_plan(self.store)
        self.assertEqual(atual.plan, PLANO)
        self.assertEqual(atual.revision_hash, rev.revision_hash)
        self.assertEqual(atual.round, 1)
        self.assertEqual(atual.state, sm.WAITING_USER)

    def test_arquivo_divergente_do_hash_e_hash_mismatch(self):
        ciclo, _rev = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.arquivo.write_text(PLANO + "\nlinha nova\n", encoding="utf-8")
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "hash_mismatch")

    def test_sem_caminho_e_no_file(self):
        ciclo, _rev = self._captura(caminho="")
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "no_file")

    def test_arquivo_sumiu_e_unreadable(self):
        ciclo, _rev = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.arquivo.unlink()
        with self.assertRaises(pr.PlanUnavailable) as cm:
            pr.current_plan(self.store)
        self.assertEqual(cm.exception.code, "unreadable")

    def test_pega_o_waiting_user_mais_recente(self):
        c1, _ = self._captura(prompt_id="p1")
        self.store.set_state(c1.cycle_id, sm.WAITING_USER)
        outro = self.tmp / "plano2.md"
        outro.write_text(PLANO + "v2\n", encoding="utf-8")
        import time; time.sleep(1.1)  # updated_at tem resolucao de segundo
        c2, r2 = self._captura(plano=PLANO + "v2\n", prompt_id="p2", caminho=outro)
        self.store.set_state(c2.cycle_id, sm.WAITING_USER)
        self.assertEqual(pr.current_plan(self.store).revision_hash, r2.revision_hash)


if __name__ == "__main__":
    unittest.main(verbosity=2)
