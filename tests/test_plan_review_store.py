"""Store do ciclo de revisão. O que ele impede é mais importante do que o que ele guarda.

Três invariantes carregam o requisito de §25:

  * a aprovação vale para um **hash**, não para um ciclo. Plano mudou, aprovação não serve;
  * `PreToolUse` e `PermissionRequest` do mesmo plano produzem **uma** revisão — a chave é
    `(session_id, prompt_id, revision_hash)`, porque `tool_use_id` não existe no segundo evento;
  * sessões diferentes não compartilham ciclo.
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

from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402

PLANO = "# Plano\n\n## Etapa 1\nFazer a coisa.\n"
OUTRO = "# Plano\n\n## Etapa 1\nFazer OUTRA coisa.\n"


class StoreTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-store-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _captura(self, plano=PLANO, sessao="s1", prompt="p1"):
        return self.store.capture(session_id=sessao, prompt_id=prompt, cwd="/x",
                                  plan=plano, plan_file_path="/p/plan.md")

    def _aprova(self, ciclo, revisao, kind="USER_EXECUTE", actor="42"):
        """Caminho declarado em §8: sem canal de decisão aberto não existe aprovação."""
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.store.record_approval(ciclo.cycle_id, revisao.revision_hash, kind=kind, actor=actor)


class CaptureTests(StoreTestCase):
    def test_capturing_a_plan_opens_a_cycle_at_plan_captured(self):
        ciclo, revisao, nova = self._captura()
        self.assertEqual(ciclo.state, sm.PLAN_CAPTURED)
        self.assertEqual(ciclo.round, 1)
        self.assertTrue(nova)
        self.assertEqual(revisao.plan_chars, len(PLANO.rstrip("\n")))

    def test_the_same_plan_twice_is_one_revision(self):
        # `PreToolUse` e, dois segundos depois, `PermissionRequest`: medido.
        self._captura()
        ciclo, _, nova = self._captura()
        self.assertFalse(nova)
        self.assertEqual(ciclo.round, 1, "o mesmo plano nao avanca rodada")
        self.assertEqual(len(self.store.revisions(ciclo.cycle_id)), 1)

    def test_a_changed_plan_is_a_new_revision_and_a_new_round(self):
        self._captura()
        ciclo, revisao, nova = self._captura(OUTRO)
        self.assertTrue(nova)
        self.assertEqual(ciclo.round, 2)
        self.assertEqual(len(self.store.revisions(ciclo.cycle_id)), 2)
        self.assertEqual(self.store.current_revision(ciclo.cycle_id).revision_hash,
                         revisao.revision_hash)

    def test_different_sessions_do_not_share_a_cycle(self):
        a, _, _ = self._captura(sessao="s1")
        b, _, _ = self._captura(sessao="s2")
        self.assertNotEqual(a.cycle_id, b.cycle_id)

    def test_different_prompts_in_one_session_do_not_share_a_cycle(self):
        a, _, _ = self._captura(prompt="p1")
        b, _, _ = self._captura(prompt="p2")
        self.assertNotEqual(a.cycle_id, b.cycle_id)

    def test_a_capture_without_a_prompt_id_is_refused(self):
        with self.assertRaises(ValueError):
            self.store.capture(session_id="s1", prompt_id="", cwd="/x", plan=PLANO,
                               plan_file_path="")

    def test_the_plan_text_is_never_persisted(self):
        self._captura()
        bruto = Path(self.store.path).read_bytes()
        self.assertNotIn(b"Fazer a coisa", bruto)


class ApprovalTests(StoreTestCase):
    def test_an_approval_authorizes_only_after_the_hash_is_confirmed(self):
        ciclo, revisao, _ = self._captura()
        self._aprova(ciclo, revisao)
        self.assertTrue(self.store.has_approval(ciclo.cycle_id, revisao.revision_hash))
        self.assertFalse(self.store.authorizes(ciclo.cycle_id, revisao.revision_hash),
                         "aprovado nao e autorizado: falta conferir o hash")
        self.store.authorize(ciclo.cycle_id, revisao.revision_hash)
        self.assertTrue(self.store.authorizes(ciclo.cycle_id, revisao.revision_hash))

    def test_an_approval_of_another_hash_never_authorizes(self):
        ciclo, revisao, _ = self._captura()
        self._aprova(ciclo, revisao)
        self.store.authorize(ciclo.cycle_id, revisao.revision_hash)
        from plan_review.normalize import revision_hash
        self.assertFalse(self.store.authorizes(ciclo.cycle_id, revision_hash(OUTRO)))

    def test_a_changed_plan_invalidates_the_authorization(self):
        # O caso central de §7 e §25.
        ciclo, revisao, _ = self._captura()
        self._aprova(ciclo, revisao)
        self.store.authorize(ciclo.cycle_id, revisao.revision_hash)
        self.assertTrue(self.store.authorizes(ciclo.cycle_id, revisao.revision_hash))

        ciclo2, revisao2, _ = self._captura(OUTRO)
        self.assertEqual(ciclo2.state, sm.PLAN_CAPTURED)
        self.assertFalse(self.store.authorizes(ciclo.cycle_id, revisao2.revision_hash))
        self.assertFalse(self.store.authorizes(ciclo.cycle_id, revisao.revision_hash),
                         "a aprovacao antiga tambem para de valer, nao so a nova falta")

    def test_authorizing_a_hash_that_is_not_current_is_refused(self):
        ciclo, revisao, _ = self._captura()
        self._aprova(ciclo, revisao)
        self._captura(OUTRO)                      # o plano mudou; o hash antigo nao e mais o atual
        with self.assertRaises(st.StoreError):
            self.store.authorize(ciclo.cycle_id, revisao.revision_hash)

    def test_approving_without_a_decision_channel_is_refused(self):
        # §8 não tem aresta de PLAN_CAPTURED para APPROVED: aprovar exige que o canal de decisão
        # tenha sido aberto — WAITING_USER no manual, REVIEWING no automático. Sem esse degrau,
        # "aprovado" não diria quem aprovou.
        ciclo, revisao, _ = self._captura()
        with self.assertRaises(sm.InvalidTransition):
            self.store.record_approval(ciclo.cycle_id, revisao.revision_hash,
                                       kind="USER_EXECUTE", actor="42")
        self.assertFalse(self.store.has_approval(ciclo.cycle_id, revisao.revision_hash))

    def test_the_automatic_channel_also_reaches_approval(self):
        ciclo, revisao, _ = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.REVIEWING)
        self.store.record_approval(ciclo.cycle_id, revisao.revision_hash,
                                   kind="AUTO_APPROVED", actor="panel")
        self.store.authorize(ciclo.cycle_id, revisao.revision_hash)
        self.assertTrue(self.store.authorizes(ciclo.cycle_id, revisao.revision_hash))

    def test_authorizing_without_an_approval_is_refused(self):
        ciclo, revisao, _ = self._captura()
        with self.assertRaises(st.StoreError):
            self.store.authorize(ciclo.cycle_id, revisao.revision_hash)

    def test_recording_the_same_approval_twice_is_idempotent(self):
        ciclo, revisao, _ = self._captura()
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        for _ in range(3):
            self.store.record_approval(ciclo.cycle_id, revisao.revision_hash,
                                       kind="USER_EXECUTE", actor="42")
        self.assertEqual(len(self.store.approvals(ciclo.cycle_id)), 1)

    def test_an_unknown_cycle_never_authorizes(self):
        self.assertFalse(self.store.authorizes("nao-existe", "h"))


class ChoiceTests(StoreTestCase):
    def test_a_choice_is_kept_with_its_feedback(self):
        ciclo, revisao, _ = self._captura()
        self.store.record_choice(ciclo.cycle_id, revisao.revision_hash, choice="USER_MODIFY",
                                 feedback="troque a etapa 2", actor="42")
        escolhas = self.store.choices(ciclo.cycle_id)
        self.assertEqual(len(escolhas), 1)
        self.assertEqual(escolhas[0]["choice"], "USER_MODIFY")
        self.assertIn("etapa 2", escolhas[0]["feedback"])

    def test_a_cancelled_cycle_stays_cancelled(self):
        # Reenviar o mesmo plano nao ressuscita a negativa: §10.
        ciclo, revisao, _ = self._captura()
        self.store.cancel(ciclo.cycle_id, actor="42")
        self.assertEqual(self.store.cycle(ciclo.cycle_id).state, sm.CANCELLED)
        with self.assertRaises(st.StoreError):
            self._captura(OUTRO)

    def test_an_invalid_state_transition_is_refused(self):
        ciclo, _, _ = self._captura()
        with self.assertRaises(sm.InvalidTransition):
            self.store.set_state(ciclo.cycle_id, sm.EXECUTION_AUTHORIZED)


class DurabilityTests(StoreTestCase):
    def test_the_cycle_survives_a_new_connection(self):
        ciclo, revisao, _ = self._captura()
        self._aprova(ciclo, revisao)
        self.store.authorize(ciclo.cycle_id, revisao.revision_hash)
        self.store.close()
        outro = st.PlanReviewStore()
        try:
            self.assertTrue(outro.authorizes(ciclo.cycle_id, revisao.revision_hash))
        finally:
            outro.close()

    def test_the_database_is_not_world_readable(self):
        self._captura()
        if os.name == "nt":
            self.skipTest("modo POSIX nao se aplica ao Windows")
        self.assertEqual(os.stat(self.store.path).st_mode & 0o077, 0)

    def test_a_corrupt_database_raises_instead_of_answering_empty(self):
        # Responder "sem aprovacao" por banco quebrado seria indistinguivel de estado legitimo.
        self.store.close()
        Path(self.store.path).write_bytes(b"isto nao e um banco sqlite" * 20)
        with self.assertRaises(Exception):
            st.PlanReviewStore()


if __name__ == "__main__":
    unittest.main()
