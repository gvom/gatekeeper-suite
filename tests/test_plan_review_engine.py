"""Motor do painel: a lista de §10 como código.

Cada teste aqui remove uma das nove condições de aprovação automática e confirma que o resultado
**não** é `APPROVED`. É o único jeito de "não interpretar ausência de resposta como aprovação"
deixar de ser uma frase e passar a ser uma propriedade.

Nada de rede: as lentes, o árbitro e o validador são funções injetadas.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import arbiter as arb  # noqa: E402
from plan_review import budget as bg  # noqa: E402
from plan_review import engine as en  # noqa: E402
from plan_review import findings as fd  # noqa: E402

BLOQUEANTE = {
    "criterionId": "SEC-04", "severity": "blocking", "planSection": "Etapa 4",
    "evidence": "o hook confia em exit code",
    "consequence": "gate que quebra libera a ferramenta",
    "correction": "imprimir deny explicitamente",
}
PASSOU = {"status": "pass"}


def painel(**extra):
    base = dict(plan="# Plano\nFazer.\n", revision_hash="h" * 64,
                original_intent="o pedido original do dono")
    base.update(extra)
    return en.PanelInput(**base)


def lentes(mapa):
    """Fábrica de `run_lens` a partir de `{lente: resposta ou exceção}`."""
    def run_lens(lente, _painel, _prazo):
        valor = mapa.get(lente, PASSOU)
        if isinstance(valor, BaseException):
            raise valor
        return valor
    return run_lens


def orcamento(**limites):
    padrao = dict(max_calls=30, max_calls_per_reviewer=3, max_rounds=3)
    padrao.update(limites)
    return bg.Budget(limits=bg.Limits(**padrao))


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_all_lenses_passing_approves(self):
        desfecho = en.review(painel(), run_lens=lentes({}), budget=orcamento())
        self.assertEqual(desfecho.state, en.APPROVED)

    def test_approval_requires_all_four_lenses(self):
        # Uma lente que nao responde e abstencao, e abstencao proibe aprovacao.
        desfecho = en.review(painel(), run_lens=lentes({en.SECURITY: OSError("backend fora")}),
                             budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertTrue(any("security" in a for a in desfecho.abstentions))

    def test_a_declared_abstention_also_blocks_approval(self):
        desfecho = en.review(
            painel(),
            run_lens=lentes({en.OPERATIONS: {"status": "abstain", "reason": "sem contexto"}}),
            budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)

    def test_an_invalid_response_becomes_a_technical_abstention(self):
        # Nem aprova nem inventa bloqueio.
        desfecho = en.review(painel(), run_lens=lentes({en.SECURITY: {"approved": True}}),
                             budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertTrue(any("inválida" in a for a in desfecho.abstentions))

    def test_a_non_blocking_finding_does_not_prevent_approval(self):
        desfecho = en.review(
            painel(),
            run_lens=lentes({en.OPERATIONS: {"status": "fail", "findings": [
                {"criterionId": "OPS-01", "severity": "minor"}]}}),
            budget=orcamento())
        self.assertEqual(desfecho.state, en.APPROVED)


class BlockingTests(unittest.TestCase):
    def test_an_unanimous_blocking_finding_requires_changes(self):
        respostas = {l: {"status": "fail", "findings": [BLOQUEANTE]} for l in en.LENSES}
        desfecho = en.review(painel(), run_lens=lentes(respostas), budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertEqual(desfecho.upheld, ("SEC-04",))
        self.assertTrue(desfecho.corrections)

    def test_the_corrections_reach_the_outcome(self):
        respostas = {l: {"status": "fail", "findings": [BLOQUEANTE]} for l in en.LENSES}
        desfecho = en.review(painel(), run_lens=lentes(respostas), budget=orcamento())
        self.assertTrue(any("imprimir deny" in c for c in desfecho.corrections))

    def test_a_contested_blocking_finding_goes_to_the_arbiter(self):
        chamadas = []

        def arbitro(pedido, _prazo):
            chamadas.append(pedido)
            return {"verdict": "dismissed", "rationale": "o hook nao usa exit code"}

        desfecho = en.review(painel(),
                             run_lens=lentes({en.SECURITY: {"status": "fail",
                                                            "findings": [BLOQUEANTE]}}),
                             run_arbiter=arbitro, budget=orcamento())
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(desfecho.state, en.APPROVED)
        self.assertEqual(desfecho.dismissed, ("SEC-04",))

    def test_the_arbiter_receives_the_intent_separate_from_the_plan(self):
        # §12: o arbitro nao pode usar so a secao Context escrita pelo proprio plano.
        capturado = {}

        def arbitro(pedido, _prazo):
            capturado.update(pedido.to_dict())
            return {"verdict": "dismissed", "rationale": "ok"}

        en.review(painel(original_intent="quero um gate que bloqueie de verdade",
                         clarifications=("sem wrapper",)),
                  run_lens=lentes({en.SECURITY: {"status": "fail", "findings": [BLOQUEANTE]}}),
                  run_arbiter=arbitro, budget=orcamento())
        self.assertIn("gate que bloqueie", capturado["originalIntent"])
        self.assertEqual(capturado["clarifications"], ["sem wrapper"])
        self.assertIn("flaggedBy", capturado)
        self.assertIn("notFlaggedBy", capturado)

    def test_an_upheld_arbitration_requires_changes(self):
        def arbitro(_pedido, _prazo):
            return {"verdict": "upheld", "rationale": "procede",
                    "correction": "trocar a etapa 4"}

        desfecho = en.review(painel(),
                             run_lens=lentes({en.SECURITY: {"status": "fail",
                                                            "findings": [BLOQUEANTE]}}),
                             run_arbiter=arbitro, budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertEqual(desfecho.upheld, ("SEC-04",))

    def test_an_unavailable_arbiter_keeps_the_finding(self):
        # Dissolver por ausencia de opiniao seria aprovar por silencio.
        def arbitro(_pedido, _prazo):
            raise OSError("arbitro fora do ar")

        desfecho = en.review(painel(),
                             run_lens=lentes({en.SECURITY: {"status": "fail",
                                                            "findings": [BLOQUEANTE]}}),
                             run_arbiter=arbitro, budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertEqual(desfecho.upheld, ("SEC-04",))
        self.assertTrue(any("indisponivel" in w for w in desfecho.warnings))

    def test_an_invalid_verdict_keeps_the_finding(self):
        for bruto in ({"verdict": "maybe"}, {"verdict": "dismissed"},
                      {"verdict": "upheld", "rationale": "procede"}, "sim"):
            with self.subTest(bruto=bruto):
                desfecho = en.review(
                    painel(),
                    run_lens=lentes({en.SECURITY: {"status": "fail",
                                                   "findings": [BLOQUEANTE]}}),
                    run_arbiter=lambda _p, _d, b=bruto: b, budget=orcamento())
                self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)

    def test_without_an_arbiter_the_finding_stands(self):
        desfecho = en.review(painel(),
                             run_lens=lentes({en.SECURITY: {"status": "fail",
                                                            "findings": [BLOQUEANTE]}}),
                             budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)


class ValidatorTests(unittest.TestCase):
    def test_the_final_validator_can_refuse_an_otherwise_clean_plan(self):
        desfecho = en.review(painel(), run_lens=lentes({}),
                             run_validator=lambda *_a: {"approved": False,
                                                        "reason": "escopo nao fecha"},
                             budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertTrue(any("escopo nao fecha" in r for r in desfecho.reasons))

    def test_the_final_validator_approving_keeps_the_approval(self):
        desfecho = en.review(painel(), run_lens=lentes({}),
                             run_validator=lambda *_a: {"approved": True},
                             budget=orcamento())
        self.assertEqual(desfecho.state, en.APPROVED)

    def test_a_validator_that_fails_does_not_approve_by_omission(self):
        def validador(*_a):
            raise OSError("fora do ar")

        desfecho = en.review(painel(), run_lens=lentes({}), run_validator=validador,
                             budget=orcamento())
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)

    def test_a_validator_answering_off_schema_does_not_approve(self):
        for resposta in ({"approved": "yes"}, {}, "ok", None):
            with self.subTest(resposta=resposta):
                desfecho = en.review(painel(), run_lens=lentes({}),
                                     run_validator=lambda *_a, r=resposta: r,
                                     budget=orcamento())
                self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)


class HashTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_a_plan_changed_during_review_is_not_approved(self):
        # O painel revisou um texto; aprovar outro seria autorizar o que ninguem leu.
        desfecho = en.review(painel(), run_lens=lentes({}), budget=orcamento(),
                             current_hash=lambda: "outro" * 12)
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertTrue(any("mudou durante a revisão" in r for r in desfecho.reasons))

    def test_the_same_hash_keeps_the_approval(self):
        desfecho = en.review(painel(), run_lens=lentes({}), budget=orcamento(),
                             current_hash=lambda: "h" * 64)
        self.assertEqual(desfecho.state, en.APPROVED)

    def test_a_hash_that_cannot_be_read_blocks(self):
        def explode():
            raise OSError("banco fora")

        desfecho = en.review(painel(), run_lens=lentes({}), budget=orcamento(),
                             current_hash=explode)
        self.assertEqual(desfecho.state, en.BLOCKED_INFRA)


class BudgetTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_exceeding_the_call_ceiling_blocks_instead_of_approving(self):
        desfecho = en.review(painel(), run_lens=lentes({}),
                             budget=orcamento(max_calls=2, max_calls_per_reviewer=1))
        self.assertEqual(desfecho.state, en.BLOCKED_INFRA)
        self.assertTrue(any("orçamento" in r for r in desfecho.reasons))

    def test_exceeding_the_round_ceiling_blocks(self):
        b = orcamento(max_rounds=1)
        b.start_round()
        desfecho = en.review(painel(), run_lens=lentes({}), budget=b)
        self.assertEqual(desfecho.state, en.BLOCKED_INFRA)

    def test_a_cancelled_budget_blocks(self):
        b = orcamento()
        b.cancel("plano trocado")
        desfecho = en.review(painel(), run_lens=lentes({}), budget=b)
        self.assertEqual(desfecho.state, en.BLOCKED_INFRA)

    def test_the_budget_snapshot_travels_in_the_outcome(self):
        desfecho = en.review(painel(), run_lens=lentes({}), budget=orcamento())
        self.assertEqual(desfecho.budget["calls"], len(en.LENSES))
        self.assertEqual(desfecho.budget["rounds"], 1)

    def test_a_deadline_that_expired_blocks(self):
        class Relogio:
            def __init__(self):
                self.n = 0

            def __call__(self):
                self.n += 1
                return 0.0 if self.n <= 1 else 10_000.0

        b = bg.Budget(limits=bg.Limits(global_deadline_s=30.0, backend_deadline_s=10.0),
                      clock=Relogio())
        desfecho = en.review(painel(), run_lens=lentes({}), budget=b)
        self.assertEqual(desfecho.state, en.BLOCKED_INFRA)


class TruncationTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_a_truncated_plan_is_reported_as_a_caveat(self):
        # Revisar uma fatia nao impede a revisao, mas impede chama-la de completa.
        desfecho = en.review(painel(truncated=True), run_lens=lentes({}), budget=orcamento())
        self.assertEqual(desfecho.state, en.APPROVED)
        self.assertTrue(any("truncado" in w for w in desfecho.warnings))


if __name__ == "__main__":
    unittest.main()
