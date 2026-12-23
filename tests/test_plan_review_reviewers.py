"""Transporte do painel: prompts, parsing do headless e cascata.

Três medições estão codificadas aqui como teste, porque foram elas que mudaram o desenho:

  * `--bare` **não** entra no comando: medido, ele responde "Not logged in";
  * o plano vai por **stdin**, nunca em `argv`;
  * o `result` do headless é uma **string** com o JSON dentro — precisa de segundo parse.

Nenhum teste gasta quota: o executor do subprocesso é injetado.
"""
from __future__ import annotations

import json
import subprocess
import os
import sys
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import budget as bg  # noqa: E402
from plan_review import engine as en  # noqa: E402
from plan_review import reviewers as rv  # noqa: E402


def painel(**extra):
    base = dict(plan="# Plano\n## Etapa 1\nFazer a coisa.\n", revision_hash="h" * 64,
                original_intent="quero um gate que bloqueie de verdade",
                clarifications=("sem wrapper",))
    base.update(extra)
    return en.PanelInput(**base)


def envelope(payload, *, custo=0.42, erro=False):
    return json.dumps({"type": "result", "is_error": erro, "total_cost_usd": custo,
                       "result": json.dumps(payload) if not erro else "Not logged in"})


class CriteriaTests(unittest.TestCase):
    def test_every_lens_has_criteria(self):
        for lente in en.LENSES:
            with self.subTest(lente=lente):
                self.assertTrue(rv.CRITERIA.get(lente))

    def test_criterion_ids_are_unique_across_lenses(self):
        # Votacao e arbitragem se apoiam no id: colisao entre lentes fundiria achados distintos.
        todos = [cid for criterios in rv.CRITERIA.values() for cid, _ in criterios]
        self.assertEqual(len(todos), len(set(todos)))

    def test_the_schema_refuses_extra_properties(self):
        # Campo livre vindo do modelo nao e validado por ninguem (§5).
        self.assertFalse(rv.REVIEW_SCHEMA["additionalProperties"])
        self.assertFalse(rv.ARBITER_SCHEMA["additionalProperties"])

    def test_the_schema_requires_a_status(self):
        self.assertIn("status", rv.REVIEW_SCHEMA["required"])


class PromptTests(unittest.TestCase):
    def test_the_lens_prompt_lists_its_criteria(self):
        texto, _ = rv.build_lens_prompt(en.SECURITY, painel(), limits=bg.Limits())
        for cid, _desc in rv.CRITERIA[en.SECURITY]:
            self.assertIn(cid, texto)

    def test_the_lens_prompt_separates_intent_from_the_plan(self):
        texto, _ = rv.build_lens_prompt(en.SECURITY, painel(), limits=bg.Limits())
        self.assertIn("quero um gate que bloqueie", texto)
        self.assertIn("Plano em revisão", texto)
        self.assertLess(texto.index("Pedido original"), texto.index("Plano em revisão"))

    def test_the_prompt_says_that_approved_alone_is_invalid(self):
        texto, _ = rv.build_lens_prompt(en.SECURITY, painel(), limits=bg.Limits())
        self.assertIn("'approved'", texto)
        self.assertIn("abstain", texto)

    def test_a_long_plan_is_truncated_and_the_prompt_says_so(self):
        longo = "x" * 5000
        texto, cortou = rv.build_lens_prompt(en.SECURITY, painel(plan=longo),
                                            limits=bg.Limits(max_plan_chars=100))
        self.assertTrue(cortou)
        self.assertIn("truncado", texto)

    def test_a_long_context_is_truncated_too(self):
        _texto, cortou = rv.build_lens_prompt(
            en.SECURITY, painel(original_intent="y" * 5000),
            limits=bg.Limits(max_context_chars=100))
        self.assertTrue(cortou)

    def test_the_arbiter_prompt_names_who_flagged(self):
        from plan_review import arbiter as arb
        from plan_review import findings as fd
        resultado = fd.parse_review("security", {"status": "fail", "findings": [{
            "criterionId": "SEC-04", "severity": "blocking", "planSection": "E4",
            "evidence": "e", "consequence": "c", "correction": "co"}]})
        voto = fd.consolidate([resultado, fd.parse_review("ops", {"status": "pass"})])[0]
        pedido = arb.build_request(voto, plan="# P", original_intent="a intencao real")
        texto, _ = rv.build_arbiter_prompt(pedido, limits=bg.Limits())
        self.assertIn("security", texto)
        self.assertIn("a intencao real", texto)
        self.assertIn("mantenha o achado", texto)


