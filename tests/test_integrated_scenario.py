"""Cenário integrado de §15: a cadeia inteira, uma vez, com os módulos reais.

Os testes por unidade provam cada peça. Este prova a **costura** — e é onde defeitos de integração
moram, porque cada peça pode estar certa e a passagem entre elas errada. Um exemplo real: a fase só
volta a `running` quando **nenhuma** interação está aberta; nenhum teste de unidade da fase, nem
nenhum da interação, pega isso sozinho.

Só o transporte do Telegram é dublê. Manifesto, extração de fases, máquina de estados, veredito e
verificador de encerramento são os de produção, num `CLAUDE_CONFIG_DIR` temporário — o cenário
escreve, fecha e apaga, e fazer isso no diretório real apagaria o registro da sessão que roda a suíte.

A cadeia verificada, na ordem de §15:

    plano aprovado -> manifesto automático -> primeira fase iniciada -> Bash exige permissão ->
    Telegram recebe -> resolve -> execução continua -> decisão funcional -> AskUserQuestion ->
    resposta atualiza manifesto -> testes registrados -> Stop detecta fase pendente -> retoma ->
    fases terminam -> manifesto concluído -> notificação final
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import stop_verifier as sv  # noqa: E402
from suite_core import completion_check as cc  # noqa: E402
from suite_core import manifest_bootstrap as mb  # noqa: E402
from suite_core import run_manifest as rm  # noqa: E402

PLANO = """# Corrigir o encaminhamento remoto

## Context
Nao e fase.

## Fase 1 - encaminhar a permissao
detalhe

