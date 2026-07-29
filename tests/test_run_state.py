"""Máquina de estados da execução: 15 estados, transições declaradas, agregação de subagente.

Duas coisas que uma máquina de estados sem tabela não dá:

  * uma transição inválida **levanta** e fica registrada, em vez de gravar um estado impossível
    e só aparecer três telas depois;
  * o estado global de vários agentes é o **pior** deles. Se um subagente está bloqueado, a
    execução não está concluída — mesmo que o principal tenha acabado.

O estado do governor é outra máquina, com outro dono: `governor/state_store.py` cuida de pausa
por uso, e são seis estados. Fundir as duas seria conflar "parei porque acabou o trabalho" com
"parei porque acabou a cota".
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import run_state as rs  # noqa: E402


class VocabularyTests(unittest.TestCase):
    def test_the_fifteen_declared_states_exist(self):
        esperados = {
            "PLANNED", "RUNNING", "WAITING_TOOL", "WAITING_SUBAGENT", "WAITING_USER",
            "PAUSING", "PAUSED_BY_GOVERNOR", "RESUMING", "VERIFYING_COMPLETION",
            "PENDING_AUTOMATIC_WORK", "WAITING_SUGGESTION_DECISION", "BLOCKED", "FAILED",
            "COMPLETED_WITH_WARNINGS", "COMPLETED",
        }
        self.assertEqual(set(rs.ALL_STATES), esperados)

    def test_every_state_has_a_transition_entry(self):
        # Um estado sem entrada na tabela nao e "sem saida" — e esquecimento, e o teste separa
        # os dois casos exigindo a entrada explicita.
        self.assertEqual(set(rs.TRANSITIONS), set(rs.ALL_STATES))

    def test_terminal_states_declare_no_successor(self):
        for estado in (rs.COMPLETED, rs.COMPLETED_WITH_WARNINGS, rs.FAILED):
            self.assertEqual(rs.TRANSITIONS[estado], frozenset(),
                             f"{estado} nao deveria ter sucessor")

    def test_blocked_can_be_retried_but_not_declared_complete(self):
        # Bloqueado e recuperavel: voce resolve e a execucao volta a andar.
        self.assertIn(rs.RUNNING, rs.TRANSITIONS[rs.BLOCKED])
        self.assertNotIn(rs.COMPLETED, rs.TRANSITIONS[rs.BLOCKED])

    def test_every_declared_target_is_itself_a_declared_state(self):
        for origem, destinos in rs.TRANSITIONS.items():
            for destino in destinos:
                self.assertIn(destino, rs.ALL_STATES, f"{origem} -> {destino}")


class TransitionTests(unittest.TestCase):
    def test_a_declared_transition_is_allowed(self):
        self.assertEqual(rs.transition(rs.PLANNED, rs.RUNNING), rs.RUNNING)

    def test_an_undeclared_transition_raises(self):
        with self.assertRaises(rs.InvalidTransition):
            rs.transition(rs.COMPLETED, rs.RUNNING)

    def test_the_refusal_names_both_ends(self):
        with self.assertRaises(rs.InvalidTransition) as capturado:
            rs.transition(rs.COMPLETED, rs.RUNNING)
        self.assertIn("COMPLETED", str(capturado.exception))
        self.assertIn("RUNNING", str(capturado.exception))

    def test_an_unknown_state_raises_instead_of_being_accepted(self):
        with self.assertRaises(rs.InvalidTransition):
            rs.transition("INVENTADO", rs.RUNNING)
        with self.assertRaises(rs.InvalidTransition):
            rs.transition(rs.RUNNING, "INVENTADO")

    def test_staying_put_is_allowed_and_is_not_a_transition(self):
        # O monitor reavalia a cada ciclo. Se repetir o mesmo estado levantasse, cada ciclo de
        # 30s viraria uma excecao.
        self.assertEqual(rs.transition(rs.PAUSED_BY_GOVERNOR, rs.PAUSED_BY_GOVERNOR),
                         rs.PAUSED_BY_GOVERNOR)

    def test_the_pause_path_is_complete_in_both_directions(self):
        estado = rs.RUNNING
        for destino in (rs.PAUSING, rs.PAUSED_BY_GOVERNOR, rs.RESUMING, rs.RUNNING):
            estado = rs.transition(estado, destino)
        self.assertEqual(estado, rs.RUNNING)

    def test_the_verification_path_is_complete(self):
        estado = rs.transition(rs.RUNNING, rs.VERIFYING_COMPLETION)
        estado = rs.transition(estado, rs.PENDING_AUTOMATIC_WORK)
        estado = rs.transition(estado, rs.RUNNING)
        estado = rs.transition(estado, rs.VERIFYING_COMPLETION)
        self.assertEqual(rs.transition(estado, rs.COMPLETED), rs.COMPLETED)

    def test_a_pause_can_happen_in_the_middle_of_verification(self):
        # Corrida real: o governor pausa enquanto a verificacao roda.
        self.assertEqual(rs.transition(rs.VERIFYING_COMPLETION, rs.PAUSING), rs.PAUSING)

    def test_suggestions_awaiting_decision_do_not_block_completion(self):
        self.assertIn(rs.COMPLETED, rs.TRANSITIONS[rs.WAITING_SUGGESTION_DECISION])

    def test_can_go_to_reports_without_raising(self):
        self.assertTrue(rs.can_go(rs.PLANNED, rs.RUNNING))
        self.assertFalse(rs.can_go(rs.COMPLETED, rs.RUNNING))


class RecordedRefusalTests(unittest.TestCase):
    def test_an_invalid_transition_is_recorded(self):
        registrados = []
        with self.assertRaises(rs.InvalidTransition):
            rs.transition(rs.COMPLETED, rs.RUNNING, recorder=registrados.append)
        self.assertEqual(len(registrados), 1)
        self.assertEqual(registrados[0]["from"], rs.COMPLETED)
        self.assertEqual(registrados[0]["to"], rs.RUNNING)

    def test_a_valid_transition_is_not_recorded_as_a_problem(self):
        registrados = []
        rs.transition(rs.PLANNED, rs.RUNNING, recorder=registrados.append)
        self.assertEqual(registrados, [])

    def test_a_recorder_that_raises_does_not_hide_the_refusal(self):
        def explode(_):
            raise RuntimeError("telemetria caiu")

        with self.assertRaises(rs.InvalidTransition):
            rs.transition(rs.COMPLETED, rs.RUNNING, recorder=explode)


class AggregationTests(unittest.TestCase):
    """Global é o pior estado entre os agentes."""

    def test_a_single_agent_is_its_own_global_state(self):
        self.assertEqual(rs.aggregate([rs.RUNNING]), rs.RUNNING)

    def test_no_agent_at_all_is_not_completion(self):
        # "Ninguem executando" foi exatamente o defeito que este projeto tinha.
        self.assertEqual(rs.aggregate([]), rs.VERIFYING_COMPLETION)

    def test_one_blocked_subagent_outranks_a_finished_main_agent(self):
        self.assertEqual(rs.aggregate([rs.COMPLETED, rs.BLOCKED]), rs.BLOCKED)

    def test_a_failure_outranks_everything(self):
        self.assertEqual(rs.aggregate([rs.COMPLETED, rs.BLOCKED, rs.FAILED]), rs.FAILED)

    def test_a_live_subagent_keeps_the_run_from_completing(self):
        self.assertEqual(rs.aggregate([rs.COMPLETED, rs.RUNNING]), rs.RUNNING)

    def test_a_pause_outranks_running_because_it_is_not_progress(self):
        self.assertEqual(rs.aggregate([rs.RUNNING, rs.PAUSED_BY_GOVERNOR]),
                         rs.PAUSED_BY_GOVERNOR)

    def test_everyone_done_is_done(self):
        self.assertEqual(rs.aggregate([rs.COMPLETED, rs.COMPLETED]), rs.COMPLETED)

    def test_a_caveat_outranks_a_clean_completion(self):
        self.assertEqual(rs.aggregate([rs.COMPLETED, rs.COMPLETED_WITH_WARNINGS]),
                         rs.COMPLETED_WITH_WARNINGS)

    def test_an_unknown_agent_state_is_treated_as_the_worst(self):
        # Estado desconhecido nunca vira conclusao.
        self.assertEqual(rs.aggregate([rs.COMPLETED, "INVENTADO"]), rs.FAILED)

    def test_every_state_has_a_severity_so_none_falls_through(self):
        for estado in rs.ALL_STATES:
            self.assertEqual(rs.aggregate([estado]), estado)


class PathTests(unittest.TestCase):
    """Um observador vê o resultado, não cada degrau — o caminho preenche os que faltam."""

    def test_the_same_state_needs_no_path(self):
        self.assertEqual(rs.path_to(rs.RUNNING, rs.RUNNING), [])

    def test_a_direct_transition_is_a_single_step(self):
        self.assertEqual(rs.path_to(rs.PLANNED, rs.RUNNING), [rs.RUNNING])

    def test_reaching_a_pause_goes_through_pausing(self):
        # A alternativa seria uma aresta direta que apagaria o degrau para todo mundo.
        self.assertEqual(rs.path_to(rs.VERIFYING_COMPLETION, rs.PAUSED_BY_GOVERNOR),
                         [rs.PAUSING, rs.PAUSED_BY_GOVERNOR])

    def test_every_step_of_the_path_is_a_declared_transition(self):
        for origem in rs.ALL_STATES:
            for destino in rs.ALL_STATES:
                caminho = rs.path_to(origem, destino)
                atual = origem
                for passo in caminho:
                    self.assertTrue(rs.can_go(atual, passo), f"{atual} -> {passo}")
                    atual = passo
                if caminho:
                    self.assertEqual(atual, destino)

    def test_there_is_no_path_out_of_a_terminal_state(self):
        self.assertEqual(rs.path_to(rs.COMPLETED, rs.RUNNING), [])
        self.assertEqual(rs.path_to(rs.FAILED, rs.RUNNING), [])

    def test_an_unknown_state_has_no_path(self):
        self.assertEqual(rs.path_to("INVENTADO", rs.RUNNING), [])
        self.assertEqual(rs.path_to(rs.RUNNING, "INVENTADO"), [])

    def test_completion_is_reachable_only_through_verification(self):
        caminho = rs.path_to(rs.RUNNING, rs.COMPLETED)
        self.assertIn(rs.VERIFYING_COMPLETION, caminho,
                      "concluir sem verificar e o defeito de origem")


class VerdictMappingTests(unittest.TestCase):
    """O veredito do verificador e a máquina falam do mesmo mundo."""

    def test_every_verdict_state_maps_to_a_run_state(self):
        from suite_core import completion_check as cc
        for estado in cc.ALL_STATES:
            self.assertIn(rs.from_verdict(estado), rs.ALL_STATES, estado)

    def test_pending_work_maps_to_pending_automatic_work(self):
        from suite_core import completion_check as cc
        self.assertEqual(rs.from_verdict(cc.PENDING_WORK), rs.PENDING_AUTOMATIC_WORK)

    def test_pending_suggestions_maps_to_awaiting_decision(self):
        from suite_core import completion_check as cc
        self.assertEqual(rs.from_verdict(cc.COMPLETED_PENDING_SUGGESTIONS),
                         rs.WAITING_SUGGESTION_DECISION)

    def test_an_unknown_verdict_maps_to_blocked_not_completed(self):
        self.assertEqual(rs.from_verdict("ALGO_NOVO"), rs.BLOCKED)


if __name__ == "__main__":
    unittest.main()