class CommandTests(unittest.TestCase):
    def test_the_command_does_not_use_bare(self):
        # Medido: `--bare` responde "Not logged in".
        comando = rv.headless_command("p", rv.REVIEW_SCHEMA, deadline_s=30, max_cost_usd=1.0)
        self.assertNotIn("--bare", comando)

    def test_the_command_carries_the_schema_and_the_limits(self):
        comando = rv.headless_command("p", rv.REVIEW_SCHEMA, deadline_s=30, max_cost_usd=0.5)
        self.assertIn("--json-schema", comando)
        self.assertIn("--max-turns", comando)
        self.assertIn("--no-session-persistence", comando)
        self.assertIn("0.50", comando)

    def test_the_plan_never_travels_in_argv(self):
        # §14 pede stdin, e argv fica visivel na lista de processos.
        comando = rv.headless_command("SEGREDO-DO-PLANO", rv.REVIEW_SCHEMA, deadline_s=30,
                                      max_cost_usd=1.0)
        self.assertNotIn("SEGREDO-DO-PLANO", " ".join(comando))

    def test_the_prompt_is_written_to_stdin(self):
        capturado = {}

        def runner(comando, entrada, timeout):
            capturado["entrada"] = entrada
            capturado["timeout"] = timeout
            return envelope({"status": "pass", "findings": []})

        rv.call_headless("PLANO AQUI", rv.REVIEW_SCHEMA, deadline_s=17, max_cost_usd=1.0,
                         runner=runner)
        self.assertIn(b"PLANO AQUI", capturado["entrada"])
        self.assertEqual(capturado["timeout"], 17)


class ParseTests(unittest.TestCase):
    def test_the_result_string_is_parsed_a_second_time(self):
        # Medido: `result` vem como string com o JSON dentro.
        resultado = rv.call_headless(
            "p", rv.REVIEW_SCHEMA, deadline_s=30, max_cost_usd=1.0,
            runner=lambda *_a: envelope({"status": "pass", "findings": []}))
        self.assertEqual(resultado.payload["status"], "pass")
        self.assertAlmostEqual(resultado.cost_usd, 0.42)

    def test_an_error_envelope_raises(self):
        with self.assertRaises(rv.BackendUnavailable):
            rv.call_headless("p", rv.REVIEW_SCHEMA, deadline_s=30, max_cost_usd=1.0,
                             runner=lambda *_a: envelope(None, erro=True))

    def test_noise_before_the_envelope_is_tolerated(self):
        # Hooks de plugin escrevem no stdout do filho; medido numa chamada real.
        ruido = "SessionEnd hook failed: Hook cancelled\n" + envelope(
            {"status": "pass", "findings": []})
        resultado = rv.call_headless("p", rv.REVIEW_SCHEMA, deadline_s=30, max_cost_usd=1.0,
                                     runner=lambda *_a: ruido)
        self.assertEqual(resultado.payload["status"], "pass")

    def test_output_without_an_envelope_raises(self):
        for bruto in ("", "nada de json", '{"type":"other"}'):
            with self.subTest(bruto=bruto):
                with self.assertRaises(rv.BackendUnavailable):
                    rv.call_headless("p", rv.REVIEW_SCHEMA, deadline_s=30, max_cost_usd=1.0,
                                     runner=lambda *_a, b=bruto: b)

    def test_a_result_that_is_not_json_raises(self):
        bruto = json.dumps({"type": "result", "is_error": False, "result": "isto nao e json"})
        with self.assertRaises(rv.BackendUnavailable):
            rv.call_headless("p", rv.REVIEW_SCHEMA, deadline_s=30, max_cost_usd=1.0,
                             runner=lambda *_a: bruto)


