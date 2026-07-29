"""Máquina de estados do ciclo de revisão: 11 estados, tabela explícita.

Duas regras carregam o peso:

  * só `EXECUTION_AUTHORIZED` autoriza. Qualquer outro estado — inclusive `APPROVED` — não
    autoriza, porque entre aprovar e autorizar existe a conferência do hash;
  * `CANCELLED` é terminal. Uma negativa sua não é revivida por um plano novo do mesmo pedido,
    que é o que §10 chama de "não ignore uma negativa anterior do usuário".
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import state_machine as sm  # noqa: E402


class VocabularyTests(unittest.TestCase):
    def test_the_eleven_declared_states_exist(self):
        self.assertEqual(set(sm.ALL_STATES), {
            "IDLE", "PLAN_CAPTURED", "WAITING_USER", "REVIEWING", "ARBITRATING",
            "CHANGES_REQUIRED", "APPROVED", "EXECUTION_AUTHORIZED", "BLOCKED_INFRA",
            "CANCELLED", "EXPIRED",
        })

    def test_every_state_has_a_transition_entry(self):
        self.assertEqual(set(sm.TRANSITIONS), set(sm.ALL_STATES))

    def test_every_declared_target_is_a_declared_state(self):
        for origem, destinos in sm.TRANSITIONS.items():
            for destino in destinos:
                self.assertIn(destino, sm.ALL_STATES, f"{origem} -> {destino}")

    def test_cancelled_is_terminal(self):
        self.assertEqual(sm.TRANSITIONS[sm.CANCELLED], frozenset())

    def test_an_expired_cycle_can_start_over(self):
        # Expirar nao e decisao: um plano novo recomeca a captura.
        self.assertIn(sm.PLAN_CAPTURED, sm.TRANSITIONS[sm.EXPIRED])


class PathTests(unittest.TestCase):
    def test_the_manual_path_reaches_authorization(self):
        estado = sm.IDLE
        for destino in (sm.PLAN_CAPTURED, sm.WAITING_USER, sm.APPROVED,
                        sm.EXECUTION_AUTHORIZED):
            estado = sm.transition(estado, destino)
        self.assertEqual(estado, sm.EXECUTION_AUTHORIZED)

    def test_the_automatic_path_reaches_authorization(self):
        estado = sm.IDLE
        for destino in (sm.PLAN_CAPTURED, sm.REVIEWING, sm.APPROVED, sm.EXECUTION_AUTHORIZED):
            estado = sm.transition(estado, destino)
        self.assertEqual(estado, sm.EXECUTION_AUTHORIZED)

    def test_the_arbitration_path_exists_in_both_outcomes(self):
        self.assertIn(sm.ARBITRATING, sm.TRANSITIONS[sm.REVIEWING])
        self.assertIn(sm.APPROVED, sm.TRANSITIONS[sm.ARBITRATING])
        self.assertIn(sm.CHANGES_REQUIRED, sm.TRANSITIONS[sm.ARBITRATING])

    def test_changes_required_leads_back_to_a_new_capture(self):
        estado = sm.transition(sm.CHANGES_REQUIRED, sm.PLAN_CAPTURED)
        self.assertEqual(estado, sm.PLAN_CAPTURED)

    def test_a_changed_plan_recaptures_from_any_live_state(self):
        # §8: "qualquer estado + plano alterado -> PLAN_CAPTURED".
        for estado in sm.ALL_STATES:
            if estado in sm.TERMINAL or estado == sm.PLAN_CAPTURED:
                continue
            with self.subTest(estado=estado):
                self.assertTrue(sm.can_go(estado, sm.PLAN_CAPTURED))

    def test_authorization_survives_only_until_the_plan_changes(self):
        self.assertTrue(sm.can_go(sm.EXECUTION_AUTHORIZED, sm.PLAN_CAPTURED))

    def test_a_pause_for_infrastructure_can_be_retried_or_cancelled(self):
        self.assertIn(sm.PLAN_CAPTURED, sm.TRANSITIONS[sm.BLOCKED_INFRA])
        self.assertIn(sm.CANCELLED, sm.TRANSITIONS[sm.BLOCKED_INFRA])


class RefusalTests(unittest.TestCase):
    def test_approval_cannot_skip_the_hash_confirmation(self):
        # `APPROVED -> EXECUTION_AUTHORIZED` e a unica saida de APPROVED que autoriza, e ela
        # existe exatamente para haver um degrau onde o hash e conferido.
        self.assertNotIn(sm.REVIEWING, sm.TRANSITIONS[sm.APPROVED])

    def test_reviewing_cannot_authorize_directly(self):
        self.assertNotIn(sm.EXECUTION_AUTHORIZED, sm.TRANSITIONS[sm.REVIEWING])

    def test_a_cancelled_cycle_cannot_be_revived(self):
        for destino in sm.ALL_STATES:
            with self.subTest(destino=destino):
                self.assertFalse(sm.can_go(sm.CANCELLED, destino) and destino != sm.CANCELLED)

    def test_an_undeclared_transition_raises(self):
        with self.assertRaises(sm.InvalidTransition):
            sm.transition(sm.IDLE, sm.EXECUTION_AUTHORIZED)

    def test_the_refusal_names_both_ends(self):
        with self.assertRaises(sm.InvalidTransition) as capturado:
            sm.transition(sm.IDLE, sm.APPROVED)
        self.assertIn("IDLE", str(capturado.exception))
        self.assertIn("APPROVED", str(capturado.exception))

    def test_an_unknown_state_raises_instead_of_being_accepted(self):
        with self.assertRaises(sm.InvalidTransition):
            sm.transition("INVENTADO", sm.PLAN_CAPTURED)
        with self.assertRaises(sm.InvalidTransition):
            sm.transition(sm.IDLE, "INVENTADO")

    def test_staying_put_is_allowed(self):
        # O gate reavalia a cada chamada; repetir o estado nao e transicao.
        self.assertEqual(sm.transition(sm.WAITING_USER, sm.WAITING_USER), sm.WAITING_USER)

    def test_an_invalid_transition_is_recorded(self):
        registrados = []
        with self.assertRaises(sm.InvalidTransition):
            sm.transition(sm.IDLE, sm.APPROVED, recorder=registrados.append)
        self.assertEqual(len(registrados), 1)
        self.assertEqual(registrados[0]["from"], sm.IDLE)
        self.assertEqual(registrados[0]["to"], sm.APPROVED)

    def test_a_recorder_that_raises_does_not_hide_the_refusal(self):
        def explode(_):
            raise RuntimeError("telemetria caiu")

        with self.assertRaises(sm.InvalidTransition):
            sm.transition(sm.IDLE, sm.APPROVED, recorder=explode)


class AuthorizationTests(unittest.TestCase):
    """A pergunta que o gate faz. Errar para o lado permissivo aqui libera plano não revisado."""

    def test_only_execution_authorized_authorizes(self):
        for estado in sm.ALL_STATES:
            with self.subTest(estado=estado):
                self.assertEqual(sm.authorizes_execution(estado),
                                 estado == sm.EXECUTION_AUTHORIZED)

    def test_approved_alone_does_not_authorize(self):
        self.assertFalse(sm.authorizes_execution(sm.APPROVED))

    def test_an_unknown_state_does_not_authorize(self):
        self.assertFalse(sm.authorizes_execution("INVENTADO"))
        self.assertFalse(sm.authorizes_execution(""))
        self.assertFalse(sm.authorizes_execution(None))

    def test_a_live_cycle_is_every_state_that_is_neither_idle_nor_finished(self):
        self.assertFalse(sm.is_live(sm.IDLE))
        self.assertFalse(sm.is_live(sm.CANCELLED))
        self.assertFalse(sm.is_live(sm.EXPIRED))
        for estado in (sm.PLAN_CAPTURED, sm.WAITING_USER, sm.REVIEWING, sm.ARBITRATING,
                       sm.CHANGES_REQUIRED, sm.APPROVED, sm.BLOCKED_INFRA):
            with self.subTest(estado=estado):
                self.assertTrue(sm.is_live(estado))

    def test_an_authorized_cycle_is_not_live_work(self):
        # Autorizado significa que a revisao terminou: o gate de mutacao nao deve barrar mais.
        self.assertFalse(sm.is_live(sm.EXECUTION_AUTHORIZED))

    def test_an_unknown_state_counts_as_live_so_it_blocks(self):
        # Estado que eu nao sei ler nao pode virar liberacao.
        self.assertTrue(sm.is_live("INVENTADO"))


if __name__ == "__main__":
    unittest.main()
