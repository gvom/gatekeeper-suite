"""Orçamento: estourar o teto bloqueia. Um painel que aprova por falta de dinheiro é pior que
painel nenhum, porque dá a aparência de revisão.

A propriedade que mais importa: a cobrança acontece **antes** de gastar. Cobrar depois deixaria o
último excesso passar, e "só uma chamada além" é exatamente como um teto deixa de ser teto.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import budget as bg  # noqa: E402


class Relogio:
    def __init__(self, inicio=1000.0):
        self.agora = inicio

    def __call__(self):
        return self.agora

    def avanca(self, segundos):
        self.agora += segundos


def orcamento(**limites):
    relogio = Relogio()
    return bg.Budget(limits=bg.Limits(**limites), clock=relogio), relogio


class LimitTests(unittest.TestCase):
    def test_the_defaults_validate(self):
        bg.Limits().validated()

    def test_a_non_positive_limit_is_refused(self):
        for campo in ("max_rounds", "max_calls", "max_findings"):
            with self.subTest(campo=campo):
                with self.assertRaises(ValueError):
                    bg.Limits(**{campo: 0}).validated()

    def test_a_backend_deadline_above_the_global_one_is_refused(self):
        # Um backend com prazo maior que o global consumiria a janela inteira numa chamada.
        with self.assertRaises(ValueError):
            bg.Limits(global_deadline_s=30.0, backend_deadline_s=60.0).validated()


class CallTests(unittest.TestCase):
    def test_calls_are_counted(self):
        b, _ = orcamento(max_calls=3, max_calls_per_reviewer=3)
        for _ in range(3):
            b.charge_call("security")
        self.assertEqual(b.calls, 3)

    def test_the_call_ceiling_raises_before_spending(self):
        b, _ = orcamento(max_calls=2, max_calls_per_reviewer=5)
        b.charge_call("a")
        b.charge_call("a")
        with self.assertRaises(bg.BudgetExceeded):
            b.charge_call("a")
        self.assertEqual(b.calls, 2, "a chamada recusada nao pode ter sido contada")

    def test_the_per_reviewer_ceiling_is_independent(self):
        b, _ = orcamento(max_calls=10, max_calls_per_reviewer=1)
        b.charge_call("a")
        with self.assertRaises(bg.BudgetExceeded):
            b.charge_call("a")
        b.charge_call("b")          # outro revisor continua podendo

    def test_the_headless_ceiling_is_separate(self):
        b, _ = orcamento(max_calls=10, max_calls_per_reviewer=10, max_headless_calls=1)
        b.charge_call("a", headless=True)
        with self.assertRaises(bg.BudgetExceeded):
            b.charge_call("b", headless=True)
        b.charge_call("c")          # chamada normal segue

    def test_the_cost_ceiling_raises_before_exceeding(self):
        b, _ = orcamento(max_cost_usd=0.10, max_calls=10, max_calls_per_reviewer=10)
        b.charge_call("a", cost_usd=0.06)
        with self.assertRaises(bg.BudgetExceeded):
            b.charge_call("b", cost_usd=0.06)
        self.assertAlmostEqual(b.cost_usd, 0.06)

    def test_can_afford_asks_without_charging(self):
        b, _ = orcamento(max_calls=1, max_calls_per_reviewer=1)
        self.assertTrue(b.can_afford("a"))
        self.assertEqual(b.calls, 0, "perguntar nao pode gastar")
        b.charge_call("a")
        self.assertFalse(b.can_afford("a"))


class TimeTests(unittest.TestCase):
    def test_the_global_deadline_expires(self):
        b, relogio = orcamento(global_deadline_s=30.0, backend_deadline_s=10.0)
        self.assertFalse(b.expired())
        relogio.avanca(31)
        self.assertTrue(b.expired())
        with self.assertRaises(bg.BudgetExceeded):
            b.charge_call("a")

    def test_the_call_deadline_shrinks_with_the_global_one(self):
        b, relogio = orcamento(global_deadline_s=30.0, backend_deadline_s=25.0)
        self.assertEqual(b.call_deadline(), 25.0)
        relogio.avanca(20)
        self.assertAlmostEqual(b.call_deadline(), 10.0)
        relogio.avanca(20)
        self.assertEqual(b.call_deadline(), 0.0)

    def test_rounds_are_capped(self):
        b, _ = orcamento(max_rounds=2)
        self.assertEqual(b.start_round(), 1)
        self.assertEqual(b.start_round(), 2)
        with self.assertRaises(bg.BudgetExceeded):
            b.start_round()


class CancellationTests(unittest.TestCase):
    def test_cancelling_stops_further_calls(self):
        b, _ = orcamento()
        b.cancel("plano trocado no meio da revisao")
        self.assertTrue(b.cancelled())
        with self.assertRaises(bg.Cancelled):
            b.charge_call("a")

    def test_cancelling_stops_further_rounds(self):
        b, _ = orcamento()
        b.cancel("pedido do dono")
        with self.assertRaises(bg.Cancelled):
            b.start_round()

    def test_the_reason_survives_in_the_snapshot(self):
        b, _ = orcamento()
        b.cancel("plano trocado")
        self.assertIn("trocado", b.snapshot()["cancelled"])


class SnapshotTests(unittest.TestCase):
    def test_the_snapshot_reports_what_was_spent(self):
        b, relogio = orcamento(max_calls=10, max_calls_per_reviewer=10)
        b.charge_call("security", cost_usd=0.02)
        b.charge_call("ops", headless=True, cost_usd=0.01)
        relogio.avanca(5)
        estado = b.snapshot()
        self.assertEqual(estado["calls"], 2)
        self.assertEqual(estado["headlessCalls"], 1)
        self.assertAlmostEqual(estado["costUsd"], 0.03)
        self.assertEqual(estado["perReviewer"], {"security": 1, "ops": 1})
        self.assertAlmostEqual(estado["elapsedS"], 5.0)


class TruncateTests(unittest.TestCase):
    def test_a_short_text_is_untouched(self):
        texto, cortado = bg.truncate("abc", 10)
        self.assertEqual(texto, "abc")
        self.assertFalse(cortado)

    def test_a_long_text_reports_the_cut(self):
        # Cortar em silencio faria o revisor opinar sobre metade do plano acreditando ver o todo.
        texto, cortado = bg.truncate("x" * 100, 10)
        self.assertEqual(len(texto), 10)
        self.assertTrue(cortado)


if __name__ == "__main__":
    unittest.main()