class PanelTests(unittest.TestCase):
    def _orcamento(self, **limites):
        padrao = dict(max_calls=30, max_calls_per_reviewer=3, max_cost_usd=10.0)
        padrao.update(limites)
        return bg.Budget(limits=bg.Limits(**padrao))

    def test_the_panel_runs_a_lens_through_the_caller(self):
        chamadas = []

        def caller(prompt, schema, prazo):
            chamadas.append(schema)
            return rv.CallResult(payload={"status": "pass", "findings": []}, cost_usd=0.4)

        painel_obj = rv.Panel(self._orcamento(), callers=(caller,))
        resposta = painel_obj.run_lens(en.SECURITY, painel(), 30.0)
        self.assertEqual(resposta["status"], "pass")
        self.assertIs(chamadas[0], rv.REVIEW_SCHEMA)

    def test_the_cost_is_charged_to_the_budget(self):
        orcamento = self._orcamento()
        painel_obj = rv.Panel(orcamento, callers=(
            lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []}, cost_usd=0.42),))
        painel_obj.run_lens(en.SECURITY, painel(), 30.0)
        self.assertAlmostEqual(orcamento.cost_usd, 0.42)
        self.assertEqual(orcamento.calls, 1)

    def test_a_second_caller_is_tried_when_the_first_fails(self):
        tentativas = []

        def primeiro(*_a):
            tentativas.append("primeiro")
            raise rv.BackendUnavailable("fora do ar")

        def segundo(*_a):
            tentativas.append("segundo")
            return rv.CallResult(payload={"status": "pass", "findings": []})

        painel_obj = rv.Panel(self._orcamento(), callers=(primeiro, segundo))
        painel_obj.run_lens(en.SECURITY, painel(), 30.0)
        self.assertEqual(tentativas, ["primeiro", "segundo"])

    def test_every_caller_failing_raises_backend_unavailable(self):
        def explode(*_a):
            raise OSError("fora")

        painel_obj = rv.Panel(self._orcamento(), callers=(explode, explode))
        with self.assertRaises(rv.BackendUnavailable):
            painel_obj.run_lens(en.SECURITY, painel(), 30.0)

    def test_a_timeout_moves_to_the_next_caller(self):
        def demora(*_a):
            raise subprocess.TimeoutExpired(cmd="claude", timeout=1)

        def rapido(*_a):
            return rv.CallResult(payload={"status": "pass", "findings": []})

        painel_obj = rv.Panel(self._orcamento(), callers=(demora, rapido))
        self.assertEqual(painel_obj.run_lens(en.SECURITY, painel(), 30.0)["status"], "pass")

    def test_the_budget_ceiling_stops_the_panel_instead_of_falling_through(self):
        orcamento = self._orcamento(max_calls=1, max_calls_per_reviewer=1)
        painel_obj = rv.Panel(orcamento, callers=(
            lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []}),))
        painel_obj.run_lens(en.SECURITY, painel(), 30.0)
        with self.assertRaises(bg.BudgetExceeded):
            painel_obj.run_lens(en.FEASIBILITY, painel(), 30.0)

    def test_run_reviser_repassa_prompt_e_schema_ja_montados(self):
        # Rodada 4, Fase 6: `revise()` (plan_review/revision.py) ja monta o prompt e passa
        # REVISION_SCHEMA pronto -- `run_reviser` do Panel so precisa repassar pro mesmo
        # `_call()` que `run_lens`/`run_arbiter` ja usam (cascata de callers, orcamento).
        chamadas = []

        def caller(prompt, schema, prazo):
            chamadas.append((prompt, schema))
            return rv.CallResult(payload={"plan": "corrigido"}, cost_usd=0.1)

        painel_obj = rv.Panel(self._orcamento(), callers=(caller,))
        resposta = painel_obj.run_reviser("prompt de correcao", {"foo": "bar"}, 30.0)
        self.assertEqual(resposta, {"plan": "corrigido"})
        self.assertEqual(chamadas[0], ("prompt de correcao", {"foo": "bar"}))

    def test_run_reviser_usa_o_mesmo_orcamento_e_cascata(self):
        tentativas = []

        def primeiro(*_a):
            tentativas.append("primeiro")
            raise rv.BackendUnavailable("fora do ar")

        def segundo(*_a):
            tentativas.append("segundo")
            return rv.CallResult(payload={"plan": "x"})

        painel_obj = rv.Panel(self._orcamento(), callers=(primeiro, segundo))
        painel_obj.run_reviser("p", {}, 30.0)
        self.assertEqual(tentativas, ["primeiro", "segundo"])

    def test_truncation_is_noted_for_the_outcome(self):
        orcamento = bg.Budget(limits=bg.Limits(max_plan_chars=50, max_calls=10,
                                               max_calls_per_reviewer=5))
        painel_obj = rv.Panel(orcamento, callers=(
            lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []}),))
        painel_obj.run_lens(en.SECURITY, painel(plan="z" * 500), 30.0)
        self.assertTrue(any("truncado" in n for n in painel_obj.notes))


