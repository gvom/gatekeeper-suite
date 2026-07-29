"""Achados: o que é aceito como revisão, e o que é só opinião.

O teste que carrega §11 é `test_a_response_with_only_approved_is_invalid`. Um revisor que responde
`{"approved": true}` não revisou nada, e aceitar isso seria construir a garantia inteira sobre uma
palavra.

E a decisão de desenho que vale conferir: bloqueante malformado **levanta**. Não é descartado — um
problema real passaria em silêncio — nem aceito como está — bloquearia sem fundamento. A exceção
vira abstenção técnica no motor, e §10 proíbe aprovação com abstenção pendente.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import findings as fd  # noqa: E402

COMPLETO = {
    "criterionId": "SEC-04", "severity": "blocking", "requirementId": "REQ-12",
    "planSection": "Etapa 4", "evidence": "o hook confia em exit code",
    "consequence": "gate que quebra libera a ferramenta",
    "correction": "imprimir deny explicitamente em todo caminho de erro",
    "confidence": 0.91,
}


class FindingTests(unittest.TestCase):
    def test_a_complete_blocking_finding_is_accepted(self):
        achado = fd.parse_finding(COMPLETO, reviewer="security")
        self.assertTrue(achado.blocks())
        self.assertEqual(achado.criterion_id, "SEC-04")
        self.assertEqual(achado.reviewer, "security")
        self.assertAlmostEqual(achado.confidence, 0.91)

    def test_a_blocking_finding_missing_any_required_field_raises(self):
        for campo in ("evidence", "planSection", "consequence", "correction"):
            with self.subTest(campo=campo):
                bruto = dict(COMPLETO)
                bruto.pop(campo)
                with self.assertRaises(fd.FindingError):
                    fd.parse_finding(bruto)

    def test_a_blocking_finding_with_empty_fields_also_raises(self):
        # Campo presente e vazio nao e fundamentacao.
        bruto = dict(COMPLETO, evidence="   ")
        with self.assertRaises(fd.FindingError):
            fd.parse_finding(bruto)

    def test_a_non_blocking_finding_needs_less(self):
        # Ressalva nao bloqueia execucao, entao nao exige o mesmo rigor.
        achado = fd.parse_finding({"criterionId": "OPS-01", "severity": "minor"})
        self.assertFalse(achado.blocks())

    def test_a_finding_without_a_criterion_raises(self):
        with self.assertRaises(fd.FindingError):
            fd.parse_finding({"severity": "minor"})

    def test_an_unknown_severity_raises(self):
        with self.assertRaises(fd.FindingError):
            fd.parse_finding({"criterionId": "X-1", "severity": "critical"})

    def test_confidence_outside_the_range_raises(self):
        for valor in (-0.1, 1.5, 42):
            with self.subTest(valor=valor):
                with self.assertRaises(fd.FindingError):
                    fd.parse_finding(dict(COMPLETO, confidence=valor))

    def test_a_non_numeric_confidence_falls_back_to_zero(self):
        achado = fd.parse_finding(dict(COMPLETO, confidence="alta"))
        self.assertEqual(achado.confidence, 0.0)

    def test_snake_case_keys_are_accepted_too(self):
        bruto = {"criterion_id": "SEC-04", "severity": "minor", "plan_section": "Etapa 1"}
        self.assertEqual(fd.parse_finding(bruto).criterion_id, "SEC-04")

    def test_the_consolidation_key_is_the_normalized_criterion(self):
        a = fd.parse_finding({"criterionId": " sec-04 ", "severity": "minor"})
        b = fd.parse_finding({"criterionId": "SEC-04", "severity": "minor"})
        self.assertEqual(a.key(), b.key())


class ReviewTests(unittest.TestCase):
    def test_a_pass_with_no_findings_is_valid(self):
        resultado = fd.parse_review("feasibility", {"status": "pass"})
        self.assertEqual(resultado.status, fd.PASS)
        self.assertEqual(resultado.findings, ())

    def test_a_response_with_only_approved_is_invalid(self):
        # §11, literalmente.
        for bruto in ({"approved": True}, {"rejected": True}, {"verdict": "approved"}):
            with self.subTest(bruto=bruto):
                with self.assertRaises(fd.FindingError):
                    fd.parse_review("security", bruto)

    def test_a_fail_without_findings_is_invalid(self):
        with self.assertRaises(fd.FindingError):
            fd.parse_review("security", {"status": "fail", "findings": []})

    def test_a_pass_carrying_a_blocking_finding_is_invalid(self):
        # Contradicao interna: quem aprova nao pode trazer bloqueante.
        with self.assertRaises(fd.FindingError):
            fd.parse_review("security", {"status": "pass", "findings": [COMPLETO]})

    def test_an_abstain_with_findings_is_invalid(self):
        with self.assertRaises(fd.FindingError):
            fd.parse_review("security", {"status": "abstain",
                                         "findings": [{"criterionId": "X", "severity": "minor"}]})

    def test_an_abstain_keeps_its_reason(self):
        resultado = fd.parse_review("security", {"status": "abstain", "reason": "backend fora"})
        self.assertTrue(resultado.abstained())
        self.assertIn("backend", resultado.reason)

    def test_an_unknown_status_is_invalid(self):
        for status in ("approved", "ok", "", None, 7):
            with self.subTest(status=status):
                with self.assertRaises(fd.FindingError):
                    fd.parse_review("security", {"status": status})

    def test_findings_must_be_a_list(self):
        with self.assertRaises(fd.FindingError):
            fd.parse_review("security", {"status": "fail", "findings": {"a": 1}})

    def test_too_many_findings_is_invalid_rather_than_truncated(self):
        # Truncar faria o motor decidir sobre uma fatia acreditando ver tudo.
        muitos = [{"criterionId": f"X-{i}", "severity": "minor"} for i in range(50)]
        with self.assertRaises(fd.FindingError):
            fd.parse_review("security", {"status": "fail", "findings": muitos},
                            max_findings=40)

    def test_a_non_object_response_is_invalid(self):
        for bruto in (None, [], "pass", 1):
            with self.subTest(bruto=bruto):
                with self.assertRaises(fd.FindingError):
                    fd.parse_review("security", bruto)

    def test_the_reviewer_name_reaches_every_finding(self):
        resultado = fd.parse_review("security", {"status": "fail", "findings": [COMPLETO]})
        self.assertTrue(all(a.reviewer == "security" for a in resultado.findings))


class ConsolidationTests(unittest.TestCase):
    def _resultado(self, nome, *criterios, severity="blocking", status="fail"):
        achados = [dict(COMPLETO, criterionId=c, severity=severity) for c in criterios]
        bruto = {"status": status if achados else "pass", "findings": achados}
        return fd.parse_review(nome, bruto)

    def test_a_criterion_flagged_by_everyone_is_not_contested(self):
        votos = fd.consolidate([self._resultado("a", "SEC-04"), self._resultado("b", "SEC-04")])
        self.assertEqual(len(votos), 1)
        self.assertFalse(votos[0].contested())
        self.assertEqual(votos[0].failing, ("a", "b"))

    def test_a_criterion_flagged_by_some_is_contested(self):
        votos = fd.consolidate([self._resultado("a", "SEC-04"),
                                fd.parse_review("b", {"status": "pass"})])
        self.assertTrue(votos[0].contested())
        self.assertEqual(votos[0].passing, ("b",))

    def test_an_even_split_needs_arbitration(self):
        # O exemplo de §12: dois contra dois.
        votos = fd.consolidate([
            self._resultado("r1", "SEC-04"), self._resultado("r2", "SEC-04"),
            fd.parse_review("r3", {"status": "pass"}), fd.parse_review("r4", {"status": "pass"})])
        self.assertTrue(votos[0].needs_arbitration())

    def test_a_contested_blocking_finding_needs_arbitration_even_in_the_minority(self):
        # Maioria simples deixaria um achado real de seguranca ser derrotado 1x3 por revisores que
        # nao estavam olhando seguranca. Erro na direcao da aprovacao.
        votos = fd.consolidate([
            self._resultado("security", "SEC-04"),
            fd.parse_review("a", {"status": "pass"}),
            fd.parse_review("b", {"status": "pass"}),
            fd.parse_review("c", {"status": "pass"})])
        self.assertEqual(votos[0].failing, ("security",))
        self.assertEqual(len(votos[0].passing), 3)
        self.assertTrue(votos[0].needs_arbitration())

    def test_a_contested_minor_finding_does_not_need_arbitration(self):
        votos = fd.consolidate([
            self._resultado("a", "OPS-01", severity="minor"),
            fd.parse_review("b", {"status": "pass"}),
            fd.parse_review("c", {"status": "pass"})])
        self.assertFalse(votos[0].needs_arbitration())

    def test_an_abstention_does_not_count_as_a_vote_for_the_plan(self):
        # Contar abstencao como `pass` transformaria falha de backend em voto a favor.
        votos = fd.consolidate([
            self._resultado("security", "SEC-04"),
            fd.parse_review("b", {"status": "abstain", "reason": "backend fora"})])
        self.assertEqual(votos[0].passing, ())
        self.assertFalse(votos[0].contested())

    def test_the_worst_severity_wins_the_criterion(self):
        votos = fd.consolidate([self._resultado("a", "SEC-04", severity="minor"),
                                self._resultado("b", "SEC-04", severity="blocking")])
        self.assertEqual(votos[0].severity, fd.BLOCKING)

    def test_blocking_votes_are_selectable(self):
        votos = fd.consolidate([self._resultado("a", "SEC-04"),
                                self._resultado("b", "OPS-01", severity="minor")])
        self.assertEqual([v.criterion_id for v in fd.blocking_votes(votos)], ["SEC-04"])

    def test_no_results_consolidate_to_nothing(self):
        self.assertEqual(fd.consolidate([]), [])

    def test_corrections_are_objective_and_labelled(self):
        votos = fd.consolidate([self._resultado("a", "SEC-04")])
        linhas = fd.corrections(votos)
        self.assertEqual(len(linhas), 1)
        self.assertIn("SEC-04", linhas[0])
        self.assertIn("imprimir deny", linhas[0])

    def test_corrections_are_capped(self):
        muitos = [self._resultado("a", f"X-{i}") for i in range(20)]
        votos = fd.consolidate(muitos)
        self.assertLessEqual(len(fd.corrections(votos, limit=5)), 5)


if __name__ == "__main__":
    unittest.main()
