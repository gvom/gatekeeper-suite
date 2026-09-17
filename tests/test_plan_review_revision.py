# -*- coding: utf-8 -*-
"""Gerador de revisão: o LLM corrige o plano, e cada desvio vira RevisionError.

RevisionError nunca aprova nada — quem chama trata como "rodadas esgotadas". Por isso os
testes de guarda importam mais que o happy path: resposta fora do schema, plano vazio,
plano idêntico e estouro de tamanho são exatamente os buracos por onde uma "revisão"
degenerada viraria aprovação silenciosa.
"""
import unittest

from plan_review.budget import Budget, BudgetExceeded, Limits
from plan_review.engine import CHANGES_REQUIRED, Outcome
from plan_review.findings import CriterionVote, Finding
from plan_review.revision import REVISION_SCHEMA, RevisionError, build_revision_prompt, revise

PLANO = "# Plano\n\n## Fase 1\nFazer backup antes de migrar."
INTENCAO = "quero migrar o banco sem perder dados"


def _outcome():
    achado = Finding(criterion_id="SEC-01", severity="blocking", plan_section="Fase 1",
                     evidence="backup sem verificação de integridade",
                     consequence="restauração pode falhar",
                     correction="verificar checksum do backup antes de migrar")
    voto = CriterionVote(criterion_id="SEC-01", failing=("security",),
                         severity="blocking", findings=(achado,))
    return Outcome(state=CHANGES_REQUIRED,
                   corrections=("[SEC-01] Fase 1: verificar checksum do backup",),
                   upheld=("SEC-01",), votes=(voto,))


def _reviser(payload):
    """run_reviser que devolve sempre `payload`, registrando o prompt recebido."""
    chamadas = []

    def run(prompt, schema, deadline_s):
        chamadas.append((prompt, schema, deadline_s))
        return payload
    run.chamadas = chamadas
    return run


class BuildPromptTests(unittest.TestCase):
    def test_prompt_contem_plano_achados_e_intencao(self):
        prompt, cortou = build_revision_prompt(PLANO, _outcome(),
                                               original_intent=INTENCAO, limits=Limits())
        self.assertFalse(cortou)
        for trecho in (PLANO, INTENCAO, "SEC-01", "verificar checksum",
                       "backup sem verificação de integridade", '"plan"'):
            self.assertIn(trecho, prompt)

    def test_prompt_trunca_plano_gigante(self):
        limites = Limits(max_plan_chars=200)
        prompt, cortou = build_revision_prompt("x" * 5000, _outcome(),
                                               original_intent=INTENCAO, limits=limites)
        self.assertTrue(cortou)

    def test_intencao_ausente_vira_marcador(self):
        prompt, _ = build_revision_prompt(PLANO, _outcome(), original_intent="",
                                          limits=Limits())
        self.assertIn("(não disponível)", prompt)


class ReviseTests(unittest.TestCase):
    def test_happy_path_devolve_plano_revisado(self):
        run = _reviser({"plan": PLANO + "\nVerificar checksum do backup."})
        orcamento = Budget()
        revisado = revise(PLANO, _outcome(), original_intent=INTENCAO,
                          run_reviser=run, budget=orcamento)
        self.assertIn("checksum", revisado)
        self.assertNotEqual(revisado.strip(), PLANO.strip())
        # contabilizou no orçamento, como as lentes
        self.assertEqual(orcamento.calls, 1)
        # schema correto foi passado ao transporte
        self.assertIs(run.chamadas[0][1], REVISION_SCHEMA)

    def test_resposta_fora_do_schema_levanta(self):
        for payload in ({}, {"plano": "x"}, {"plan": 42}, "texto", None, []):
            with self.subTest(payload=payload):
                with self.assertRaises(RevisionError):
                    revise(PLANO, _outcome(), original_intent=INTENCAO,
                           run_reviser=_reviser(payload), budget=Budget())

    def test_plano_vazio_levanta(self):
        for vazio in ("", "   \n\t"):
            with self.subTest(vazio=vazio):
                with self.assertRaises(RevisionError):
                    revise(PLANO, _outcome(), original_intent=INTENCAO,
                           run_reviser=_reviser({"plan": vazio}), budget=Budget())

    def test_plano_identico_levanta(self):
        # idêntico módulo espaços nas bordas: revisão que não muda nada não é revisão
        for igual in (PLANO, "  " + PLANO + "\n\n"):
            with self.subTest(igual=igual):
                with self.assertRaises(RevisionError):
                    revise(PLANO, _outcome(), original_intent=INTENCAO,
                           run_reviser=_reviser({"plan": igual}), budget=Budget())

    def test_estouro_de_max_plan_chars_levanta(self):
        orcamento = Budget(limits=Limits(max_plan_chars=64))
        with self.assertRaises(RevisionError):
            revise("p", _outcome(), original_intent=INTENCAO,
                   run_reviser=_reviser({"plan": "y" * 65}), budget=orcamento)

    def test_budget_exceeded_propaga(self):
        orcamento = Budget(limits=Limits(max_calls=1))
        orcamento.charge_call("lens")  # consome o teto
        run = _reviser({"plan": PLANO + " revisado"})
        with self.assertRaises(BudgetExceeded):
            revise(PLANO, _outcome(), original_intent=INTENCAO,
                   run_reviser=run, budget=orcamento)
        self.assertEqual(run.chamadas, [])  # nem chegou a chamar o transporte

    def test_erro_do_transporte_vira_revision_error(self):
        def estoura(prompt, schema, deadline_s):
            raise RuntimeError("backend caiu")
        with self.assertRaises(RevisionError):
            revise(PLANO, _outcome(), original_intent=INTENCAO,
                   run_reviser=estoura, budget=Budget())

    def test_plan_com_envelope_json_duplicado_e_desembrulhado(self):
        # Achado ao vivo (Rodada 4, Fase 6): o modelo às vezes ecoa o formato do prompt
        # ("responda APENAS o JSON do schema") DENTRO do próprio campo `plan`.
        interno = PLANO + "\nVerificar checksum do backup."
        import json as _json
        duplicado = _json.dumps({"plan": interno}, ensure_ascii=False)
        revisado = revise(PLANO, _outcome(), original_intent=INTENCAO,
                          run_reviser=_reviser({"plan": duplicado}), budget=Budget())
        self.assertEqual(revisado, interno)

    def test_plan_que_e_json_mas_nao_bate_o_schema_nao_e_mexido(self):
        # Plano legítimo que por acaso É um objeto JSON completo (começa com `{`, termina com
        # `}`) mas não tem a forma {"plan": str} não pode ser destruído por um desembrulho
        # apressado -- só desembrulha quando o JSON interno bate com o MESMO schema.
        parece_json = '{"config": "usar timeout de 30s"}'
        revisado = revise(PLANO, _outcome(), original_intent=INTENCAO,
                          run_reviser=_reviser({"plan": parece_json}), budget=Budget())
        self.assertEqual(revisado, parece_json)


if __name__ == "__main__":
    unittest.main()