class IntegrationTests(unittest.TestCase):
    """O motor rodando com o painel real, mas com o transporte falso."""

    def test_a_full_pass_approves(self):
        orcamento = bg.Budget(limits=bg.Limits(max_calls=20, max_calls_per_reviewer=3,
                                               max_cost_usd=10.0))
        painel_obj = rv.Panel(orcamento, callers=(
            lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []}, cost_usd=0.4),))
        desfecho = en.review(painel(), run_lens=painel_obj.run_lens,
                             run_arbiter=painel_obj.run_arbiter, budget=orcamento)
        self.assertEqual(desfecho.state, en.APPROVED)
        self.assertAlmostEqual(orcamento.cost_usd, 1.6)

    def test_a_blocking_finding_from_one_lens_reaches_the_arbiter(self):
        orcamento = bg.Budget(limits=bg.Limits(max_calls=20, max_calls_per_reviewer=3,
                                               max_cost_usd=10.0))
        bloqueante = {"criterionId": "SEC-04", "severity": "blocking", "planSection": "E4",
                      "evidence": "confia em exit code", "consequence": "libera",
                      "correction": "imprimir deny"}

        def caller(prompt, schema, _prazo):
            if schema is rv.ARBITER_SCHEMA:
                return rv.CallResult(payload={"verdict": "upheld", "rationale": "procede",
                                             "correction": "trocar a etapa 4"})
            if "segurança" in prompt:
                return rv.CallResult(payload={"status": "fail", "findings": [bloqueante]})
            return rv.CallResult(payload={"status": "pass", "findings": []})

        painel_obj = rv.Panel(orcamento, callers=(caller,))
        desfecho = en.review(painel(), run_lens=painel_obj.run_lens,
                             run_arbiter=painel_obj.run_arbiter, budget=orcamento)
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertEqual(desfecho.upheld, ("SEC-04",))

    def test_a_backend_outage_does_not_approve(self):
        orcamento = bg.Budget(limits=bg.Limits(max_calls=20, max_calls_per_reviewer=3))

        def caller(*_a):
            raise rv.BackendUnavailable("todos fora")

        painel_obj = rv.Panel(orcamento, callers=(caller,))
        desfecho = en.review(painel(), run_lens=painel_obj.run_lens, budget=orcamento)
        self.assertEqual(desfecho.state, en.CHANGES_REQUIRED)
        self.assertEqual(len(desfecho.abstentions), len(en.LENSES))


