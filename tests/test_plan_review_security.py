"""Segurança da revisão de planos: os cenários de §23.4 que são testáveis hoje.

O que **não** está aqui, e por quê: os cenários que exigem privilégio de sistema — substituir
arquivo protegido, derrubar serviço, socket acessado por outro usuário — não têm alvo neste degrau,
porque não existe serviço nem instalação elevada. Listá-los como verdes seria pior que deixá-los de
fora.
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
import plan_mutation_gate as pmg  # noqa: E402
from plan_review import config as cfgmod  # noqa: E402
from plan_review import state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402
from plan_review.normalize import cycle_id, revision_hash  # noqa: E402

PLANO = "# Plano\nFazer a coisa.\n"
OUTRO = "# Plano\nFazer OUTRA coisa.\n"


def payload(plano=PLANO, sessao="s1", prompt="p1", tool="ExitPlanMode"):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "session_id": sessao,
            "prompt_id": prompt, "tool_use_id": "t", "cwd": "/x", "permission_mode": "plan",
            "transcript_path": "/t",
            "tool_input": {"plan": plano, "planFilePath": "/p.md"}}


class SecurityTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sec-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.remoto = {k: os.environ.pop(k, None) for k in
                       ("GATEKEEPER_REMOTE", "GATEKEEPER_REMOTE_TOKEN",
                        "GATEKEEPER_REMOTE_CHAT_ID")}
        (self.tmp / "gatekeeper-suite").mkdir(parents=True, exist_ok=True)
        cfgmod.write_config(cfgmod.PlanReviewConfig(present=True, enabled=True,
                                                    on_undecided="deny"))

    def tearDown(self):
        for chave, valor in self.remoto.items():
            if valor is not None:
                os.environ[chave] = valor
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _gate(self, dados=None, modulo=None):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            (modulo or plan_gate).main(stdin_text=json.dumps(dados or payload()))
        saida = buffer.getvalue().strip()
        return json.loads(saida) if saida else None

    def _decisao(self, envelope):
        return None if envelope is None else \
            envelope["hookSpecificOutput"]["permissionDecision"]

    def _store(self):
        return st.PlanReviewStore()


class ForgedApprovalTests(SecurityTestCase):
    def test_an_approval_row_alone_does_not_authorize(self):
        # Forjar a linha de aprovacao nao basta: `authorizes` exige tambem o estado autorizado.
        self._gate()
        loja = self._store()
        try:
            identificador = cycle_id("s1", "p1")
            loja._conexao.execute(
                "INSERT INTO approval (cycle_id, revision_hash, kind, actor, created_at)"
                " VALUES (?,?,?,?,?)",
                (identificador, revision_hash(PLANO), "USER_EXECUTE", "intruso", "t"))
            self.assertTrue(loja.has_approval(identificador, revision_hash(PLANO)))
            self.assertFalse(loja.authorizes(identificador, revision_hash(PLANO)))
        finally:
            loja.close()
        self.assertEqual(self._decisao(self._gate()), "deny")

    def test_an_authorized_state_without_an_approval_does_not_authorize(self):
        # O inverso: forjar o estado tambem nao basta.
        self._gate()
        loja = self._store()
        try:
            identificador = cycle_id("s1", "p1")
            loja._conexao.execute(
                "UPDATE review_cycle SET state = ? WHERE cycle_id = ?",
                (sm.EXECUTION_AUTHORIZED, identificador))
            self.assertFalse(loja.authorizes(identificador, revision_hash(PLANO)))
        finally:
            loja.close()

    def test_an_approval_of_an_old_hash_does_not_authorize_the_new_plan(self):
        # §23.4: "tentativa de reaproveitar aprovacao de hash antigo".
        self._gate()
        loja = self._store()
        try:
            identificador = cycle_id("s1", "p1")
            loja.set_state(identificador, sm.WAITING_USER)
            loja.record_approval(identificador, revision_hash(PLANO), kind="USER_EXECUTE")
            loja.authorize(identificador, revision_hash(PLANO))
        finally:
            loja.close()
        self.assertEqual(self._decisao(self._gate()), "allow")
        self.assertEqual(self._decisao(self._gate(payload(plano=OUTRO))), "deny")

    def test_an_approval_from_another_cycle_does_not_travel(self):
        # §23.4: "tentativa de usar plano de outro ciclo".
        loja = self._store()
        try:
            loja.capture(session_id="s9", prompt_id="p9", cwd="/x", plan=PLANO,
                         plan_file_path="/p.md")
            outro = cycle_id("s9", "p9")
            loja.set_state(outro, sm.WAITING_USER)
            loja.record_approval(outro, revision_hash(PLANO), kind="USER_EXECUTE")
            loja.authorize(outro, revision_hash(PLANO))
        finally:
            loja.close()
        self.assertEqual(self._decisao(self._gate(payload(sessao="s1", prompt="p1"))), "deny")


class EnvironmentTests(SecurityTestCase):
    def test_gatekeeper_inside_does_not_change_the_gate(self):
        # §23.4: projeto definindo GATEKEEPER_INSIDE=1. A guarda de recursao aqui e estrutural.
        os.environ["GATEKEEPER_INSIDE"] = "1"
        try:
            self.assertEqual(self._decisao(self._gate()), "deny")
        finally:
            os.environ.pop("GATEKEEPER_INSIDE", None)

    def test_disabling_the_feature_by_env_is_not_possible(self):
        # A configuracao vem de arquivo, nao de variavel: um projeto nao desliga o gate exportando
        # algo no ambiente.
        os.environ["PLAN_REVIEW_ENABLED"] = "false"
        os.environ["GATEKEEPER_PLAN_REVIEW"] = "off"
        try:
            self.assertEqual(self._decisao(self._gate()), "deny")
        finally:
            os.environ.pop("PLAN_REVIEW_ENABLED", None)
            os.environ.pop("GATEKEEPER_PLAN_REVIEW", None)

    def test_a_project_config_file_does_not_override_the_user_one(self):
        # O gate le `<config>/plan_review.json`, nao um arquivo do repositorio.
        (self.tmp / ".gatekeeper-suite.json").write_text(
            json.dumps({"planReview": {"enabled": False}}), encoding="utf-8")
        self.assertEqual(self._decisao(self._gate()), "deny")


class MutationBypassTests(SecurityTestCase):
    def test_a_subagent_cannot_be_used_to_bypass(self):
        self._gate()
        envelope = self._gate(payload(tool="Agent"), modulo=pmg)
        self.assertEqual(self._decisao(envelope), "deny")

    def test_bash_cannot_be_used_to_bypass(self):
        self._gate()
        envelope = self._gate(payload(tool="Bash"), modulo=pmg)
        self.assertEqual(self._decisao(envelope), "deny")

    def test_an_unlisted_mcp_tool_is_not_silently_trusted(self):
        # Fica fora do escopo por decisao (§26), e o teste registra que e decisao e nao descuido.
        self._gate()
        envelope = self._gate(payload(tool="mcp__qualquer__write"), modulo=pmg)
        self.assertIsNone(self._decisao(envelope))

    def test_a_cancelled_cycle_cannot_be_revived_by_resubmitting(self):
        # §23.4 e §10: nao ignorar uma negativa anterior.
        self._gate()
        loja = self._store()
        try:
            loja.cancel(cycle_id("s1", "p1"))
        finally:
            loja.close()
        self.assertEqual(self._decisao(self._gate(payload(plano=OUTRO))), "deny")


class FailClosedSecurityTests(SecurityTestCase):
    def test_deleting_the_database_does_not_open_the_gate(self):
        self._gate()
        (self.tmp / "gatekeeper-suite" / "plan_review.db").unlink()
        # Banco recriado vazio: sem aprovacao, o modo estrito nega.
        self.assertEqual(self._decisao(self._gate()), "deny")

    def test_corrupting_the_database_does_not_open_the_gate(self):
        (self.tmp / "gatekeeper-suite" / "plan_review.db").write_bytes(b"lixo" * 100)
        self.assertEqual(self._decisao(self._gate()), "deny")

    def test_making_the_config_unreadable_does_not_open_the_gate(self):
        cfgmod.config_path().write_text("{ truncado", encoding="utf-8")
        self.assertEqual(self._decisao(self._gate()), "deny")

    def test_removing_the_config_makes_the_gate_inert_not_permissive(self):
        # Inerte e diferente de permissivo: o gate nao opina, e o prompt nativo continua valendo.
        cfgmod.config_path().unlink()
        self.assertIsNone(self._decisao(self._gate()))


if __name__ == "__main__":
    unittest.main()
