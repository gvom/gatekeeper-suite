"""Gate de mutação: nada escreve durante revisão pendente, e nada mais é barrado além disso.

Dois erros simétricos, e os dois estão cobertos:

  * **bloquear de menos** — escrita durante revisão pendente é o requisito de §25;
  * **bloquear de mais** — um plano abandonado num pedido anterior barrando o trabalho do pedido
    seguinte, ou o gate ativo em modo `defer` travando a sessão depois de uma aprovação nativa
    legítima. Esse segundo caso é o que define o escopo declarado do hook.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import plan_mutation_gate as pmg  # noqa: E402
from plan_review import config as cfgmod  # noqa: E402
from plan_review import mutation  # noqa: E402
from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402

PLANO = "# Plano\n\nFazer a coisa.\n"


def payload(tool="Write", sessao="s1", prompt="p1"):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": sessao,
            "prompt_id": prompt, "tool_use_id": "t", "cwd": "/x", "permission_mode": "auto",
            "transcript_path": "/t", "tool_input": {"file_path": "/x/a.py", "content": "x"}}


class MutationTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pmg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.remoto = {k: os.environ.pop(k, None) for k in
                       ("GATEKEEPER_REMOTE", "GATEKEEPER_REMOTE_TOKEN",
                        "GATEKEEPER_REMOTE_CHAT_ID")}
        self.suite = self.tmp / "gatekeeper-suite"
        self.suite.mkdir(parents=True, exist_ok=True)
        self._configura(enabled=True, on_undecided="deny")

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

    def _captura(self, sessao="s1", prompt="p1", plano=PLANO):
        loja = st.PlanReviewStore()
        try:
            return loja.capture(session_id=sessao, prompt_id=prompt, cwd="/x", plan=plano,
                                plan_file_path="/p.md")
        finally:
            loja.close()

    def _autoriza(self, sessao="s1", prompt="p1", plano=PLANO):
        from plan_review.normalize import cycle_id, revision_hash
        loja = st.PlanReviewStore()
        try:
            identificador = cycle_id(sessao, prompt)
            loja.set_state(identificador, sm.WAITING_USER)
            loja.record_approval(identificador, revision_hash(plano), kind="USER_EXECUTE")
            loja.authorize(identificador, revision_hash(plano))
        finally:
            loja.close()

    def _roda(self, dados=None):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            codigo = pmg.main(stdin_text=json.dumps(dados if dados is not None else payload()))
        saida = buffer.getvalue().strip()
        return codigo, (json.loads(saida) if saida else None)

    def _bloqueou(self, envelope):
        return envelope is not None and \
            envelope["hookSpecificOutput"]["permissionDecision"] == "deny"


class BlockingTests(MutationTestCase):
    def test_a_pending_cycle_blocks_a_write(self):
        self._captura()
        _codigo, envelope = self._roda()
        self.assertTrue(self._bloqueou(envelope))
        self.assertIn("PLAN_CAPTURED", envelope["hookSpecificOutput"]["permissionDecisionReason"])

    def test_every_declared_mutating_tool_is_blocked(self):
        self._captura()
        for ferramenta in sorted(mutation.MUTATING_TOOLS):
            with self.subTest(ferramenta=ferramenta):
                _codigo, envelope = self._roda(payload(tool=ferramenta))
                self.assertTrue(self._bloqueou(envelope), ferramenta)

    def test_a_subagent_cannot_be_spawned_during_review(self):
        # Criar subagente e o caminho obvio de contornar o gate.
        self._captura()
        _codigo, envelope = self._roda(payload(tool="Agent"))
        self.assertTrue(self._bloqueou(envelope))

    def test_a_cycle_waiting_for_the_user_blocks(self):
        from plan_review.normalize import cycle_id
        self._captura()
        loja = st.PlanReviewStore()
        try:
            loja.set_state(cycle_id("s1", "p1"), sm.WAITING_USER)
        finally:
            loja.close()
        _codigo, envelope = self._roda()
        self.assertTrue(self._bloqueou(envelope))

    def test_a_cycle_under_review_blocks(self):
        from plan_review.normalize import cycle_id
        self._captura()
        loja = st.PlanReviewStore()
        try:
            loja.set_state(cycle_id("s1", "p1"), sm.REVIEWING)
        finally:
            loja.close()
        self.assertTrue(self._bloqueou(self._roda()[1]))

    def test_a_cycle_that_asked_for_changes_blocks(self):
        from plan_review.normalize import cycle_id
        self._captura()
        loja = st.PlanReviewStore()
        try:
            # Pelo caminho declarado: correcao exige que um canal de decisao tenha rodado.
            loja.set_state(cycle_id("s1", "p1"), sm.WAITING_USER)
            loja.set_state(cycle_id("s1", "p1"), sm.CHANGES_REQUIRED)
        finally:
            loja.close()
        self.assertTrue(self._bloqueou(self._roda()[1]))


class PassThroughTests(MutationTestCase):
    def test_no_cycle_at_all_does_not_interfere(self):
        codigo, envelope = self._roda()
        self.assertEqual(codigo, 0)
        self.assertIsNone(envelope)

    def test_an_authorized_cycle_does_not_interfere(self):
        self._captura()
        self._autoriza()
        codigo, envelope = self._roda()
        self.assertEqual(codigo, 0)
        self.assertIsNone(envelope, "revisao concluida nao pode continuar barrando escrita")

    def test_a_read_only_tool_is_never_blocked(self):
        self._captura()
        for ferramenta in ("Read", "Grep", "Glob", "WebFetch", "TodoWrite"):
            with self.subTest(ferramenta=ferramenta):
                _codigo, envelope = self._roda(payload(tool=ferramenta))
                self.assertIsNone(envelope, ferramenta)

    def test_a_cycle_from_another_prompt_does_not_block(self):
        # Plano abandonado num pedido anterior nao pode prender o pedido seguinte.
        self._captura(prompt="p1")
        codigo, envelope = self._roda(payload(prompt="p2"))
        self.assertEqual(codigo, 0)
        self.assertIsNone(envelope)

    def test_a_cycle_from_another_session_does_not_block(self):
        self._captura(sessao="s1")
        _codigo, envelope = self._roda(payload(sessao="s2"))
        self.assertIsNone(envelope)

    def test_a_cancelled_cycle_does_not_block_forever(self):
        from plan_review.normalize import cycle_id
        self._captura()
        loja = st.PlanReviewStore()
        try:
            loja.cancel(cycle_id("s1", "p1"))
        finally:
            loja.close()
        _codigo, envelope = self._roda()
        self.assertIsNone(envelope, "cancelado e decidido; o gate de plano ja nega o ExitPlanMode")

    def test_a_payload_without_identity_does_not_invent_a_block(self):
        self._captura()
        for campo in ("session_id", "prompt_id"):
            with self.subTest(campo=campo):
                dados = payload()
                dados[campo] = ""
                _codigo, envelope = self._roda(dados)
                self.assertIsNone(envelope)


class ScopeTests(MutationTestCase):
    """O escopo declarado: só modo estrito."""

    def test_defer_mode_also_blocks_now_that_native_approval_is_recorded(self):
        # Antes o gate era inerte no `defer`, porque um ciclo vivo podia significar "voce aprovou no
        # prompt nativo e eu nao soube". Medido: `PostToolUse|ExitPlanMode` dispara e o registrador
        # grava essa aprovacao, entao ciclo vivo volta a significar "ninguem decidiu".
        self._configura(enabled=True, on_undecided="defer")
        self._captura()
        _codigo, envelope = self._roda()
        self.assertTrue(self._bloqueou(envelope))

    def test_defer_mode_stops_blocking_after_the_native_approval_is_recorded(self):
        import plan_gate
        from plan_review.normalize import cycle_id
        self._configura(enabled=True, on_undecided="defer")
        self._captura()
        self.assertTrue(self._bloqueou(self._roda()[1]))

        loja = st.PlanReviewStore()
        try:
            resumo = plan_gate.record_native_approval({
                "hook_event_name": "PostToolUse", "tool_name": "ExitPlanMode",
                "session_id": "s1", "prompt_id": "p1", "cwd": "/x",
                "tool_response": {"plan": PLANO, "filePath": "/p.md", "isAgent": False},
            }, store=loja)
            self.assertIn("autorizado", resumo)
        finally:
            loja.close()
        self.assertIsNone(self._roda()[1], "aprovado no terminal: a escrita tem de liberar")
        self.assertEqual(st.PlanReviewStore().cycle(cycle_id("s1", "p1")).state,
                         sm.EXECUTION_AUTHORIZED)

    def test_a_disabled_feature_keeps_the_gate_inert(self):
        self._configura(enabled=False, on_undecided="deny")
        self._captura()
        self.assertIsNone(self._roda()[1])

    def test_an_absent_config_keeps_the_gate_inert(self):
        self._captura()
        cfgmod.config_path().unlink()
        codigo, envelope = self._roda()
        self.assertEqual(codigo, 0)
        self.assertIsNone(envelope)

    def test_an_mcp_tool_is_blocked_only_when_listed(self):
        self._captura()
        _codigo, envelope = self._roda(payload(tool="mcp__example__write_file"))
        self.assertIsNone(envelope, "MCP generico fica fora por decisao de escopo")

        self._configura(enabled=True, on_undecided="deny",
                        mutable_mcp_tools=("mcp__example__write_file",))
        _codigo, envelope = self._roda(payload(tool="mcp__example__write_file"))
        self.assertTrue(self._bloqueou(envelope))


class FailClosedTests(MutationTestCase):
    def test_an_unreadable_config_denies(self):
        cfgmod.config_path().write_text("{ truncado", encoding="utf-8")
        _codigo, envelope = self._roda()
        self.assertTrue(self._bloqueou(envelope))

    def test_a_corrupt_database_denies_in_strict_mode(self):
        (self.suite / "plan_review.db").write_bytes(b"nao e sqlite" * 50)
        _codigo, envelope = self._roda()
        self.assertTrue(self._bloqueou(envelope))

    def test_invalid_json_denies(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            codigo = pmg.main(stdin_text="{ nem json")
        self.assertEqual(codigo, 0)
        self.assertIn('"deny"', buffer.getvalue())

    def test_a_payload_that_is_not_an_object_denies(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            pmg.main(stdin_text="[]")
        self.assertIn('"deny"', buffer.getvalue())

    def test_an_exception_in_the_lookup_denies(self):
        original = mutation.block_reason

        def explode(*_a, **_k):
            raise RuntimeError("inesperado")

        mutation.block_reason = explode
        try:
            _codigo, envelope = self._roda()
        finally:
            mutation.block_reason = original
        self.assertTrue(self._bloqueou(envelope))

    def test_the_gate_never_exits_non_zero(self):
        for texto in ("{ nem json", "", "[]", json.dumps(payload())):
            with self.subTest(texto=texto[:20]):
                buffer = io.StringIO()
                with redirect_stdout(buffer):
                    self.assertEqual(pmg.main(stdin_text=texto), 0)

    def test_the_subprocess_exit_code_is_zero_when_blocking(self):
        import subprocess
        self._captura()
        resultado = subprocess.run(
            [sys.executable, str(ROOT / "plan_mutation_gate.py")],
            input=json.dumps(payload()).encode("utf-8"), capture_output=True, timeout=120,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.tmp),
                 "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(resultado.returncode, 0)
        envelope = json.loads(resultado.stdout.decode("utf-8").strip().splitlines()[-1])
        self.assertEqual(envelope["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
