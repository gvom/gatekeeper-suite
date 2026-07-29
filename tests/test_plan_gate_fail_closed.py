"""Fail-closed do gate de plano. Este arquivo existe por causa de uma medição.

Sonda de 29/07: um hook que sai com `exit 1` sem output faz o Claude Code **liberar** a ferramenta,
e o transcript ainda diz "User has approved your plan" quando ninguém aprovou nada. Então §2.3 não
é excesso de zelo — é o comportamento real da plataforma, e todo caminho de erro tem de imprimir
`deny` explicitamente.

Três invariantes, e cada teste aqui é um jeito diferente de quebrar o gate:

  1. com a funcionalidade instalada, **qualquer** falha imprime `deny`;
  2. o código de saída é **sempre 0** — a decisão vive no stdout, nunca no exit code;
  3. sem instalação o gate é inerte, porque bloquear um recurso que ninguém ligou é dano.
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

import plan_gate  # noqa: E402
from plan_review import config as cfgmod  # noqa: E402

PLANO = "# Plano\n\nFazer a coisa com acentuação.\n"


def payload(**extra):
    base = {
        "hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "session_id": "s1",
        "prompt_id": "p1", "tool_use_id": "tu1", "cwd": "/x", "permission_mode": "plan",
        "transcript_path": "/t.jsonl",
        "tool_input": {"plan": PLANO, "planFilePath": "/p/plan.md"},
    }
    base.update(extra)
    return base


class FailClosedTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pg-fc-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        # `settings.json:env` é injetado no processo, então sem isto o resultado dependeria de o
        # desenvolvedor ter o Telegram ligado — e o gate iria perguntar em vez de deferir.
        self.remoto = {k: os.environ.pop(k, None) for k in
                       ("GATEKEEPER_REMOTE", "GATEKEEPER_REMOTE_TOKEN",
                        "GATEKEEPER_REMOTE_CHAT_ID")}
        self.suite = self.tmp / "gatekeeper-suite"
        self.suite.mkdir(parents=True, exist_ok=True)
        cfgmod.write_config(cfgmod.PlanReviewConfig(present=True, enabled=True))

    def tearDown(self):
        for chave, valor in self.remoto.items():
            if valor is not None:
                os.environ[chave] = valor
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _roda(self, texto=None, stream=None):
        buffer = stream if stream is not None else io.StringIO()
        with redirect_stdout(buffer):
            codigo = plan_gate.main(
                stdin_text=json.dumps(payload()) if texto is None else texto)
        return codigo, buffer.getvalue()

    def _exige_deny(self, saida, contexto=""):
        self.assertTrue(saida.strip(), f"nada foi impresso: {contexto}")
        envelope = json.loads(saida.strip().splitlines()[-1])
        self.assertEqual(envelope["hookSpecificOutput"]["permissionDecision"], "deny", contexto)
        return envelope


class PayloadTests(FailClosedTestCase):
    def test_invalid_json_on_stdin_denies(self):
        codigo, saida = self._roda("{ isto nao e json")
        self.assertEqual(codigo, 0)
        self._exige_deny(saida)

    def test_empty_stdin_denies(self):
        _codigo, saida = self._roda("")
        self._exige_deny(saida, "stdin vazio virou payload {} e nao tem plano")

    def test_a_payload_that_is_not_an_object_denies(self):
        for texto in ("[]", '"texto"', "7", "null"):
            with self.subTest(texto=texto):
                _codigo, saida = self._roda(texto)
                self._exige_deny(saida, texto)

    def test_a_missing_plan_key_denies(self):
        _codigo, saida = self._roda(json.dumps(payload(tool_input={"planFilePath": "/p"})))
        self._exige_deny(saida)

    def test_a_missing_prompt_id_denies(self):
        _codigo, saida = self._roda(json.dumps(payload(prompt_id="")))
        self._exige_deny(saida, "sem prompt_id o ciclo seria compartilhado")

    def test_another_tool_denies_instead_of_passing_through(self):
        # Se o matcher for registrado errado, o gate nao pode virar liberador universal.
        _codigo, saida = self._roda(json.dumps(payload(tool_name="Bash")))
        self._exige_deny(saida)


class ConfigTests(FailClosedTestCase):
    def test_an_unreadable_config_denies(self):
        cfgmod.config_path().write_text("{ truncado", encoding="utf-8")
        _codigo, saida = self._roda()
        envelope = self._exige_deny(saida)
        self.assertIn("systemMessage", envelope)

    def test_a_config_without_the_enabled_key_denies(self):
        # Arquivo existe, entao a funcionalidade foi instalada. Adivinhar para o lado permissivo e
        # exatamente o que §2.3 proibe.
        cfgmod.config_path().write_text(json.dumps({"planReview": {"onUndecided": "defer"}}),
                                        encoding="utf-8")
        _codigo, saida = self._roda()
        self._exige_deny(saida)

    def test_a_config_that_is_not_an_object_denies(self):
        cfgmod.config_path().write_text("[1,2,3]", encoding="utf-8")
        _codigo, saida = self._roda()
        self._exige_deny(saida)

    def test_an_invalid_on_undecided_denies(self):
        cfgmod.config_path().write_text(
            json.dumps({"planReview": {"enabled": True, "onUndecided": "allow"}}),
            encoding="utf-8")
        _codigo, saida = self._roda()
        self._exige_deny(saida, "onUndecided=allow nao existe e nao pode ser inventado")

    def test_an_absent_config_is_inert_not_blocking(self):
        cfgmod.config_path().unlink()
        codigo, saida = self._roda()
        self.assertEqual(codigo, 0)
        self.assertEqual(saida.strip(), "", "sem instalacao o gate nao opina")


class StoreFailureTests(FailClosedTestCase):
    def test_a_corrupt_database_denies(self):
        (self.suite / "plan_review.db").write_bytes(b"isto nao e sqlite" * 40)
        _codigo, saida = self._roda()
        self._exige_deny(saida)

    def test_a_broken_schema_denies(self):
        import sqlite3
        from plan_review import migrations
        caminho = self.suite / "plan_review.db"
        conexao = sqlite3.connect(str(caminho))
        try:
            migrations.migrate(conexao)
            conexao.execute("DROP TABLE approval")
            conexao.commit()
        finally:
            conexao.close()
        _codigo, saida = self._roda()
        self._exige_deny(saida, "schema incompleto responderia 'sem aprovacao' por tabela ausente")

    def test_a_database_directory_that_cannot_be_used_denies(self):
        # Um diretorio no lugar do arquivo do banco: falha de abertura, nao de logica.
        (self.suite / "plan_review.db").mkdir()
        _codigo, saida = self._roda()
        self._exige_deny(saida)

    def test_an_exception_inside_the_resolver_denies(self):
        original = plan_gate.resolve

        def explode(*_a, **_k):
            raise RuntimeError("qualquer coisa inesperada")

        plan_gate.resolve = explode
        try:
            _codigo, saida = self._roda()
        finally:
            plan_gate.resolve = original
        self._exige_deny(saida)

    def test_a_base_exception_also_denies(self):
        # `except Exception` deixaria passar KeyboardInterrupt e SystemExit, e escapar daqui e
        # liberacao. Por isso o gate captura BaseException.
        original = plan_gate.resolve

        def aborta(*_a, **_k):
            raise KeyboardInterrupt()

        plan_gate.resolve = aborta
        try:
            _codigo, saida = self._roda()
        finally:
            plan_gate.resolve = original
        self._exige_deny(saida)


class EmitTests(FailClosedTestCase):
    class StdoutQueEngasga(io.StringIO):
        """stdout que recusa qualquer coisa fora do ASCII, como um console cp1252."""

        def write(self, texto):
            if any(ord(c) > 127 for c in texto):
                raise UnicodeEncodeError("cp1252", texto, 0, 1, "simulado")
            return super().write(texto)

    def test_a_stdout_that_rejects_non_ascii_still_gets_a_decision(self):
        from plan_review.normalize import cycle_id, revision_hash
        from plan_review import state_machine as sm
        from plan_review.store import PlanReviewStore
        loja = PlanReviewStore()
        try:
            loja.capture(session_id="s1", prompt_id="p1", cwd="/x", plan=PLANO,
                         plan_file_path="/p/plan.md")
            loja.set_state(cycle_id("s1", "p1"), sm.WAITING_USER)
            loja.record_approval(cycle_id("s1", "p1"), revision_hash(PLANO),
                                 kind="USER_EXECUTE", actor="42")
        finally:
            loja.close()
        _codigo, saida = self._roda(stream=self.StdoutQueEngasga())
        envelope = json.loads(saida.strip().splitlines()[-1])
        # O plano volta escapado em \\uXXXX, que decodifica para o mesmo texto.
        self.assertEqual(envelope["hookSpecificOutput"]["updatedInput"]["plan"], PLANO)

    def test_when_serialization_itself_fails_a_minimal_deny_is_written(self):
        class JsonQuebrado:
            loads = staticmethod(json.loads)

            @staticmethod
            def dumps(*_a, **_k):
                raise TypeError("serializacao caiu")

        original = plan_gate.json
        plan_gate.json = JsonQuebrado
        try:
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                codigo = plan_gate.main(stdin_text=json.dumps(payload()))
            saida = buffer.getvalue()
        finally:
            plan_gate.json = original
        self.assertEqual(codigo, 0)
        self.assertIn('"permissionDecision":"deny"', saida.replace(" ", ""))


class ExitCodeTests(FailClosedTestCase):
    def test_the_gate_never_exits_non_zero(self):
        # `exit 1` LIBERA a ferramenta: medido. O gate nunca pode depender do codigo de saida.
        casos = ["{ nao e json", "", "[]", json.dumps(payload(tool_name="Bash")),
                 json.dumps(payload(prompt_id="")), json.dumps(payload())]
        for texto in casos:
            with self.subTest(texto=texto[:24]):
                codigo, _saida = self._roda(texto)
                self.assertEqual(codigo, 0)

    def test_the_subprocess_exit_code_is_zero_even_when_denying(self):
        import subprocess
        cfgmod.config_path().write_text("{ truncado", encoding="utf-8")
        resultado = subprocess.run(
            [sys.executable, str(ROOT / "plan_gate.py")],
            input=b"{ nem json", capture_output=True, timeout=120,
            env={**os.environ, "CLAUDE_CONFIG_DIR": str(self.tmp)})
        self.assertEqual(resultado.returncode, 0)
        envelope = json.loads(resultado.stdout.decode("utf-8").strip().splitlines()[-1])
        self.assertEqual(envelope["hookSpecificOutput"]["permissionDecision"], "deny")


if __name__ == "__main__":
    unittest.main()
