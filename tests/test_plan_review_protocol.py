"""Protocolo: o que entra é validado, e o que sai nunca libera por omissão.

O teste que mais importa aqui é o último grupo: `pending` e `service_error` **não** são decisões
que o Claude Code entende, e traduzi-las para qualquer coisa que não seja `deny` transformaria
"ainda não sei" em liberação.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import protocol as pr  # noqa: E402


def payload(**extra):
    base = {
        "hook_event_name": "PreToolUse",
        "tool_name": "ExitPlanMode",
        "session_id": "s1",
        "prompt_id": "p1",
        "tool_use_id": "tu1",
        "cwd": "/x",
        "permission_mode": "plan",
        "transcript_path": "/t.jsonl",
        "tool_input": {"plan": "# Plano\n", "planFilePath": "/p/plan.md"},
    }
    base.update(extra)
    return base


class RequestTests(unittest.TestCase):
    def test_a_well_formed_payload_becomes_a_request(self):
        pedido = pr.build_request(payload())
        self.assertEqual(pedido.session_id, "s1")
        self.assertEqual(pedido.prompt_id, "p1")
        self.assertEqual(pedido.plan, "# Plano\n")
        self.assertEqual(pedido.plan_file_path, "/p/plan.md")
        self.assertEqual(pedido.protocol_version, pr.PROTOCOL_VERSION)

    def test_an_empty_plan_is_accepted(self):
        # O Claude Code tem ramo de plano vazio; recusar aqui inventaria erro.
        pedido = pr.build_request(payload(tool_input={"plan": "", "planFilePath": ""}))
        self.assertEqual(pedido.plan, "")

    def test_a_missing_plan_key_is_refused(self):
        # Diferente de vazio: malformado tratado como vazio criaria ciclo para plano inexistente.
        with self.assertRaises(pr.RequestError):
            pr.build_request(payload(tool_input={"planFilePath": "/p"}))

    def test_another_tool_is_refused(self):
        with self.assertRaises(pr.RequestError):
            pr.build_request(payload(tool_name="Bash"))

    def test_a_missing_session_or_prompt_is_refused(self):
        for campo in ("session_id", "prompt_id"):
            with self.subTest(campo=campo):
                with self.assertRaises(pr.RequestError):
                    pr.build_request(payload(**{campo: ""}))

    def test_a_non_object_payload_is_refused(self):
        for entrada in (None, [], "texto", 7):
            with self.subTest(entrada=entrada):
                with self.assertRaises(pr.RequestError):
                    pr.build_request(entrada)

    def test_the_request_serializes_without_inventing_fields(self):
        # `agentId`/`agentType` do protocolo original nao existem no payload real.
        dados = pr.build_request(payload()).to_dict()
        self.assertNotIn("agentId", dados)
        self.assertNotIn("agentType", dados)
        self.assertEqual(dados["operation"], pr.OPERATION_EVALUATE)


class ResponseTests(unittest.TestCase):
    def _resposta(self, **extra):
        base = {"protocolVersion": 1, "decision": "allow"}
        base.update(extra)
        return base

    def test_a_valid_response_parses(self):
        decisao = pr.parse_response(self._resposta(reason="ok", plan="# P", cycleId="c"))
        self.assertEqual(decisao.kind, pr.ALLOW)
        self.assertEqual(decisao.cycle_id, "c")

    def test_a_wrong_protocol_version_is_refused(self):
        for versao in (0, 2, "1", None):
            with self.subTest(versao=versao):
                with self.assertRaises(pr.ResponseError):
                    pr.parse_response(self._resposta(protocolVersion=versao))

    def test_an_unknown_decision_is_refused(self):
        with self.assertRaises(pr.ResponseError):
            pr.parse_response(self._resposta(decision="approve"))

    def test_a_non_string_field_is_refused(self):
        with self.assertRaises(pr.ResponseError):
            pr.parse_response(self._resposta(reason={"nested": "objeto"}))

    def test_a_non_object_response_is_refused(self):
        for bruto in (None, [], "allow"):
            with self.subTest(bruto=bruto):
                with self.assertRaises(pr.ResponseError):
                    pr.parse_response(bruto)


class HookOutputTests(unittest.TestCase):
    def test_allow_always_carries_updated_input(self):
        # §6.1: "Nao emitir apenas allow".
        saida = pr.to_hook_output(pr.Decision(kind=pr.ALLOW, plan="# P",
                                              plan_file_path="/p/plan.md"))
        interno = saida["hookSpecificOutput"]
        self.assertEqual(interno["permissionDecision"], "allow")
        self.assertEqual(interno["updatedInput"], {"plan": "# P", "planFilePath": "/p/plan.md"})

    def test_deny_carries_the_correction_channel(self):
        saida = pr.to_hook_output(pr.Decision(kind=pr.DENY, reason="precisa correcao",
                                              additional_context="troque a etapa 2"))
        interno = saida["hookSpecificOutput"]
        self.assertEqual(interno["permissionDecision"], "deny")
        self.assertIn("troque a etapa 2", interno["additionalContext"])

    def test_deny_never_carries_updated_input(self):
        saida = pr.to_hook_output(pr.Decision(kind=pr.DENY, plan="# P"))
        self.assertNotIn("updatedInput", saida["hookSpecificOutput"])

    def test_defer_is_emitted_as_itself(self):
        saida = pr.to_hook_output(pr.Decision(kind=pr.DEFER))
        self.assertEqual(saida["hookSpecificOutput"]["permissionDecision"], "defer")

    def test_pending_becomes_deny(self):
        # "Ainda nao sei" nao pode virar liberacao.
        saida = pr.to_hook_output(pr.Decision(kind=pr.PENDING))
        self.assertEqual(saida["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_service_error_becomes_deny(self):
        saida = pr.to_hook_output(pr.Decision(kind=pr.SERVICE_ERROR, reason="fora do ar"))
        self.assertEqual(saida["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_an_unknown_kind_becomes_deny_instead_of_leaking_through(self):
        for tipo in ("approve", "", "ALLOW", None):
            with self.subTest(tipo=tipo):
                saida = pr.to_hook_output(pr.Decision(kind=tipo))
                self.assertEqual(saida["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_a_system_message_travels_outside_the_hook_block(self):
        saida = pr.to_hook_output(pr.Decision(kind=pr.DENY, system_message="servico fora"))
        self.assertEqual(saida["systemMessage"], "servico fora")

    def test_the_hook_event_name_is_always_present(self):
        saida = pr.to_hook_output(pr.Decision(kind=pr.DENY))
        self.assertEqual(saida["hookSpecificOutput"]["hookEventName"], "PreToolUse")

    def test_every_declared_decision_maps_to_something_the_platform_accepts(self):
        for tipo in pr.DECISIONS:
            with self.subTest(tipo=tipo):
                emitido = pr.to_hook_output(pr.Decision(kind=tipo))
                self.assertIn(emitido["hookSpecificOutput"]["permissionDecision"],
                              pr.HOOK_DECISIONS)

    def test_only_allow_ever_produces_a_permissive_output(self):
        for tipo in pr.DECISIONS:
            with self.subTest(tipo=tipo):
                emitido = pr.to_hook_output(pr.Decision(kind=tipo))
                permissivo = emitido["hookSpecificOutput"]["permissionDecision"] == "allow"
                self.assertEqual(permissivo, tipo == pr.ALLOW)


if __name__ == "__main__":
    unittest.main()
