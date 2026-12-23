"""Veredito de encerramento: manifesto × evidência, sem rede e sem LLM.

O caso que dá nome ao módulo é o quarto teste desta classe: manifesto dizendo `done` e a
evidência negando. Um verificador que confia no manifesto seria só um jeito mais elaborado de a
LLM dizer "terminei".

Todo estado vem de `verify(manifesto, evidencia)`, que é pura: o coletor de evidência é injetado,
então nenhum teste depende do relógio, do git desta máquina ou da rede.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import completion_check as cc  # noqa: E402
from suite_core import run_manifest as rm  # noqa: E402

LIMPA = cc.Evidence(complete=True)


def manifesto(fases=(("f1", "done"),), testes=(("pytest", "passed", 0),),
              sugestoes=(), cycles=0) -> rm.RunManifest:
    """Manifesto mínimo. Cada fase é `(id, status)` ou `(id, status, {campos extra})`."""
    return rm.RunManifest(
        session_id="s", goal="objetivo", plan_path="/p.md",
        phases=tuple(rm.Phase(id=f[0], title=f[0], status=f[1],
                              **(f[2] if len(f) > 2 else {})) for f in fases),
        tests=tuple(rm.TestRun(command=c, status=s, exit_code=x) for c, s, x in testes),
        suggestions=tuple(sugestoes), verify_cycles=cycles)


class VerdictTests(unittest.TestCase):
    def test_everything_done_and_evidence_agrees_is_completed(self):
        veredito = cc.verify(manifesto(), LIMPA)
        self.assertEqual(veredito.state, cc.COMPLETED)
        self.assertEqual(veredito.mode, cc.MODE_MANIFEST)
        self.assertFalse(veredito.resumable)

    def test_an_open_phase_is_pending_work_not_completion(self):
        veredito = cc.verify(manifesto((("f1", "done"), ("f2", "planned"))), LIMPA)
        self.assertEqual(veredito.state, cc.PENDING_WORK)
        self.assertEqual([f.id for f in veredito.pending_phases], ["f2"])
        self.assertTrue(veredito.resumable)

    def test_a_skipped_phase_does_not_block_completion(self):
        veredito = cc.verify(manifesto((("f1", "done"), ("f2", "skipped"))), LIMPA)
        self.assertEqual(veredito.state, cc.COMPLETED)

    def test_a_phase_marked_done_whose_evidence_is_missing_is_blocked(self):
        # O caso que importa. O manifesto e minha palavra; o disco e o fato.
        fases = (("f1", "done", {"evidence": ("a.py", "b.py")}),)
        veredito = cc.verify(manifesto(fases),
                             replace(LIMPA, missing_files=("b.py",)))
        self.assertEqual(veredito.state, cc.BLOCKED)
        self.assertTrue(any("b.py" in r for r in veredito.reasons))
        self.assertFalse(veredito.resumable,
                         "retomar sozinho uma contradicao entre manifesto e disco esconderia o "
                         "problema em vez de resolve-lo")

    def test_an_unknown_phase_status_is_blocked_not_completed(self):
        veredito = cc.verify(manifesto((("f1", "inventado"),)), LIMPA)
        self.assertEqual(veredito.state, cc.BLOCKED)

    def test_incomplete_evidence_is_blocked_not_completed(self):
        veredito = cc.verify(manifesto(), cc.Evidence(complete=False,
                                                      failures=("git indisponivel",)))
        self.assertEqual(veredito.state, cc.BLOCKED)
        self.assertTrue(any("git" in r for r in veredito.reasons))


class TestOutcomeTests(unittest.TestCase):
    def test_a_failing_mandatory_test_is_failed(self):
        veredito = cc.verify(manifesto(testes=(("pytest", "failed", 1),)), LIMPA)
        self.assertEqual(veredito.state, cc.FAILED)

    def test_a_planned_test_never_run_is_pending_work(self):
        # Rodar o teste e trabalho automatico legitimo, nao ressalva.
        veredito = cc.verify(manifesto(testes=(("pytest", "not_run", None),)), LIMPA)
        self.assertEqual(veredito.state, cc.PENDING_WORK)
        self.assertIn("pytest", veredito.pending_tests)

    def test_a_test_blocked_by_an_external_limit_is_a_warning_never_a_success(self):
        veredito = cc.verify(manifesto(testes=(("pytest", "passed", 0),
                                               ("harness", "unavailable", None))), LIMPA)
        self.assertEqual(veredito.state, cc.COMPLETED_WITH_WARNINGS)
        self.assertTrue(any("harness" in w for w in veredito.warnings))

    def test_a_failing_test_outweighs_pending_phases(self):
        # Retomar fase enquanto um teste esta vermelho empilharia trabalho sobre base quebrada.
        veredito = cc.verify(manifesto((("f1", "planned"),), (("pytest", "failed", 2),)), LIMPA)
        self.assertEqual(veredito.state, cc.FAILED)


class LoopGuardTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_a_repeated_error_signature_blocks_without_waiting_for_the_cap(self):
        fase = (("f1", "blocked", {"attempts": 2, "error_signature": "abc123",
                                   "last_error": "mesma falha"}),)
        veredito = cc.verify(manifesto(fase), LIMPA, previous_signatures={"f1": "abc123"})
        self.assertEqual(veredito.state, cc.BLOCKED)
        self.assertFalse(veredito.resumable)
        self.assertTrue(any("mesma" in r.lower() or "repet" in r.lower()
                            for r in veredito.reasons))

    def test_a_new_error_on_a_blocked_phase_is_still_retryable(self):
        fase = (("f1", "blocked", {"attempts": 1, "error_signature": "novo",
                                   "last_error": "outra falha"}),)
        veredito = cc.verify(manifesto(fase), LIMPA, previous_signatures={"f1": "antigo"})
        self.assertEqual(veredito.state, cc.PENDING_WORK)
        self.assertTrue(veredito.resumable)

    def test_the_phase_attempt_cap_stops_the_retry(self):
        fase = (("f1", "blocked", {"attempts": 3, "error_signature": "x"}),)
        veredito = cc.verify(manifesto(fase), LIMPA)
        self.assertEqual(veredito.state, cc.BLOCKED)
        self.assertTrue(any("tentativa" in r for r in veredito.reasons))

    def test_the_run_cycle_cap_stops_the_retry(self):
        veredito = cc.verify(manifesto((("f1", "planned"),), cycles=5), LIMPA)
        self.assertEqual(veredito.state, cc.BLOCKED)
        self.assertFalse(veredito.resumable)

    def test_one_cycle_below_the_cap_still_resumes(self):
        veredito = cc.verify(manifesto((("f1", "planned"),), cycles=4), LIMPA)
        self.assertEqual(veredito.state, cc.PENDING_WORK)


class ActivityPrecedenceTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_a_governor_pause_precedes_every_other_verdict(self):
        # Pausa nao e fim, mesmo com uma fase pendente e um teste vermelho.
        pausa = replace(LIMPA, governor_paused=True, governor_reason="usage_threshold")
        veredito = cc.verify(manifesto((("f1", "planned"),), (("pytest", "failed", 1),)), pausa)
        self.assertEqual(veredito.state, cc.PAUSED_BY_GOVERNOR)
        self.assertIn("usage_threshold", " ".join(veredito.reasons))
        self.assertFalse(veredito.resumable, "quem retoma da pausa e o governor, nao o verificador")

    def test_a_live_subagent_is_waiting_not_completion(self):
        vivo = replace(LIMPA, live_subagents=1, subagent_detection_reliable=True)
        self.assertEqual(cc.verify(manifesto(), vivo).state, cc.WAITING_SUBAGENT)

    def test_an_unreliable_subagent_count_errs_towards_not_concluding(self):
        # A sonda nao confirmou `isSidechain`. Enquanto nao confirmar, contagem positiva com
        # deteccao duvidosa vale como espera — nunca como conclusao.
        duvidoso = replace(LIMPA, live_subagents=1, subagent_detection_reliable=False)
        veredito = cc.verify(manifesto(), duvidoso)
        self.assertEqual(veredito.state, cc.WAITING_SUBAGENT)
        self.assertTrue(any("não confirmad" in w or "não confirmad" in w
                            for w in veredito.warnings))

    def test_a_background_task_is_waiting_not_completion(self):
        # `background_tasks` vem do proprio payload do Stop, medido na sonda.
        ocupado = replace(LIMPA, background_tasks=("bash-1",))
        veredito = cc.verify(manifesto(), ocupado)
        self.assertEqual(veredito.state, cc.WAITING_TOOL)
        self.assertIn("bash-1", " ".join(veredito.reasons))

    def test_a_scheduled_cron_is_waiting_not_completion(self):
        veredito = cc.verify(manifesto(), replace(LIMPA, session_crons=("cron-9",)))
        self.assertEqual(veredito.state, cc.WAITING_TOOL)

    def test_a_pending_permission_is_waiting_for_the_user(self):
        veredito = cc.verify(manifesto((("f1", "planned"),)),
                             replace(LIMPA, pending_permission="Edit x.py"))
        self.assertEqual(veredito.state, cc.WAITING_USER)
        self.assertFalse(veredito.resumable,
                         "retomar por cima de uma permissao pendente contornaria a autorizacao")

    def test_a_cancelled_run_is_neither_completed_nor_resumed(self):
        veredito = cc.verify(manifesto((("f1", "planned"),)), replace(LIMPA, cancelled=True))
        self.assertEqual(veredito.state, cc.CANCELLED)
        self.assertFalse(veredito.resumable)


class WarningTests(unittest.TestCase):
    def test_a_todo_marker_added_by_this_run_is_a_warning(self):
        veredito = cc.verify(manifesto(), replace(LIMPA, new_markers=("a.py:12 TODO",)))
        self.assertEqual(veredito.state, cc.COMPLETED_WITH_WARNINGS)
        self.assertTrue(any("a.py:12" in w for w in veredito.warnings))

    def test_a_preexisting_marker_is_not_a_warning(self):
        # O coletor so entrega marcador ADICIONADO no diff; o verificador nao inventa varredura.
        self.assertEqual(cc.verify(manifesto(), LIMPA).state, cc.COMPLETED)

    def test_an_unresolved_error_in_the_log_blocks(self):
        veredito = cc.verify(manifesto(), replace(LIMPA, unresolved_errors=("traceback X",)))
        self.assertEqual(veredito.state, cc.BLOCKED)

    def test_uncommitted_changes_alone_do_not_block(self):
        # Trabalho nao commitado e o normal no fim de uma execucao: commit e decisao sua.
        veredito = cc.verify(manifesto(), replace(LIMPA, changed_files=("a.py",)))
        self.assertEqual(veredito.state, cc.COMPLETED)
        self.assertEqual(veredito.changed_files, ("a.py",))


class SuggestionVerdictTests(unittest.TestCase):
    def test_a_pending_suggestion_gives_its_own_completion_state(self):
        sugestao = rm.Suggestion(id="a", title="trocar X")
        veredito = cc.verify(manifesto(sugestoes=(sugestao,)), LIMPA)
        self.assertEqual(veredito.state, cc.COMPLETED_PENDING_SUGGESTIONS)
        self.assertEqual(veredito.pending_suggestions, 1)

    def test_a_decided_suggestion_is_no_longer_pending(self):
        sugestao = rm.Suggestion(id="a", title="trocar X", status="rejected")
        self.assertEqual(cc.verify(manifesto(sugestoes=(sugestao,)), LIMPA).state, cc.COMPLETED)

    def test_a_warning_outranks_a_pending_suggestion_but_both_are_reported(self):
        # As duas informacoes cabem na mesma mensagem; a ressalva e sobre o trabalho autorizado,
        # entao ela nomeia o estado, e a contagem de sugestoes viaja junto.
        sugestao = rm.Suggestion(id="a", title="trocar X")
        veredito = cc.verify(manifesto(sugestoes=(sugestao,)),
                             replace(LIMPA, new_markers=("a.py:1 FIXME",)))
        self.assertEqual(veredito.state, cc.COMPLETED_WITH_WARNINGS)
        self.assertEqual(veredito.pending_suggestions, 1)

    def test_an_unauthorised_suggestion_is_never_pending_work(self):
        # O verificador nao pode transformar sugestao em requisito.
        sugestao = rm.Suggestion(id="a", title="trocar X", status="pending")
        veredito = cc.verify(manifesto(sugestoes=(sugestao,)), LIMPA)
        self.assertEqual(veredito.pending_phases, ())
        self.assertFalse(veredito.resumable)


class EvidenceOnlyTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_no_manifest_says_so_instead_of_pretending_to_have_verified_a_plan(self):
        veredito = cc.verify(None, LIMPA)
        self.assertEqual(veredito.mode, cc.MODE_EVIDENCE_ONLY)
        self.assertTrue(any("manifesto" in w for w in veredito.warnings))
        self.assertFalse(veredito.resumable, "sem escopo declarado nao existe o que retomar")

    def test_no_manifest_with_a_clean_disk_is_completed_with_warnings_not_completed(self):
        self.assertEqual(cc.verify(None, LIMPA).state, cc.COMPLETED_WITH_WARNINGS)

    def test_no_manifest_still_blocks_on_deterministic_errors(self):
        veredito = cc.verify(None, replace(LIMPA, unresolved_errors=("traceback",)))
        self.assertEqual(veredito.state, cc.BLOCKED)

    def test_no_manifest_still_respects_a_governor_pause(self):
        veredito = cc.verify(None, replace(LIMPA, governor_paused=True))
        self.assertEqual(veredito.state, cc.PAUSED_BY_GOVERNOR)


class AuditTests(unittest.TestCase):
    def test_the_verdict_lists_what_it_looked_at(self):
        veredito = cc.verify(manifesto(), LIMPA)
        self.assertTrue(veredito.evidence_considered,
                        "um veredito sem evidencia listada nao e auditavel")
        self.assertIn("fases", " ".join(veredito.evidence_considered))

    def test_every_verdict_has_at_least_one_reason(self):
        casos = [
            (manifesto(), LIMPA),
            (manifesto((("f1", "planned"),)), LIMPA),
            (manifesto(), replace(LIMPA, governor_paused=True)),
            (manifesto(), replace(LIMPA, unresolved_errors=("x",))),
            (None, LIMPA),
        ]
        for m, e in casos:
            with self.subTest(estado=cc.verify(m, e).state):
                self.assertTrue(cc.verify(m, e).reasons)

    def test_the_state_is_always_one_of_the_declared_ones(self):
        for m, e in [(manifesto(), LIMPA), (None, LIMPA),
                     (manifesto((("f1", "x"),)), LIMPA)]:
            self.assertIn(cc.verify(m, e).state, cc.ALL_STATES)


class CollectorTests(unittest.TestCase):
    """O coletor real: só ele toca disco, e uma falha dele nunca vira conclusão."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cc-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_payload_fields_are_carried_through_verbatim(self):
        evidencia = cc.collect(payload={"background_tasks": [{"id": "bash-1"}],
                                        "session_crons": [{"id": "c1"}],
                                        "cwd": str(self.tmp)}, manifest=None)
        self.assertEqual(evidencia.background_tasks, ("bash-1",))
        self.assertEqual(evidencia.session_crons, ("c1",))

    def test_a_declared_file_that_is_absent_is_reported_as_missing(self):
        presente = self.tmp / "existe.py"
        presente.write_text("x", encoding="utf-8")
        m = rm.RunManifest(session_id="s", phases=(
            rm.Phase(id="f1", title="f1", status="done", evidence=(str(presente), str(self.tmp / "nao.py"))),))
        evidencia = cc.collect(payload={"cwd": str(self.tmp)}, manifest=m)
        self.assertEqual(evidencia.missing_files, (str(self.tmp / "nao.py"),))

    def test_a_non_path_evidence_entry_is_not_treated_as_a_missing_file(self):
        # Evidencia tambem e comando e criterio de aceite; cobrar existencia deles daria
        # BLOCKED falso em toda execucao.
        m = rm.RunManifest(session_id="s", phases=(
            rm.Phase(id="f1", title="f1", status="done", evidence=("pytest tests/ passou",)),))
        self.assertEqual(cc.collect(payload={"cwd": str(self.tmp)}, manifest=m).missing_files, ())

    def _grava_ask(self, estado: str, idade_s: float) -> None:
        (self.tmp / "gatekeeper_remote_asks.json").write_text(json.dumps({"asks": {"n1": {
            "state": estado, "ts": time.time() - idade_s, "attempts": 1,
            "message_id": 7, "cache_key": "abc", "text": "Guardian pede confirmacao\nEdit x.py",
        }}}), encoding="utf-8")

    def test_a_fresh_pending_ask_is_read_from_the_real_record_shape(self):
        # O registro do guardiao nao tem campo `tool`; o rotulo sai de `text`.
        self._grava_ask("pending", 30.0)
        evidencia = cc.collect(payload={"cwd": str(self.tmp)}, manifest=None)
        self.assertIn("Edit x.py", evidencia.pending_permission)

    def test_a_stale_pending_ask_does_not_freeze_the_verdict_forever(self):
        # Medido: esta maquina tem dois `pending` de 42h e 66h. Sem o corte de idade, todo
        # veredito ficaria em WAITING_USER.
        self._grava_ask("pending", 60 * 3600.0)
        self.assertEqual(cc.collect(payload={"cwd": str(self.tmp)}, manifest=None)
                         .pending_permission, "")

    def test_an_answered_ask_is_not_a_pending_permission(self):
        self._grava_ask("answered_remote", 30.0)
        self.assertEqual(cc.collect(payload={"cwd": str(self.tmp)}, manifest=None)
                         .pending_permission, "")

    def test_a_collector_failure_marks_the_evidence_incomplete(self):
        evidencia = cc.collect(payload={"cwd": str(self.tmp / "nao-existe")}, manifest=None)
        self.assertTrue(evidencia.failures)
        self.assertFalse(evidencia.complete)
        self.assertEqual(cc.verify(None, evidencia).state, cc.BLOCKED)


if __name__ == "__main__":
    unittest.main()
