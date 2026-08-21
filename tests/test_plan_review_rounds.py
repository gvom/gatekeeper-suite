"""Laço de correção multi-rodada do painel de plano.

O laço não decide nada sozinho: ele repete revisão→correção até aprovar, esgotar o
orçamento de rodadas, ou a política mandar devolver ao humano. `exhausted` distingue
"parei porque não dava mais" de "parei porque a política manda perguntar".
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import budget as bd  # noqa: E402
from plan_review import engine as en  # noqa: E402
from plan_review import rounds as rd  # noqa: E402
from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402

PLANO = "# Plano\n\n## Etapa 1\nGravar a chave no codigo.\n"

BLOQUEANTE = {
    "criterionId": "SEC-01",
    "severity": "blocking",
    "planSection": "Etapa 1",
    "evidence": "chave gravada no codigo",
    "consequence": "vazamento de credencial",
    "correction": "usar variavel de ambiente",
    "confidence": 0.9,
}


def _lente_condicional(aprova_se):
    """Lente deterministica: PASS quando `aprova_se(plan)` e True; FAIL bloqueante senão.

    Todas as 4 lentes devolvem o MESMO bloqueante — sem contestação, sem árbitro.
    """
    def lente(nome, panel, deadline_s):
        if aprova_se(panel.plan):
            return {"status": "pass", "findings": [], "reason": "ok"}
        return {"status": "fail", "findings": [dict(BLOQUEANTE)], "reason": "chave exposta"}
    return lente


def _reviser_corrige(prompt, schema, deadline_s):
    return {"plan": PLANO + "\ncorrigido: usar variavel de ambiente\n"}


class RoundsTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-rounds-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()
        ciclo, rev, _ = self.store.capture(session_id="s1", prompt_id="p1", cwd=".",
                                           plan=PLANO)
        self.store.set_state(ciclo.cycle_id, sm.REVIEWING)
        self.ciclo_id = ciclo.cycle_id
        self.panel = en.PanelInput(plan=PLANO, revision_hash=rev.revision_hash,
                                   original_intent="guardar segredo com seguranca")

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _rodar(self, *, policy, run_lens, run_reviser=None, budget=None):
        return rd.review_with_autofix(
            self.panel, policy=policy, store=self.store, cycle_id=self.ciclo_id,
            run_lens=run_lens, run_reviser=run_reviser, budget=budget)

    # ── aprovação ────────────────────────────────────────────────────────────
    def test_aprova_na_primeira_rodada(self):
        resultado = self._rodar(policy=rd.FIX_THEN_ASK,
                                run_lens=_lente_condicional(lambda p: True))
        self.assertTrue(resultado.outcome.approved())
        self.assertEqual(resultado.rounds_used, 1)
        self.assertFalse(resultado.exhausted)
        self.assertEqual(resultado.plan, PLANO)
        self.assertEqual(resultado.revision_hash, self.panel.revision_hash)
        self.assertEqual(len(resultado.trail), 1)
        self.assertEqual(resultado.trail[0]["state"], en.APPROVED)

    def test_corrige_e_aprova_na_segunda(self):
        resultado = self._rodar(
            policy=rd.FIX_THEN_ASK,
            run_lens=_lente_condicional(lambda p: "corrigido" in p),
            run_reviser=_reviser_corrige)
        self.assertTrue(resultado.outcome.approved())
        self.assertEqual(resultado.rounds_used, 2)
        self.assertFalse(resultado.exhausted)
        self.assertIn("corrigido", resultado.plan)
        self.assertNotEqual(resultado.revision_hash, self.panel.revision_hash)
        self.assertEqual(len(resultado.trail), 2)
        # A revisão corrente da store é a que o laço devolveu.
        atual = self.store.current_revision(self.ciclo_id)
        self.assertEqual(atual.revision_hash, resultado.revision_hash)

    # ── esgotamento ──────────────────────────────────────────────────────────
    def test_esgota_o_teto_de_rodadas(self):
        contador = {"n": 0}

        def reviser_sempre_diferente(prompt, schema, deadline_s):
            contador["n"] += 1
            return {"plan": PLANO + f"\ntentativa {contador['n']}\n"}

        resultado = self._rodar(policy=rd.FIX_THEN_DECIDE,
                                run_lens=_lente_condicional(lambda p: False),
                                run_reviser=reviser_sempre_diferente)
        self.assertFalse(resultado.outcome.approved())
        self.assertEqual(resultado.outcome.state, en.CHANGES_REQUIRED)
        self.assertTrue(resultado.exhausted)
        self.assertEqual(resultado.rounds_used, 3)
        self.assertEqual(len(resultado.trail), 3)

    def test_revision_error_esgota(self):
        def reviser_quebrado(prompt, schema, deadline_s):
            return {"plan": ""}  # plano vazio -> RevisionError

        resultado = self._rodar(policy=rd.FIX_THEN_ASK,
                                run_lens=_lente_condicional(lambda p: False),
                                run_reviser=reviser_quebrado)
        self.assertTrue(resultado.exhausted)
        self.assertEqual(resultado.rounds_used, 1)
        self.assertIn("revisionError", resultado.trail[-1])

    def test_politica_fix_sem_reviser_esgota(self):
        resultado = self._rodar(policy=rd.FIX_THEN_ASK,
                                run_lens=_lente_condicional(lambda p: False))
        self.assertTrue(resultado.exhausted)
        self.assertEqual(resultado.rounds_used, 1)

    # ── política ASK ─────────────────────────────────────────────────────────
    def test_ask_nao_corrige(self):
        chamadas = {"reviser": 0}

        def reviser_espiao(prompt, schema, deadline_s):
            chamadas["reviser"] += 1
            return {"plan": PLANO + "\nx\n"}

        resultado = self._rodar(policy=rd.ASK,
                                run_lens=_lente_condicional(lambda p: False),
                                run_reviser=reviser_espiao)
        self.assertFalse(resultado.outcome.approved())
        self.assertEqual(resultado.outcome.state, en.CHANGES_REQUIRED)
        self.assertFalse(resultado.exhausted)
        self.assertEqual(resultado.rounds_used, 1)
        self.assertEqual(chamadas["reviser"], 0)

    def test_politica_desconhecida_trata_como_ask(self):
        resultado = self._rodar(policy="YOLO",
                                run_lens=_lente_condicional(lambda p: False),
                                run_reviser=_reviser_corrige)
        self.assertFalse(resultado.exhausted)
        self.assertEqual(resultado.rounds_used, 1)

    # ── fail-closed ──────────────────────────────────────────────────────────
    def test_orcamento_estourado_no_meio_e_fail_closed(self):
        orcamento = bd.Budget(limits=bd.Limits(max_calls=5))
        resultado = self._rodar(policy=rd.FIX_THEN_DECIDE,
                                run_lens=_lente_condicional(lambda p: False),
                                run_reviser=_reviser_corrige,
                                budget=orcamento)
        self.assertEqual(resultado.outcome.state, en.BLOCKED_INFRA)
        self.assertTrue(resultado.exhausted)
        self.assertEqual(resultado.rounds_used, 2)

    # ── transições da store ──────────────────────────────────────────────────
    def test_transicoes_gravadas_na_ordem_certa(self):
        estados = []
        set_state_real = self.store.set_state
        capture_real = self.store.capture

        def set_state_espiao(cycle_id, state):
            estados.append(state)
            return set_state_real(cycle_id, state)

        def capture_espiao(**kwargs):
            estados.append(sm.PLAN_CAPTURED)
            return capture_real(**kwargs)

        self.store.set_state = set_state_espiao
        self.store.capture = capture_espiao
        try:
            resultado = self._rodar(
                policy=rd.FIX_THEN_ASK,
                run_lens=_lente_condicional(lambda p: "corrigido" in p),
                run_reviser=_reviser_corrige)
        finally:
            self.store.set_state = set_state_real
            self.store.capture = capture_real
        self.assertTrue(resultado.outcome.approved())
        self.assertEqual(estados,
                         [sm.CHANGES_REQUIRED, sm.PLAN_CAPTURED, sm.REVIEWING])
        self.assertEqual(self.store.cycle(self.ciclo_id).state, sm.REVIEWING)


if __name__ == "__main__":
    unittest.main()
