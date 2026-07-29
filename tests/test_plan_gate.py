"""Gate de plano: o caminho normal.

O invariante do arquivo: **só um hash aprovado e conferido como atual produz `allow`.** Todo o
resto — sem decisão, hash diferente, ciclo cancelado — não libera.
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

import plan_gate  # noqa: E402
from plan_review import config as cfgmod  # noqa: E402
from plan_review import protocol as pr  # noqa: E402
from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402

PLANO = "# Plano\n\n## Etapa 1\nFazer a coisa com acentuação.\n"
OUTRO = "# Plano\n\n## Etapa 1\nFazer OUTRA coisa.\n"


def payload(plano=PLANO, sessao="s1", prompt="p1", evento="PreToolUse"):
    return {
        "hook_event_name": evento, "tool_name": "ExitPlanMode", "session_id": sessao,
        "prompt_id": prompt, "tool_use_id": "tu1", "cwd": "/x", "permission_mode": "plan",
        "transcript_path": "/t.jsonl",
        "tool_input": {"plan": plano, "planFilePath": "/p/plan.md"},
    }


class GateTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        # `settings.json:env` é injetado no processo, então sem isto o resultado dependeria de o
        # desenvolvedor ter o Telegram ligado — e o gate iria perguntar em vez de deferir.
        self.remoto = {k: os.environ.pop(k, None) for k in
                       ("GATEKEEPER_REMOTE", "GATEKEEPER_REMOTE_TOKEN",
                        "GATEKEEPER_REMOTE_CHAT_ID")}
        self.suite = self.tmp / "gatekeeper-suite"
        self.suite.mkdir(parents=True, exist_ok=True)
        self._configura(enabled=True)

    def tearDown(self):
        for chave, valor in self.remoto.items():
            if valor is not None:
                os.environ[chave] = valor
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _configura(self, **campos):
        cfgmod.write_config(cfgmod.PlanReviewConfig(present=True, **campos))

    def _roda(self, dados=None, capsys=None):
        """Executa o gate em processo e devolve o envelope impresso, ou None."""
        import io
        from contextlib import redirect_stdout
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            codigo = plan_gate.main(stdin_text=json.dumps(dados or payload()))
        saida = buffer.getvalue().strip()
        return codigo, (json.loads(saida) if saida else None)

    def _decisao(self, envelope):
        return envelope["hookSpecificOutput"]["permissionDecision"]

    def _store(self):
        return st.PlanReviewStore()


class UndecidedTests(GateTestCase):
    def test_a_plan_with_no_decision_defers_to_the_native_prompt(self):
        codigo, envelope = self._roda()
        self.assertEqual(codigo, 0)
        self.assertEqual(self._decisao(envelope), "defer")

    def test_deferring_still_records_the_cycle_and_the_hash(self):
        self._roda()
        loja = self._store()
        try:
            from plan_review.normalize import cycle_id, revision_hash
            identificador = cycle_id("s1", "p1")
            self.assertIsNotNone(loja.cycle(identificador))
            self.assertEqual(loja.current_revision(identificador).revision_hash,
                             revision_hash(PLANO))
        finally:
            loja.close()

    def test_strict_mode_denies_instead_of_deferring(self):
        self._configura(enabled=True, on_undecided="deny")
        _codigo, envelope = self._roda()
        self.assertEqual(self._decisao(envelope), "deny")
        self.assertIn("additionalContext", envelope["hookSpecificOutput"])

    def test_the_same_plan_twice_produces_one_revision(self):
        # `PreToolUse` e, dois segundos depois, `PermissionRequest`: medido.
        self._roda(payload(evento="PreToolUse"))
        self._roda(payload(evento="PermissionRequest"))
        loja = self._store()
        try:
            from plan_review.normalize import cycle_id
            self.assertEqual(len(loja.revisions(cycle_id("s1", "p1"))), 1)
        finally:
            loja.close()

    def test_the_hook_event_name_is_echoed_back(self):
        _codigo, envelope = self._roda(payload(evento="PermissionRequest"))
        self.assertEqual(envelope["hookSpecificOutput"]["hookEventName"], "PermissionRequest")


class ApprovedTests(GateTestCase):
    def _aprova(self, plano=PLANO, sessao="s1", prompt="p1"):
        from plan_review.normalize import cycle_id, revision_hash
        loja = self._store()
        try:
            loja.capture(session_id=sessao, prompt_id=prompt, cwd="/x", plan=plano,
                         plan_file_path="/p/plan.md")
            identificador = cycle_id(sessao, prompt)
            loja.set_state(identificador, sm.WAITING_USER)
            loja.record_approval(identificador, revision_hash(plano), kind="USER_EXECUTE",
                                 actor="42")
        finally:
            loja.close()

    def test_an_approved_plan_is_allowed_with_updated_input(self):
        self._aprova()
        _codigo, envelope = self._roda()
        interno = envelope["hookSpecificOutput"]
        self.assertEqual(interno["permissionDecision"], "allow")
        self.assertEqual(interno["updatedInput"]["plan"], PLANO)
        self.assertEqual(interno["updatedInput"]["planFilePath"], "/p/plan.md")

    def test_the_second_event_of_an_approved_plan_is_also_allowed(self):
        # O `PermissionRequest` so aparece quando o hook se abstem, mas se aparecer nao pode
        # bloquear o que ja foi liberado.
        self._aprova()
        self._roda(payload(evento="PreToolUse"))
        _codigo, envelope = self._roda(payload(evento="PermissionRequest"))
        self.assertEqual(self._decisao(envelope), "allow")

    def test_an_approval_of_another_plan_does_not_allow_this_one(self):
        # O caso central: aprovacao velha nao autoriza plano novo.
        self._aprova(PLANO)
        _codigo, envelope = self._roda(payload(plano=OUTRO))
        self.assertEqual(self._decisao(envelope), "defer")
        self.assertNotIn("updatedInput", envelope["hookSpecificOutput"])

    def test_a_changed_plan_after_authorization_is_not_allowed(self):
        self._aprova(PLANO)
        self._roda()                                   # autoriza o hash de PLANO
        _codigo, envelope = self._roda(payload(plano=OUTRO))
        self.assertEqual(self._decisao(envelope), "defer")

    def test_an_approval_from_another_session_does_not_travel(self):
        self._aprova(PLANO, sessao="s1")
        _codigo, envelope = self._roda(payload(sessao="s2"))
        self.assertEqual(self._decisao(envelope), "defer")

    def test_an_approval_from_another_prompt_does_not_travel(self):
        self._aprova(PLANO, prompt="p1")
        _codigo, envelope = self._roda(payload(prompt="p2"))
        self.assertEqual(self._decisao(envelope), "defer")


class CancelledTests(GateTestCase):
    def test_a_cancelled_cycle_denies_instead_of_deferring(self):
        # Deferir devolveria a decisao ao prompt nativo, contornando a sua recusa.
        from plan_review.normalize import cycle_id
        self._roda()
        loja = self._store()
        try:
            loja.cancel(cycle_id("s1", "p1"), actor="42")
        finally:
            loja.close()
        _codigo, envelope = self._roda(payload(plano=OUTRO))
        self.assertEqual(self._decisao(envelope), "deny")
        self.assertIn("CANCELLED", envelope["hookSpecificOutput"]["permissionDecisionReason"])


class InertTests(GateTestCase):
    def test_without_a_config_file_the_gate_says_nothing(self):
        cfgmod.config_path().unlink()
        codigo, envelope = self._roda()
        self.assertEqual(codigo, 0)
        self.assertIsNone(envelope, "sem instalacao o gate nao pode opinar")

    def test_disabled_explicitly_the_gate_says_nothing(self):
        self._configura(enabled=False)
        codigo, envelope = self._roda()
        self.assertEqual(codigo, 0)
        self.assertIsNone(envelope)

    def test_a_disabled_gate_does_not_even_create_the_database(self):
        self._configura(enabled=False)
        self._roda()
        self.assertFalse((self.suite / "plan_review.db").exists())


class EncodingTests(GateTestCase):
    def test_an_accented_plan_survives_a_subprocess_with_cp1252_stdout(self):
        import subprocess
        resultado = subprocess.run(
            [sys.executable, str(ROOT / "plan_gate.py")],
            input=json.dumps(payload()).encode("utf-8"), capture_output=True, timeout=120,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.tmp),
                 "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(resultado.returncode, 0,
                         resultado.stderr.decode("utf-8", "replace"))
        envelope = json.loads(resultado.stdout.decode("utf-8"))
        self.assertEqual(self._decisao(envelope), "defer")

    def test_an_approved_accented_plan_round_trips_through_updated_input(self):
        # Se `updatedInput.plan` voltasse corrompido, o Claude Code executaria um plano diferente
        # do que foi aprovado — e o hash conferido nao seria o texto entregue.
        from plan_review.normalize import cycle_id, revision_hash
        loja = self._store()
        try:
            loja.capture(session_id="s1", prompt_id="p1", cwd="/x", plan=PLANO,
                         plan_file_path="/p/plan.md")
            loja.set_state(cycle_id("s1", "p1"), sm.WAITING_USER)
            loja.record_approval(cycle_id("s1", "p1"), revision_hash(PLANO),
                                 kind="USER_EXECUTE", actor="42")
        finally:
            loja.close()
        import subprocess
        resultado = subprocess.run(
            [sys.executable, str(ROOT / "plan_gate.py")],
            input=json.dumps(payload()).encode("utf-8"), capture_output=True, timeout=120,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.tmp),
                 "PYTHONIOENCODING": "cp1252"})
        envelope = json.loads(resultado.stdout.decode("utf-8"))
        self.assertEqual(envelope["hookSpecificOutput"]["updatedInput"]["plan"], PLANO)
        self.assertIn("acentuação", envelope["hookSpecificOutput"]["updatedInput"]["plan"])


if __name__ == "__main__":
    unittest.main()
