"""Manifesto de execução: o que eu disse que ia fazer, gravado enquanto faço.

Sem isto o verificador não tem escopo: `TodoWrite` aparece 0 vezes no guardião, não existe
modelo de plano, e `active_task` está referenciado no código mas ausente do arquivo de sessão
real. O manifesto é a metade "intenção" do confronto com a evidência.

A identidade vem do payload do `Stop`, medido na sonda: `session_id` e `prompt_id` já existem e
sobrevivem a reinício. Inventar um `run_id` paralelo criaria uma segunda verdade para
reconciliar.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import run_manifest as rm  # noqa: E402


class ManifestTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rm-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = rm.ManifestStore()

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _abrir(self, fases=("f1", "f2")):
        return self.store.open_run(
            session_id="sess-1", goal="fazer a coisa", plan_path="/p/plan.md",
            phases=[{"id": f, "title": f"fase {f}"} for f in fases],
            planned_tests=["pytest tests/", "harness"],
            acceptance=["tudo verde"])


class LifecycleTests(ManifestTestCase):
    def test_a_new_run_starts_with_every_phase_planned(self):
        manifesto = self._abrir()
        self.assertEqual(manifesto.session_id, "sess-1")
        self.assertEqual([f.status for f in manifesto.phases], ["planned", "planned"])
        self.assertEqual(manifesto.state, rm.RUNNING)
        self.assertEqual(manifesto.verify_cycles, 0)

    def test_the_manifest_survives_a_reload(self):
        self._abrir()
        recarregado = rm.ManifestStore().load("sess-1")
        self.assertIsNotNone(recarregado)
        self.assertEqual(recarregado.goal, "fazer a coisa")
        self.assertEqual(len(recarregado.phases), 2)

    def test_an_absent_manifest_is_none_not_an_empty_one(self):
        # A diferenca importa: manifesto ausente faz o verificador cair para evidencia pura, e
        # ele tem de dizer isso. Um manifesto vazio pareceria "nada a fazer".
        self.assertIsNone(rm.ManifestStore().load("nunca-existiu"))

    def test_opening_the_same_run_twice_does_not_lose_progress(self):
        self._abrir()
        self.store.record_phase("sess-1", "f1", "done", evidence=["arquivo.py"])
        self._abrir()          # reabertura idempotente
        manifesto = self.store.load("sess-1")
        self.assertEqual(manifesto.phase("f1").status, "done",
                         "reabrir nao pode zerar o que ja estava feito")

    def test_reopening_with_a_different_plan_starts_a_new_run(self):
        self._abrir()
        self.store.record_phase("sess-1", "f1", "done")
        self.store.open_run(session_id="sess-1", goal="outra coisa", plan_path="/p/outro.md",
                            phases=[{"id": "x", "title": "x"}], planned_tests=[], acceptance=[])
        manifesto = self.store.load("sess-1")
        self.assertEqual([f.id for f in manifesto.phases], ["x"])
        self.assertEqual(manifesto.goal, "outra coisa")


class PhaseTests(ManifestTestCase):
    def test_recording_a_phase_keeps_its_evidence(self):
        self._abrir()
        self.store.record_phase("sess-1", "f1", "done", evidence=["a.py", "b.py"])
        fase = self.store.load("sess-1").phase("f1")
        self.assertEqual(fase.status, "done")
        self.assertEqual(list(fase.evidence), ["a.py", "b.py"])

    def test_a_failed_phase_keeps_its_error_and_counts_the_attempt(self):
        self._abrir()
        self.store.record_phase("sess-1", "f1", "blocked", error="ImportError: x")
        fase = self.store.load("sess-1").phase("f1")
        self.assertEqual(fase.attempts, 1)
        self.assertIn("ImportError", fase.last_error)
        self.store.record_phase("sess-1", "f1", "blocked", error="ImportError: x")
        self.assertEqual(self.store.load("sess-1").phase("f1").attempts, 2)

    def test_the_same_error_twice_has_the_same_signature(self):
        # A assinatura e o que permite parar na segunda falha identica em vez de esperar o teto.
        self._abrir()
        self.store.record_phase("sess-1", "f1", "blocked", error="Erro X na linha 10")
        primeira = self.store.load("sess-1").phase("f1").error_signature
        self.store.record_phase("sess-1", "f1", "blocked", error="Erro X na linha 10")
        self.assertEqual(self.store.load("sess-1").phase("f1").error_signature, primeira)
        self.store.record_phase("sess-1", "f1", "blocked", error="Erro Y diferente")
        self.assertNotEqual(self.store.load("sess-1").phase("f1").error_signature, primeira)

    def test_an_unknown_phase_is_refused_not_created(self):
        # O verificador nao pode ampliar o escopo. Aceitar uma fase nova aqui seria a porta.
        self._abrir()
        with self.assertRaises(KeyError):
            self.store.record_phase("sess-1", "fase-inventada", "done")

    def test_pending_lists_only_what_still_has_work(self):
        self._abrir(("f1", "f2", "f3"))
        self.store.record_phase("sess-1", "f1", "done")
        self.store.record_phase("sess-1", "f2", "skipped")
        pendentes = [f.id for f in self.store.load("sess-1").pending()]
        self.assertEqual(pendentes, ["f3"], "done e skipped nao sao pendencia")


class TestResultTests(ManifestTestCase):
    def test_a_planned_test_starts_as_not_run(self):
        manifesto = self._abrir()
        self.assertEqual([t.status for t in manifesto.tests], ["not_run", "not_run"])

    def test_recording_a_run_keeps_the_exit_code(self):
        self._abrir()
        self.store.record_test("sess-1", "pytest tests/", exit_code=0, summary="396 passed")
        teste = self.store.load("sess-1").test("pytest tests/")
        self.assertEqual(teste.status, "passed")
        self.assertEqual(teste.exit_code, 0)
        self.assertIn("396", teste.summary)

    def test_a_nonzero_exit_is_failed_not_passed(self):
        self._abrir()
        self.store.record_test("sess-1", "pytest tests/", exit_code=1, summary="2 failed")
        self.assertEqual(self.store.load("sess-1").test("pytest tests/").status, "failed")

    def test_a_test_blocked_by_an_external_limit_is_recorded_as_such(self):
        # Nao e sucesso nem falha: e limitacao, e tem de aparecer como ressalva.
        self._abrir()
        self.store.record_test("sess-1", "harness", exit_code=None,
                               summary="sem rede", status="unavailable")
        teste = self.store.load("sess-1").test("harness")
        self.assertEqual(teste.status, "unavailable")
        self.assertIsNone(teste.exit_code)

    def test_an_unplanned_test_can_still_be_recorded(self):
        # Rodar mais do que o previsto e legitimo; o manifesto registra sem reclamar.
        self._abrir()
        self.store.record_test("sess-1", "ruff check", exit_code=0, summary="ok")
        self.assertIsNotNone(self.store.load("sess-1").test("ruff check"))


class SuggestionTests(ManifestTestCase):
    def test_a_suggestion_is_tied_to_the_run_that_found_it(self):
        self._abrir()
        self.store.add_suggestion("sess-1", title="trocar X", why="mais simples",
                                  impact="baixo", effort="15min", group="limpeza")
        sugestao = self.store.load("sess-1").suggestions[0]
        self.assertEqual(sugestao.status, "pending")
        self.assertEqual(sugestao.group, "limpeza")
        self.assertTrue(sugestao.id)

    def test_the_same_suggestion_twice_is_not_duplicated(self):
        self._abrir()
        for _ in range(3):
            self.store.add_suggestion("sess-1", title="trocar X", why="mais simples")
        self.assertEqual(len(self.store.load("sess-1").suggestions), 1)

    def test_a_suggestion_is_never_authorised_by_default(self):
        self._abrir()
        self.store.add_suggestion("sess-1", title="trocar X", why="w")
        self.assertFalse(self.store.load("sess-1").suggestions[0].authorised)

    def test_deciding_a_suggestion_records_who_and_what(self):
        self._abrir()
        self.store.add_suggestion("sess-1", title="trocar X", why="w")
        sid = self.store.load("sess-1").suggestions[0].id
        self.store.decide_suggestion("sess-1", sid, "approved", chat_id="42")
        sugestao = self.store.load("sess-1").suggestions[0]
        self.assertEqual(sugestao.status, "approved")
        self.assertTrue(sugestao.authorised)
        self.assertEqual(sugestao.decided_by, "42")

    def test_a_rejection_is_remembered_so_it_is_not_offered_again(self):
        self._abrir()
        self.store.add_suggestion("sess-1", title="trocar X", why="w")
        sid = self.store.load("sess-1").suggestions[0].id
        self.store.decide_suggestion("sess-1", sid, "rejected", chat_id="42")
        self.store.add_suggestion("sess-1", title="trocar X", why="w")
        sugestoes = self.store.load("sess-1").suggestions
        self.assertEqual(len(sugestoes), 1)
        self.assertEqual(sugestoes[0].status, "rejected",
                         "reabrir uma sugestao recusada ignoraria uma negativa sua")


class NotificationLedgerTests(ManifestTestCase):
    def test_a_notification_is_claimed_before_it_is_sent(self):
        # A ordem e deliberada: reiniciar entre reivindicar e enviar reenvia uma vez; reiniciar
        # depois nao reenvia. Perder a notificacao e pior que duplica-la.
        self._abrir()
        self.assertTrue(self.store.claim_notification("sess-1", "COMPLETED"))
        self.assertFalse(self.store.claim_notification("sess-1", "COMPLETED"))

    def test_a_different_state_is_a_different_notification(self):
        self._abrir()
        self.assertTrue(self.store.claim_notification("sess-1", "PAUSED_BY_GOVERNOR"))
        self.assertTrue(self.store.claim_notification("sess-1", "COMPLETED"))

    def test_a_claim_can_be_released_when_the_send_fails(self):
        self._abrir()
        self.store.claim_notification("sess-1", "COMPLETED")
        self.assertTrue(self.store.release_notification("sess-1", "COMPLETED"),
                        "release que funcionou tem de dizer que funcionou (SUB-09)")
        self.assertTrue(self.store.claim_notification("sess-1", "COMPLETED"),
                        "um envio que falhou tem de poder ser tentado de novo")

    def test_a_stuck_release_is_reported_not_swallowed(self):
        """SUB-ETAPA-B-20260814-01-09: o release que falha deixava a chave PRESA em silêncio —
        medido: 9 vereditos BLOCKED mudos numa sessão. O False é o que permite o traço."""
        from unittest import mock
        self._abrir()
        self.store.claim_notification("sess-1", "COMPLETED")
        with mock.patch.object(self.store, "_mutate",
                               side_effect=rm.ManifestWriteError("disco travado")):
            self.assertFalse(self.store.release_notification("sess-1", "COMPLETED"))

    def test_the_claim_survives_a_reload(self):
        self._abrir()
        self.store.claim_notification("sess-1", "COMPLETED")
        self.assertFalse(rm.ManifestStore().claim_notification("sess-1", "COMPLETED"))


class StateTests(ManifestTestCase):
    def test_a_declared_transition_is_persisted(self):
        self._abrir()
        self.store.set_state("sess-1", "VERIFYING_COMPLETION")
        self.assertEqual(self.store.load("sess-1").state, "VERIFYING_COMPLETION")

    def test_an_undeclared_transition_raises_instead_of_being_written(self):
        from suite_core.run_state import InvalidTransition
        self._abrir()
        self.store.set_state("sess-1", "VERIFYING_COMPLETION")
        self.store.set_state("sess-1", "COMPLETED")
        with self.assertRaises(InvalidTransition):
            self.store.set_state("sess-1", "RUNNING")
        self.assertEqual(self.store.load("sess-1").state, "COMPLETED")

    def test_the_refusal_is_recorded(self):
        from suite_core.run_state import InvalidTransition
        self._abrir()
        self.store.set_state("sess-1", "VERIFYING_COMPLETION")
        self.store.set_state("sess-1", "COMPLETED")
        with self.assertRaises(InvalidTransition):
            self.store.set_state("sess-1", "RUNNING")
        texto = (self.tmp / "gatekeeper-suite" / "telemetry.jsonl").read_text(encoding="utf-8")
        self.assertIn("run_state_invalid_transition", texto)

    def test_repeating_the_current_state_is_not_a_transition(self):
        self._abrir()
        self.store.set_state("sess-1", "RUNNING")
        self.assertEqual(self.store.load("sess-1").state, "RUNNING")


class OpenRunTests(ManifestTestCase):
    def test_only_runs_with_open_work_are_listed(self):
        self._abrir()
        self.store.open_run(session_id="sess-2", goal="fechada", plan_path="/q.md",
                            phases=[{"id": "g", "title": "g"}], planned_tests=[], acceptance=[])
        self.store.record_phase("sess-2", "g", "done")
        self.assertEqual([m.session_id for m in self.store.open_runs()], ["sess-1"])

    def test_a_corrupt_file_does_not_break_the_listing(self):
        self._abrir()
        (rm.runs_dir() / "lixo.json").write_text("{ truncado", encoding="utf-8")
        self.assertEqual([m.session_id for m in self.store.open_runs()], ["sess-1"])

    def test_no_runs_at_all_is_an_empty_list(self):
        self.assertEqual(rm.ManifestStore().open_runs(), [])


class PersistenceTests(ManifestTestCase):
    def test_a_write_that_does_not_persist_is_reported_not_assumed(self):
        self._abrir()
        original = rm.atomic_write_json

        def muda_nada(*_a, **_k):
            return None

        rm.atomic_write_json = muda_nada
        try:
            with self.assertRaises(rm.ManifestWriteError):
                self.store.record_phase("sess-1", "f1", "done")
        finally:
            rm.atomic_write_json = original
        self.assertEqual(self.store.load("sess-1").phase("f1").status, "planned")

    def test_a_corrupt_file_reads_as_absent_rather_than_crashing(self):
        self._abrir()
        rm.manifest_path("sess-1").write_text("{ truncado", encoding="utf-8")
        self.assertIsNone(self.store.load("sess-1"))

    def test_two_writers_are_serialised_by_the_lease(self):
        from suite_core.locks import FileLease
        self._abrir()
        lease = FileLease("run-manifest", directory=rm.manifest_path("sess-1").parent,
                          stale_after=30.0)
        self.assertTrue(lease.acquire())
        try:
            with self.assertRaises(rm.ManifestWriteError):
                self.store.record_phase("sess-1", "f1", "done", lease_timeout=0.0)
        finally:
            lease.release()


if __name__ == "__main__":
    unittest.main()
