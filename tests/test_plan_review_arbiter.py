"""Árbitro: na dúvida, o achado permanece.

Dissolver um bloqueante exige veredito válido **e** justificado. Qualquer desvio — schema errado,
falta de justificativa, árbitro fora do ar — mantém o achado, porque dissolver por ausência de
opinião é a mesma falha de tratar silêncio como aprovação.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import arbiter as arb  # noqa: E402
from plan_review import findings as fd  # noqa: E402

BLOQUEANTE = {
    "criterionId": "SEC-04", "severity": "blocking", "planSection": "Etapa 4",
    "evidence": "confia em exit code", "consequence": "gate quebrado libera",
    "correction": "imprimir deny",
}


class VerdictTests(unittest.TestCase):
    def test_a_dismissal_needs_only_a_rationale(self):
        decisao = arb.parse_verdict("SEC-04", {"verdict": "dismissed",
                                               "rationale": "o hook nao usa exit code"})
        self.assertFalse(decisao.upholds())
        self.assertTrue(decisao.available)

    def test_upholding_requires_an_objective_correction(self):
        # Manter sem dizer o que corrigir nao ajuda ninguem a sair do bloqueio.
        with self.assertRaises(arb.ArbitrationError):
            arb.parse_verdict("SEC-04", {"verdict": "upheld", "rationale": "procede"})

    def test_a_verdict_without_a_rationale_is_refused(self):
        for bruto in ({"verdict": "dismissed"}, {"verdict": "dismissed", "rationale": "  "}):
            with self.subTest(bruto=bruto):
                with self.assertRaises(arb.ArbitrationError):
                    arb.parse_verdict("SEC-04", bruto)

    def test_an_unknown_verdict_is_refused(self):
        for valor in ("maybe", "approved", "", None):
            with self.subTest(valor=valor):
                with self.assertRaises(arb.ArbitrationError):
                    arb.parse_verdict("SEC-04", {"verdict": valor, "rationale": "x"})

    def test_a_non_object_verdict_is_refused(self):
        for bruto in (None, [], "dismissed", 1):
            with self.subTest(bruto=bruto):
                with self.assertRaises(arb.ArbitrationError):
                    arb.parse_verdict("SEC-04", bruto)

    def test_an_upheld_verdict_carries_the_correction(self):
        decisao = arb.parse_verdict("SEC-04", {"verdict": "upheld", "rationale": "procede",
                                              "correction": "trocar a etapa 4"})
        self.assertTrue(decisao.upholds())
        self.assertEqual(decisao.correction, "trocar a etapa 4")


class UnavailableTests(unittest.TestCase):
    def test_an_unavailable_arbiter_upholds(self):
        decisao = arb.unavailable("SEC-04", "backend fora")
        self.assertTrue(decisao.upholds())
        self.assertFalse(decisao.available)
        self.assertIn("backend fora", decisao.rationale)

    def test_an_unavailable_arbiter_still_offers_a_way_out(self):
        self.assertTrue(arb.unavailable("SEC-04", "x").correction)


class RequestTests(unittest.TestCase):
    def _voto(self):
        resultado = fd.parse_review("security", {"status": "fail", "findings": [BLOQUEANTE]})
        outro = fd.parse_review("feasibility", {"status": "pass"})
        return fd.consolidate([resultado, outro])[0]

    def test_the_request_separates_intent_from_the_plan(self):
        # §12: nao usar somente a secao Context escrita pelo proprio plano.
        pedido = arb.build_request(self._voto(), plan="# Plano\n## Context\nqualquer coisa\n",
                                  original_intent="o pedido real do dono",
                                  clarifications=("depois ele esclareceu X",))
        dados = pedido.to_dict()
        self.assertEqual(dados["originalIntent"], "o pedido real do dono")
        self.assertIn("Context", dados["plan"])
        self.assertNotIn("Context", dados["originalIntent"])
        self.assertEqual(dados["clarifications"], ["depois ele esclareceu X"])

    def test_the_request_names_who_flagged_and_who_did_not(self):
        dados = arb.build_request(self._voto(), plan="p", original_intent="i").to_dict()
        self.assertEqual(dados["flaggedBy"], ["security"])
        self.assertEqual(dados["notFlaggedBy"], ["feasibility"])

    def test_the_request_carries_the_conflicting_findings_with_evidence(self):
        dados = arb.build_request(self._voto(), plan="p", original_intent="i").to_dict()
        self.assertEqual(len(dados["conflictingFindings"]), 1)
        self.assertIn("exit code", dados["conflictingFindings"][0]["evidence"])

    def test_project_excerpts_travel_when_provided(self):
        dados = arb.build_request(self._voto(), plan="p", original_intent="i",
                                  project_excerpts=("plan_gate.py: sempre sai 0",)).to_dict()
        self.assertEqual(len(dados["projectExcerpts"]), 1)


if __name__ == "__main__":
    unittest.main()