## Fase 2 - registrar a interacao
detalhe
"""


class TestCenarioIntegrado(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="e2e-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = rm.ManifestStore()
        self.sessao = "sessao-e2e"
        self.enviadas = []

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    # `collector` dublê: o coletor real leria tarefas de fundo, crons e subagentes da máquina que
    # roda o teste, e aí o veredito dependeria do que mais está aberto no computador.
    def verificar(self, **payload):
        dados = {"session_id": self.sessao, "cwd": str(self.tmp)}
        dados.update(payload)
        return sv.run(dados, collector=lambda **_: cc.Evidence(),
                      notifier=lambda mensagem, **kw: (self.enviadas.append((mensagem, kw)), True)[1],
                      publisher=lambda _m: None)

    def test_isolamento_real(self):
        self.assertTrue(str(rm.runs_dir()).startswith(str(self.tmp)))

    def test_cadeia_completa(self):
        # 1. plano aprovado -> manifesto automático, sem ninguém chamar open_run à mão
        resumo = mb.bootstrap({
            "hook_event_name": "PostToolUse", "tool_name": "ExitPlanMode",
            "session_id": self.sessao, "prompt_id": "p1", "cwd": str(self.tmp),
            "tool_response": {"plan": PLANO, "filePath": str(self.tmp / "p.md"),
                              "isAgent": False}})
        self.assertIn("aberto", resumo)
        manifesto = self.store.load(self.sessao)
        self.assertEqual([f.id for f in manifesto.phases], ["fase-1", "fase-2"])

        # 2. o manifesto existe ANTES de qualquer mutação: nada foi registrado ainda
        self.assertEqual([f.status for f in manifesto.phases], ["planned", "planned"])
        self.assertEqual(manifesto.tests, ())

        # 3. primeira fase começa
        self.store.record_phase(self.sessao, "fase-1", "running")

        # 4. Bash exige permissão -> interação aberta
        self.store.record_interaction(self.sessao, interaction_id="perm-1",
                                      type="PERMISSION_REQUEST",
                                      description="Bash: rm -rf em diretorio temporario",
                                      options=["Aprovar", "Negar", "Terminal"],
                                      channel="telegram")
        veredito = self.verificar().verdict
        self.assertEqual(veredito.state, cc.WAITING_USER, "permissao aberta nao virou WAITING_USER")
        self.assertEqual(self.store.load(self.sessao).phase("fase-1").status, "waiting_user")

        # 5. você aprova -> a fase volta a andar sozinha
        self.store.resolve_interaction(self.sessao, "perm-1", status="RESOLVED_ALLOW",
                                       resolution="allow")
        depois = self.store.load(self.sessao)
        self.assertEqual(depois.phase("fase-1").status, "running")
        self.assertEqual(depois.pending_interaction, "")

        # 6. decisão funcional -> AskUserQuestion, não prosa
        self.store.record_interaction(self.sessao, interaction_id="ask-1",
                                      type="ASK_USER_QUESTION",
                                      description="Escopo: so a fase 1, ou as duas?",
                                      options=["Fase 1", "Ambas"], channel="telegram")
        self.assertEqual(self.verificar().verdict.state, cc.WAITING_USER)
        self.store.resolve_interaction(self.sessao, "ask-1", status="RESOLVED_ALLOW",
                                       resolution="Ambas")

        # 7. fase 1 concluída com evidência; teste registrado
        alvo = self.tmp / "corrigido.py"
        alvo.write_text("# feito\n", encoding="utf-8")
        self.store.record_phase(self.sessao, "fase-1", "done", evidence=[str(alvo)])
        self.store.record_test(self.sessao, "pytest -q", exit_code=0, summary="ok")

        # 8. Stop detecta a fase 2 pendente e RETOMA em vez de encerrar
        resultado = self.verificar()
        self.assertEqual(resultado.verdict.state, cc.PENDING_WORK)
        self.assertEqual((resultado.response or {}).get("decision"), "block")
        self.assertIn("fase-2", (resultado.response or {}).get("reason", ""))

        # 9. última fase concluída -> conclusão de verdade, notificação e fechamento lógico
        self.store.record_phase(self.sessao, "fase-2", "done", evidence=[str(alvo)])
        final = self.verificar()
        self.assertIn(final.verdict.state,
                      (cc.COMPLETED, cc.COMPLETED_WITH_WARNINGS,
                       cc.COMPLETED_PENDING_SUGGESTIONS))
        self.assertTrue(final.notified, "conclusao sem notificacao")
        self.assertEqual(len(self.enviadas), 1, "notificacao duplicada ou ausente")
        fechado = self.store.load(self.sessao)
        self.assertEqual(fechado.lifecycle, rm.COMPLETED)
        self.assertTrue(fechado.closed_at)

        # 10. e o manifesto fechado e sem pendência fica elegível à limpeza, mas só com retenção
        self.assertEqual(self.store.protected(fechado), "")
        self.assertEqual(len(self.store.prune(older_than_days=14)["removed"]), 0)

    def test_notificacao_nao_duplica_no_mesmo_estado(self):
        mb.bootstrap({"session_id": self.sessao, "prompt_id": "p1", "cwd": str(self.tmp),
                      "tool_response": {"plan": "# X\n", "filePath": "", "isAgent": False}})
        self.store.record_phase(self.sessao, mb.FASE_PADRAO, "done", evidence=["x"])
        self.verificar()
        self.verificar()
        self.assertEqual(len(self.enviadas), 1)

    def test_sem_progresso_para_de_devolver(self):
        mb.bootstrap({"session_id": self.sessao, "prompt_id": "p1", "cwd": str(self.tmp),
                      "tool_response": {"plan": PLANO, "filePath": "", "isAgent": False}})
        # Duas devoluções sem nada mudar; depois a pendência vai para você em vez de encadear
        # outro `block` — é o que evita laço infinito.
        self.verificar()
        self.verificar(stop_hook_active=True)
        resultado = self.verificar(stop_hook_active=True)
        self.assertIsNone((resultado.response or {}).get("decision"))

    def test_pergunta_em_prosa_nao_cria_estado(self):
        """A regra que motivou a instrução do `SessionStart`.

        Uma pergunta feita em texto não registra interação, ninguém é notificado por ela, e o
        veredito lê o turno como concluído. É o comportamento correto do verificador — e a razão
        pela qual pedir decisão em prosa é o defeito, não a detecção.
        """
        mb.bootstrap({"session_id": self.sessao, "prompt_id": "p1", "cwd": str(self.tmp),
                      "tool_response": {"plan": "# X\n", "filePath": "", "isAgent": False}})
        self.store.record_phase(self.sessao, mb.FASE_PADRAO, "done", evidence=["x"])
        veredito = self.verificar(last_assistant_message="Qual escopo voce prefere?").verdict
        self.assertNotEqual(veredito.state, cc.WAITING_USER)
        self.assertEqual(self.store.load(self.sessao).interactions, ())

    def test_aprovacao_programatica_abre_manifesto(self):
        """Aprovação por hook (`allow` + `updatedInput`) chega pelo mesmo `PostToolUse`.

        Medido nesta máquina: a ferramenta executa nos dois caminhos, então o evento é o mesmo e o
        payload também. Não há um segundo ponto de integração a manter.
        """
        resumo = mb.bootstrap({
            "hook_event_name": "PostToolUse", "tool_name": "ExitPlanMode",
            "session_id": "sessao-programatica", "prompt_id": "p9", "cwd": str(self.tmp),
            "tool_response": {"plan": PLANO, "filePath": "", "isAgent": False}})
        self.assertIn("aberto", resumo)
        self.assertIsNotNone(self.store.load("sessao-programatica"))

    def test_subagente_nao_substitui_o_manifesto_principal(self):
        mb.bootstrap({"session_id": self.sessao, "prompt_id": "p1", "cwd": str(self.tmp),
                      "tool_response": {"plan": PLANO, "filePath": "", "isAgent": False}})
        self.store.record_phase(self.sessao, "fase-1", "done", evidence=["x"])
        antes = self.store.load(self.sessao)
        mb.bootstrap({"session_id": self.sessao, "prompt_id": "p2", "cwd": str(self.tmp),
                      "tool_response": {"plan": "# Outro\n", "filePath": "", "isAgent": True}})
        self.assertEqual(self.store.load(self.sessao).to_dict(), antes.to_dict())


if __name__ == "__main__":
    unittest.main(verbosity=2)