class RunnerTests(unittest.TestCase):
    """A cola: motor + transporte + store. Aprovar aqui autoriza de verdade."""

    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)
        import shutil
        import tempfile
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-run-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self._os, self._shutil = os, shutil
        from plan_review import protocol as pr
        from plan_review import store as st
        self.pr = pr
        self.store = st.PlanReviewStore()
        self.pedido = pr.build_request({
            "hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "session_id": "s1",
            "prompt_id": "p1", "tool_use_id": "t", "cwd": "/x", "permission_mode": "plan",
            "transcript_path": str(self.tmp / "nao-existe.jsonl"),
            "tool_input": {"plan": "# Plano\nFazer.\n", "planFilePath": "/p.md"}})
        self.ciclo, self.revisao, _ = self.store.capture(
            session_id="s1", prompt_id="p1", cwd="/x", plan=self.pedido.plan,
            plan_file_path="/p.md")
        from plan_review import state_machine as sm
        self.sm = sm
        self.store.set_state(self.ciclo.cycle_id, sm.REVIEWING)
        self.ciclo = self.store.cycle(self.ciclo.cycle_id)

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            self._os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            self._os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        self._shutil.rmtree(self.tmp, ignore_errors=True)

    def _runner(self, caller, *, autoridade=True, **campos):
        from plan_review.autonomy import Authority
        from plan_review.config import PlanReviewConfig
        from plan_review.manual import build_panel_runner
        configuracao = PlanReviewConfig(present=True, enabled=True, panel_enabled=True,
                                        max_cost_usd=10.0, **campos)
        # A autoridade e injetada: sem isso o resultado dependeria do piso real da maquina, e o
        # painel viraria consultivo no meio de um teste sobre aprovacao.
        poder = Authority(may_auto_approve=True, floor="balanced", autonomous=True,
                          reason="injetado") if autoridade else Authority(may_auto_approve=False)
        return build_panel_runner(configuracao, store=self.store, callers=(caller,),
                                  authority=poder)

    def test_the_default_authority_comes_from_the_real_floor(self):
        # Sem injetar, o painel consulta o piso e o `gk auto` — e nesta maquina isso significa
        # consultivo. E a integracao que o defeito de autonomia introduziu.
        from plan_review.config import PlanReviewConfig
        from plan_review.manual import build_panel_runner
        runner = build_panel_runner(
            PlanReviewConfig(present=True, enabled=True, panel_enabled=True, max_cost_usd=10.0),
            store=self.store,
            callers=(lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []}),))
        decisao = runner(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.DENY)
        self.assertIn("consultiva", decisao.reason)

    def test_a_disabled_panel_has_no_runner(self):
        from plan_review.config import PlanReviewConfig
        from plan_review.manual import build_panel_runner
        self.assertIsNone(build_panel_runner(
            PlanReviewConfig(present=True, enabled=True, panel_enabled=False),
            store=self.store))

    def test_an_approving_panel_authorizes_the_hash(self):
        runner = self._runner(
            lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []}, cost_usd=0.4))
        decisao = runner(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.ALLOW)
        self.assertTrue(self.store.authorizes(self.ciclo.cycle_id, self.revisao.revision_hash))

    def test_a_blocking_finding_denies_with_the_corrections(self):
        bloqueante = {"criterionId": "SEC-04", "severity": "blocking", "planSection": "E1",
                      "evidence": "confia em exit code", "consequence": "libera",
                      "correction": "imprimir deny explicitamente"}

        def caller(prompt, schema, _prazo):
            if schema is rv.ARBITER_SCHEMA:
                return rv.CallResult(payload={"verdict": "upheld", "rationale": "procede",
                                             "correction": "trocar a etapa 1"})
            return rv.CallResult(payload={"status": "fail", "findings": [bloqueante]})

        decisao = self._runner(caller)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.DENY)
        self.assertIn("imprimir deny", decisao.additional_context)
        self.assertEqual(self.store.cycle(self.ciclo.cycle_id).state, self.sm.CHANGES_REQUIRED)
        self.assertFalse(self.store.has_approval(self.ciclo.cycle_id,
                                                 self.revisao.revision_hash))

    def test_a_backend_outage_denies_and_never_authorizes(self):
        def caller(*_a):
            raise rv.BackendUnavailable("todos fora")

        decisao = self._runner(caller)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.DENY)
        self.assertFalse(self.store.authorizes(self.ciclo.cycle_id,
                                              self.revisao.revision_hash))

    def test_a_plan_changed_during_the_review_is_not_authorized(self):
        # O hash e reconferido no store, nao em memoria.
        def caller(*_a):
            self.store.capture(session_id="s1", prompt_id="p1", cwd="/x",
                               plan="# Plano DIFERENTE\n", plan_file_path="/p.md")
            return rv.CallResult(payload={"status": "pass", "findings": []})

        decisao = self._runner(caller)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.DENY)
        self.assertFalse(self.store.has_approval(self.ciclo.cycle_id,
                                                 self.revisao.revision_hash))

    def test_an_unavailable_intent_is_reported_as_a_caveat(self):
        # O transcript nao existe neste teste: a revisao vale, mas nao pode ser apresentada como
        # completa, porque o arbitro decidiria sem a intencao original.
        decisao = self._runner(
            lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []})
        )(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.ALLOW)
        self.assertIn("intenção original indisponível", decisao.reason)


if __name__ == "__main__":
    unittest.main()
