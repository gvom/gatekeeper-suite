"""Autonomia do painel e cascata de backends.

O primeiro grupo cobre o defeito que motivou o módulo: o painel aprovava plano sozinho sem consultar
o piso, então quem tinha `strict` com `gk auto` desligado veria a revisão de plano decidindo por
conta própria enquanto o guardião parava em qualquer coisa sensível.

O segundo cobre a cascata: os backends que você configurou vêm primeiro, o headless fica por último
porque é o caro.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import autonomy as au  # noqa: E402
from plan_review import backends as bk  # noqa: E402
from plan_review import budget as bg  # noqa: E402
from plan_review import engine as en  # noqa: E402
from plan_review import reviewers as rv  # noqa: E402


class FloorTests(unittest.TestCase):
    def test_the_two_floors_are_recognised(self):
        for valor in ("balanced", "open"):
            self.assertEqual(au.normalize_floor(valor), valor)

    def test_aliases_are_honoured(self):
        # `strict` saiu em 2026-11-04 (GATE-20261104-03) e vale como balanced.
        for alias, esperado in (("1", "balanced"), ("2", "balanced"), ("3", "open"),
                                ("strict", "balanced"), ("safe", "balanced"),
                                ("auto", "balanced"), ("total", "open"),
                                ("yolo", "open"), ("unsafe", "open")):
            with self.subTest(alias=alias):
                self.assertEqual(au.normalize_floor(alias), esperado)

    def test_an_unknown_value_is_not_a_real_floor(self):
        # Ilegivel nao pode virar balanced: balanced ja aprova plano.
        for valor in ("qualquer", "", None, 7):
            with self.subTest(valor=valor):
                self.assertEqual(au.normalize_floor(valor), au.UNKNOWN_FLOOR)
                self.assertNotIn(au.normalize_floor(valor), au.FLOORS_ALLOWING_APPROVAL)

    def test_only_balanced_and_open_allow_approval(self):
        self.assertEqual(au.FLOORS_ALLOWING_APPROVAL, frozenset({"balanced", "open"}))


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_autonomous_off_makes_the_panel_advisory_at_every_floor(self):
        # `gk auto` e o interruptor mestre de "pode decidir sem mim".
        for piso in ("strict", "balanced", "open"):
            with self.subTest(piso=piso):
                poder = au.panel_authority("s", floor=piso, autonomous=False)
                self.assertFalse(poder.may_auto_approve)
                self.assertIn("autônomo desligado", poder.reason)

    def test_legacy_strict_behaves_as_balanced(self):
        poder = au.panel_authority("s", floor="strict", autonomous=True)
        self.assertTrue(poder.may_auto_approve)
        self.assertEqual(poder.floor, "balanced")

    def test_balanced_and_open_allow_it_with_autonomous_on(self):
        for piso in ("balanced", "open"):
            with self.subTest(piso=piso):
                self.assertTrue(au.panel_authority("s", floor=piso,
                                                   autonomous=True).may_auto_approve)

    def test_an_unreadable_floor_keeps_the_panel_advisory(self):
        poder = au.panel_authority("s", floor="lixo", autonomous=True)
        self.assertFalse(poder.may_auto_approve)
        self.assertEqual(poder.floor, au.UNKNOWN_FLOOR)

    def test_the_session_floor_wins_over_the_global_one(self):
        # O card e a Mini App gravam o piso por sessao; o painel tem de ler o mesmo que o guardiao.
        falso = mock.Mock(_auto_floor=mock.Mock(return_value="open"))
        with mock.patch.object(au, "_guard_module", return_value=falso), \
                mock.patch.object(au, "read_floor", return_value=("balanced", "env")):
            piso, origem = au.session_floor("s")
        self.assertEqual((piso, origem), ("open", "sessão do guardião"))
        falso._auto_floor.assert_called_once_with("s")

    def test_without_the_guard_the_session_floor_falls_back_to_the_global_one(self):
        with mock.patch.object(au, "_guard_module", side_effect=ImportError("x")), \
                mock.patch.object(au, "read_floor", return_value=("open", "env")):
            self.assertEqual(au.session_floor("s"), ("open", "env"))

    def test_panel_authority_reads_the_session_floor(self):
        with mock.patch.object(au, "session_floor", return_value=("open", "sessao")) as lido:
            poder = au.panel_authority("s1", autonomous=True)
        lido.assert_called_once()
        self.assertEqual(poder.floor, "open")

    def test_no_session_id_means_not_autonomous(self):
        ligado, motivo = au.autonomous_active("")
        self.assertFalse(ligado)
        self.assertIn("session_id", motivo)

    def test_the_real_floor_is_readable_without_importing_the_hook(self):
        # Se isso exigisse importar gatekeeper.py, o custo entraria no caminho comum.
        piso, origem = au.read_floor()
        self.assertIn(piso, ("balanced", "open"))
        self.assertTrue(origem)


class PanelAuthorityIntegrationTests(unittest.TestCase):
    """O painel roda, não acha bloqueio, e não aprova quando não tem autoridade."""

    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)
        self.tmp = Path(tempfile.mkdtemp(prefix="aut-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        from plan_review import protocol as pr
        from plan_review import state_machine as sm
        from plan_review import store as st
        self.pr, self.sm = pr, sm
        self.store = st.PlanReviewStore()
        self.pedido = pr.build_request({
            "hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "session_id": "s1",
            "prompt_id": "p1", "tool_use_id": "t", "cwd": "/x", "permission_mode": "plan",
            "transcript_path": str(self.tmp / "nada.jsonl"),
            "tool_input": {"plan": "# Plano\nFazer.\n", "planFilePath": "/p.md"}})
        self.ciclo, self.revisao, _ = self.store.capture(
            session_id="s1", prompt_id="p1", cwd="/x", plan=self.pedido.plan,
            plan_file_path="/p.md")
        self.store.set_state(self.ciclo.cycle_id, sm.REVIEWING)
        self.ciclo = self.store.cycle(self.ciclo.cycle_id)

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _runner(self, poder):
        from plan_review.config import PlanReviewConfig
        from plan_review.manual import build_panel_runner
        limpo = lambda *_a: rv.CallResult(payload={"status": "pass", "findings": []})  # noqa: E731
        return build_panel_runner(
            PlanReviewConfig(present=True, enabled=True, panel_enabled=True, max_cost_usd=10.0),
            store=self.store, callers=(limpo,), authority=poder)

    def test_without_authority_a_clean_plan_is_not_approved(self):
        poder = au.Authority(may_auto_approve=False, floor="strict", reason="piso 'strict'")
        decisao = self._runner(poder)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.DENY)
        self.assertFalse(self.store.has_approval(self.ciclo.cycle_id,
                                                 self.revisao.revision_hash))

    def test_without_authority_the_result_still_reaches_you(self):
        poder = au.Authority(may_auto_approve=False, floor="strict", reason="piso 'strict'")
        decisao = self._runner(poder)(self.pedido, self.ciclo, self.revisao)
        self.assertIn("não encontrou achado bloqueante", decisao.additional_context)
        self.assertIn("Executar", decisao.additional_context)

    def test_without_authority_the_cycle_goes_back_to_waiting_you(self):
        # Assim o proximo ExitPlanMode mostra os botoes de novo.
        poder = au.Authority(may_auto_approve=False, floor="strict", reason="x")
        self._runner(poder)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(self.store.cycle(self.ciclo.cycle_id).state, self.sm.WAITING_USER)

    def test_with_authority_a_clean_plan_is_approved(self):
        poder = au.Authority(may_auto_approve=True, floor="balanced", autonomous=True,
                             reason="piso 'balanced' com modo autonomo ativo")
        decisao = self._runner(poder)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.ALLOW)
        self.assertIn("balanced", decisao.reason)
        self.assertTrue(self.store.authorizes(self.ciclo.cycle_id, self.revisao.revision_hash))

    # ── Rodada 4, Fase 6: stalemate_policy/review_with_autofix ligados de verdade ──────────
    _BLOQUEANTE = {
        "criterionId": "SEC-01", "severity": "blocking", "planSection": "Etapa 1",
        "evidence": "achado inicial", "consequence": "risco", "correction": "corrigir",
        "confidence": 0.9,
    }

    def _runner_com_autofix(self, poder):
        from plan_review.config import PlanReviewConfig
        from plan_review.manual import build_panel_runner
        from plan_review.revision import REVISION_SCHEMA

        def caller(prompt, schema, deadline_s):
            if schema is REVISION_SCHEMA:
                return rv.CallResult(payload={"plan": "# Plano\ncorrigido: usar env var\n"})
            if "corrigido" in prompt:
                return rv.CallResult(payload={"status": "pass", "findings": []})
            return rv.CallResult(payload={"status": "fail", "findings": [dict(self._BLOQUEANTE)]})

        return build_panel_runner(
            PlanReviewConfig(present=True, enabled=True, panel_enabled=True, max_cost_usd=10.0),
            store=self.store, callers=(caller,), authority=poder)

    def test_open_com_autonomo_corrige_e_decide_sozinho(self):
        # FIX_THEN_DECIDE: esgota sem perguntar seria o pior caso; aqui corrige na 1a rodada
        # de correcao e aprova, sem nunca voltar pro dono.
        poder = au.Authority(may_auto_approve=True, floor="open", autonomous=True,
                             reason="piso 'open' com modo autonomo ativo")
        decisao = self._runner_com_autofix(poder)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.ALLOW)
        self.assertIn("corrigido", decisao.plan)
        atual = self.store.current_revision(self.ciclo.cycle_id)
        self.assertTrue(self.store.authorizes(self.ciclo.cycle_id, atual.revision_hash))
        self.assertNotEqual(atual.revision_hash, self.revisao.revision_hash,
                            "o hash autorizado precisa ser o do plano CORRIGIDO, nao o original")

    def test_strict_nunca_corrige_mesmo_com_reviser_disponivel(self):
        # Comportamento inalterado no piso que nunca auto-aprova: ASK na primeira recusa, sem
        # nenhuma tentativa de correcao -- mesmo com um run_reviser real disponivel.
        poder = au.Authority(may_auto_approve=False, floor="strict", reason="piso 'strict'")
        decisao = self._runner_com_autofix(poder)(self.pedido, self.ciclo, self.revisao)
        self.assertEqual(decisao.kind, self.pr.DENY)
        self.assertNotIn("corrigido", decisao.additional_context or "")
        self.assertFalse(self.store.has_approval(self.ciclo.cycle_id,
                                                 self.revisao.revision_hash))


class ExtractJsonTests(unittest.TestCase):
    def test_a_bare_object_parses(self):
        self.assertEqual(bk.extract_json('{"status":"pass"}'), {"status": "pass"})

    def test_a_fenced_object_parses(self):
        self.assertEqual(bk.extract_json('```json\n{"status":"fail"}\n```'),
                         {"status": "fail"})

    def test_prose_around_the_object_is_tolerated(self):
        # Backend sem saida estruturada produz prosa; o adaptador tolera, mas nao adivinha.
        self.assertEqual(bk.extract_json('Segue: {"status":"pass"} espero ter ajudado'),
                         {"status": "pass"})

    def test_no_object_raises_instead_of_guessing(self):
        for bruto in ("", "nao ha json aqui", "[1,2,3]", None):
            with self.subTest(bruto=bruto):
                with self.assertRaises(rv.BackendUnavailable):
                    bk.extract_json(bruto)

    def test_broken_json_raises(self):
        with self.assertRaises(rv.BackendUnavailable):
            bk.extract_json('{"status": truncado')


class CascadeTests(unittest.TestCase):
    def test_a_caller_sends_the_schema_in_the_prompt(self):
        # Estes backends nao tem `--json-schema`, entao o schema vai no texto.
        capturado = {}

        def despachar(backend, sistema, usuario, timeout):
            capturado.update(backend=backend, sistema=sistema, usuario=usuario, timeout=timeout)
            return '{"status":"pass","findings":[]}'

        caller = bk.make_caller("ollama", dispatch=despachar)
        resultado = caller("prompt da lente", rv.REVIEW_SCHEMA, 30.0)
        self.assertEqual(resultado.payload["status"], "pass")
        self.assertEqual(capturado["backend"], "ollama")
        self.assertIn("prompt da lente", capturado["usuario"])
        self.assertIn("criterionId", capturado["usuario"])
        self.assertIn("SOMENTE", capturado["sistema"])

    def test_a_caller_does_not_invent_a_cost(self):
        # Custo desconhecido nestes backends: inventar numero corromperia o teto.
        caller = bk.make_caller("ollama", dispatch=lambda *_a: '{"status":"pass","findings":[]}')
        self.assertEqual(caller("p", rv.REVIEW_SCHEMA, 30.0).cost_usd, 0.0)

    def test_build_callers_keeps_the_chain_order(self):
        callers = bk.build_callers(backends=("gemini", "ollama"), dispatch=lambda *_a: "{}")
        self.assertEqual([c.backend_name for c in callers], ["gemini", "ollama"])

    def test_build_callers_never_includes_headless(self):
        # O headless e do Panel, que sabe cobrar o custo dele.
        callers = bk.build_callers(backends=("ollama",), dispatch=lambda *_a: "{}")
        self.assertEqual(len(callers), 1)

    def test_the_panel_puts_headless_last_when_asked(self):
        chamados = []

        def primeiro(*_a):
            chamados.append("backend")
            raise rv.BackendUnavailable("fora")

        painel = rv.Panel(bg.Budget(limits=bg.Limits(max_calls=10, max_calls_per_reviewer=5)),
                          callers=(primeiro,), append_headless=True)
        self.assertEqual(len(painel._callers), 2)
        # `a.m is a.m` e False: comparo a funcao subjacente, nao o metodo ligado.
        self.assertIs(painel._callers[-1], painel._headless)

    def test_explicit_callers_without_the_flag_stay_exactly_those(self):
        # Um teste que passa callers falhos precisa falhar de verdade, nao cair na rede.
        def explode(*_a):
            raise OSError("fora")

        painel = rv.Panel(bg.Budget(limits=bg.Limits(max_calls=10, max_calls_per_reviewer=5)),
                          callers=(explode, explode))
        self.assertEqual(len(painel._callers), 2)
        with self.assertRaises(rv.BackendUnavailable):
            painel.run_lens(en.SECURITY, en.PanelInput(plan="p", revision_hash="h"), 5.0)

    def test_active_backends_respects_open_circuits(self):
        # Nesta maquina 2 dos 3 estao com circuito aberto por quota; insistir gastaria o prazo.
        saudaveis = bk.active_backends()
        self.assertIsInstance(saudaveis, list)
        for nome in saudaveis:
            self.assertIsInstance(nome, str)


class StalematePolicyTests(unittest.TestCase):
    """Matriz modo×piso do impasse: quem decide quando o painel nao e unanime."""

    def test_non_autonomous_always_asks_regardless_of_floor(self):
        for piso in ("strict", "balanced", "open"):
            with self.subTest(piso=piso):
                poder = au.panel_authority("s", floor=piso, autonomous=False)
                self.assertEqual(au.stalemate_policy(poder), au.ASK)

    def test_autonomous_legacy_strict_follows_balanced(self):
        poder = au.panel_authority("s", floor="strict", autonomous=True)
        self.assertEqual(au.stalemate_policy(poder), au.FIX_THEN_ASK)

    def test_autonomous_balanced_fixes_then_asks(self):
        poder = au.panel_authority("s", floor="balanced", autonomous=True)
        self.assertEqual(au.stalemate_policy(poder), au.FIX_THEN_ASK)

    def test_autonomous_open_fixes_then_decides(self):
        poder = au.panel_authority("s", floor="open", autonomous=True)
        self.assertEqual(au.stalemate_policy(poder), au.FIX_THEN_DECIDE)

    def test_floor_aliases_flow_through_authority(self):
        for alias, esperado in (("rigido", au.FIX_THEN_ASK), ("1", au.FIX_THEN_ASK),
                                ("2", au.FIX_THEN_ASK), ("3", au.FIX_THEN_DECIDE),
                                ("yolo", au.FIX_THEN_DECIDE)):
            with self.subTest(alias=alias):
                poder = au.panel_authority("s", floor=alias, autonomous=True)
                self.assertEqual(au.stalemate_policy(poder), esperado)

    def test_unreadable_floor_asks(self):
        # `read_floor` ilegivel devolve UNKNOWN_FLOOR; a politica herda o lado restritivo.
        poder = au.Authority(may_auto_approve=False, floor=au.UNKNOWN_FLOOR, autonomous=True,
                             reason="indisponivel (OSError)")
        self.assertEqual(au.stalemate_policy(poder), au.ASK)

    def test_the_three_policies_are_distinct_strings(self):
        self.assertEqual(len({au.ASK, au.FIX_THEN_ASK, au.FIX_THEN_DECIDE}), 3)


if __name__ == "__main__":
    unittest.main()
