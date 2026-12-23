"""Abertura automática do manifesto na aprovação do plano, e ciclo de vida do arquivo.

O defeito de origem: o manifesto dependia de o agente lembrar de chamar `open_run()`. Quando ele
esquecia, o verificador de encerramento achava sessão sem manifesto e saía em silêncio — por
desenho — e o turno terminava com trabalho pela metade sem que nada reclamasse.

Todo teste aqui roda com `CLAUDE_CONFIG_DIR` apontado para um diretório temporário. Isso não é
higiene genérica: `prune()` **apaga arquivos**, e a sessão que executa esta suíte tem manifesto
próprio no diretório real. Um teste que escrevesse lá poderia apagar o registro do trabalho em
curso — o dano exato que a proteção existe para impedir.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import manifest_bootstrap as mb  # noqa: E402
from suite_core import run_manifest as rm  # noqa: E402

PLANO = """# Correcao do encaminhamento remoto

## Context
Nada aqui e fase.

## Fase A - PermissionRequest no fluxo automatico
detalhe

## Fase B: interacoes estruturadas
detalhe

## Riscos
tambem nao e fase
"""


def payload(plano=PLANO, *, sessao="s-1", prompt="p-1", is_agent=False, caminho="/tmp/plano.md"):
    return {"hook_event_name": "PostToolUse", "tool_name": "ExitPlanMode",
            "session_id": sessao, "prompt_id": prompt, "cwd": "/proj",
            "tool_response": {"plan": plano, "filePath": caminho, "isAgent": is_agent}}


class BaseIsolada(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mb-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = rm.ManifestStore()

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_isolamento_real(self):
        """Auto-verificação: o diretório em uso é o temporário, não o do usuário."""
        self.assertTrue(str(rm.runs_dir()).startswith(str(self.tmp)),
                        f"runs_dir escapou do temporario: {rm.runs_dir()}")


class TestExtracao(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_objetivo_vem_do_titulo(self):
        self.assertEqual(mb.extract_goal(PLANO), "Correcao do encaminhamento remoto")

    def test_objetivo_padrao_sem_titulo(self):
        self.assertEqual(mb.extract_goal("- lista\n- so lista"), "Execução do plano aprovado")

    def test_fases_por_cabecalho_explicito(self):
        self.assertEqual([f["id"] for f in mb.extract_phases(PLANO)], ["fase-a", "fase-b"])

    def test_secoes_comuns_nao_viram_fase(self):
        ids = [f["id"] for f in mb.extract_phases(PLANO)]
        self.assertNotIn("context", ids)
        self.assertNotIn("riscos", ids)

    def test_fallback_de_fase_unica(self):
        fases = mb.extract_phases("# Ajuste pontual\n\ntexto corrido")
        self.assertEqual([f["id"] for f in fases], [mb.FASE_PADRAO])

    def test_cabecalho_repetido_nao_duplica(self):
        fases = mb.extract_phases("## Fase 1 - a\n## Fase 1 - a de novo\n")
        self.assertEqual(len(fases), 1)

    def test_o_plural_e_secao_e_nao_fase(self):
        """`## Fases` é o cabeçalho da seção que contém as fases, não uma fase.

        A alternância casava `fase` e depois lia o `s` do plural como identificador, criando uma
        fase fantasma de id e título `fase-s`. Medido: um plano com seção `## Fases` e duas
        subfases reais abria o manifesto com três, sendo a primeira o fantasma. Ninguém a conclui,
        então a execução nunca chegaria a `COMPLETED` — ficaria tentando retomar o fantasma até
        bater o teto de ciclos, que é o modo de falha mais caro que este extrator pode produzir.
        """
        for cabecalho in ("## Fases", "## Phases", "## Etapas", "## Steps"):
            with self.subTest(cabecalho=cabecalho):
                plano = f"# Objetivo\n\n{cabecalho}\n\n### Fase 1 - coletar\nx\n\n### Fase 2 - aplicar\ny\n"
                ids = [f["id"] for f in mb.extract_phases(plano)]
                self.assertEqual(ids, ["fase-1", "fase-2"], f"fantasma em {cabecalho}")

    def test_secao_de_fases_sozinha_cai_no_padrao(self):
        """Sem nenhuma fase nomeada, uma fase única e honesta vale mais que um fantasma."""
        fases = mb.extract_phases("# Objetivo\n\n## Fases\ntexto solto\n")
        self.assertEqual([f["id"] for f in fases], [mb.FASE_PADRAO])

    def test_hash_ignora_espaco_e_crlf(self):
        self.assertEqual(mb.plan_hash("# a\n\n## b  \n"), mb.plan_hash("# a\r\n\r\n## b\r\n"))

    def test_hash_muda_com_conteudo(self):
        self.assertNotEqual(mb.plan_hash("# a"), mb.plan_hash("# b"))

    def test_chave_separa_campos(self):
        # Sem separador, ("ab","c") e ("a","bc") colidiriam e duas aprovacoes distintas
        # compartilhariam identidade.
        self.assertNotEqual(mb.approval_key("ab", "c", "h"), mb.approval_key("a", "bc", "h"))


class TestBootstrap(BaseIsolada):
    def test_abre_manifesto_com_as_fases_do_plano(self):
        resumo = mb.bootstrap(payload(), store=self.store)
        self.assertIn("aberto", resumo)
        manifesto = self.store.load("s-1")
        self.assertIsNotNone(manifesto)
        self.assertEqual([f.id for f in manifesto.phases], ["fase-a", "fase-b"])
        self.assertEqual(manifesto.goal, "Correcao do encaminhamento remoto")
        self.assertEqual(manifesto.plan_path, "/tmp/plano.md")
        self.assertTrue(manifesto.approval_key)

    def test_evento_duplicado_e_idempotente(self):
        mb.bootstrap(payload(), store=self.store)
        self.store.record_phase("s-1", "fase-a", "done", evidence=["feito"])
        self.store.record_test("s-1", "pytest -q", exit_code=0)
        antes = self.store.load("s-1")

        resumo = mb.bootstrap(payload(), store=self.store)

        self.assertIn("ja aberto", resumo)
        depois = self.store.load("s-1")
        self.assertEqual(depois.to_dict(), antes.to_dict(),
                         "evento duplicado alterou o manifesto")
        self.assertEqual(depois.phase("fase-a").status, "done")
        self.assertEqual(len(depois.tests), 1)

    def test_plano_de_subagente_nao_abre_manifesto(self):
        resumo = mb.bootstrap(payload(is_agent=True), store=self.store)
        self.assertIn("subagente", resumo)
        self.assertIsNone(self.store.load("s-1"))

    def test_sem_plano_nao_abre(self):
        p = payload()
        p["tool_response"].pop("plan")
        self.assertIn("sem plano", mb.bootstrap(p, store=self.store))
        self.assertIsNone(self.store.load("s-1"))

    def test_payload_ilegivel_nao_levanta(self):
        for entrada in ({}, {"tool_response": "texto"}, {"tool_response": {}}, None):
            self.assertIsInstance(mb.bootstrap(entrada, store=self.store), str)

    def test_plano_novo_na_mesma_sessao_abre_execucao_nova(self):
        mb.bootstrap(payload(), store=self.store)
        novo = "# Outro trabalho\n\n## Fase 1 - unica\ndetalhe\n"
        resumo = mb.bootstrap(payload(novo, prompt="p-2"), store=self.store)
        self.assertIn("aberto", resumo)
        self.assertEqual([f.id for f in self.store.load("s-1").phases], ["fase-1"])

    def test_fallback_abre_mesmo_sem_estrutura(self):
        # A impossibilidade de extrair fases detalhadas nao pode impedir a criacao do manifesto.
        mb.bootstrap(payload("texto sem cabecalho nenhum"), store=self.store)
        manifesto = self.store.load("s-1")
        self.assertEqual([f.id for f in manifesto.phases], [mb.FASE_PADRAO])


class TestCicloDeVida(BaseIsolada):
    def abrir(self, sessao="s-1"):
        return self.store.open_run(session_id=sessao, goal="g", plan_path="p",
                                   phases=[{"id": "f1", "title": "t"}], planned_tests=(),
                                   acceptance=())

    def test_nasce_ativo(self):
        self.assertEqual(self.abrir().lifecycle, rm.ACTIVE)

    def test_fechar_registra_closed_at(self):
        self.abrir()
        fechado = self.store.close_run("s-1", rm.COMPLETED)
        self.assertEqual(fechado.lifecycle, rm.COMPLETED)
        self.assertTrue(fechado.closed_at)

    def test_fechar_duas_vezes_preserva_o_primeiro(self):
        self.abrir()
        primeiro = self.store.close_run("s-1", rm.COMPLETED)
        segundo = self.store.close_run("s-1", rm.CANCELLED)
        self.assertEqual(segundo.lifecycle, rm.COMPLETED)
        self.assertEqual(segundo.closed_at, primeiro.closed_at,
                         "reescrever closed_at reiniciaria a retencao")

    def test_ativo_nao_e_removivel(self):
        self.abrir()
        self.assertIn("ativa", self.store.protected(self.store.load("s-1")))

    def test_fase_aberta_protege_mesmo_fechado(self):
        self.abrir()
        self.store.close_run("s-1", rm.ABANDONED)
        self.assertIn("aberta", self.store.protected(self.store.load("s-1")))

    def test_interacao_pendente_protege(self):
        self.abrir()
        self.store.record_phase("s-1", "f1", "done", evidence=["ok"])
        self.store.close_run("s-1", rm.ABANDONED)
        self.store.set_pending_interaction("s-1", "int-9")
        self.assertIn("int-9", self.store.protected(self.store.load("s-1")))

    def test_sessao_atual_protege(self):
        self.abrir()
        self.store.record_phase("s-1", "f1", "done", evidence=["ok"])
        self.store.close_run("s-1", rm.ABANDONED)
        self.assertIn("sessao atual",
                      self.store.protected(self.store.load("s-1"), current_session="s-1"))

    def test_reopen_volta_a_ativo(self):
        self.abrir()
        self.store.close_run("s-1", rm.EXPIRED)
        self.assertEqual(self.store.reopen("s-1").lifecycle, rm.ACTIVE)
        self.assertEqual(self.store.load("s-1").closed_at, "")

    def test_fechamento_precisa_ser_estado_terminal(self):
        self.abrir()
        with self.assertRaises(ValueError):
            self.store.close_run("s-1", rm.ACTIVE)


class TestPrune(BaseIsolada):
    def preparar(self, sessao, lifecycle, *, idade_dias=30.0):
        self.store.open_run(session_id=sessao, goal="g", plan_path="p",
                            phases=[{"id": "f1", "title": "t"}], planned_tests=(), acceptance=())
        self.store.record_phase(sessao, "f1", "done", evidence=["ok"])
        self.store.close_run(sessao, lifecycle)
        caminho = rm.manifest_path(sessao)
        antigo = time.time() - idade_dias * 86400.0
        os.utime(caminho, (antigo, antigo))
        return caminho

    def test_simula_por_padrao(self):
        caminho = self.preparar("s-velha", rm.ABANDONED)
        relatorio = self.store.prune(older_than_days=1)
        self.assertTrue(relatorio["dryRun"])
        self.assertEqual(len(relatorio["removed"]), 1)
        self.assertTrue(caminho.exists(), "dry-run apagou arquivo")

    def test_remove_quando_pedido(self):
        caminho = self.preparar("s-velha", rm.ABANDONED)
        relatorio = self.store.prune(older_than_days=1, dry_run=False)
        self.assertEqual(len(relatorio["removed"]), 1)
        self.assertFalse(caminho.exists())

    def test_dry_run_preve_exatamente_o_que_apply_faz(self):
        self.preparar("s-a", rm.ABANDONED)
        self.preparar("s-b", rm.COMPLETED)
        self.preparar("s-c", rm.ABANDONED, idade_dias=0.0)
        simulado = self.store.prune(older_than_days=1)
        aplicado = self.store.prune(older_than_days=1, dry_run=False)
        self.assertEqual([r["file"] for r in simulado["removed"]],
                         [r["file"] for r in aplicado["removed"]])

    def test_completado_exige_flag(self):
        self.preparar("s-ok", rm.COMPLETED)
        self.assertEqual(len(self.store.prune(older_than_days=1)["removed"]), 0)
        self.assertEqual(
            len(self.store.prune(older_than_days=1, include_completed=True)["removed"]), 1)

    def test_cancelado_exige_flag(self):
        self.preparar("s-x", rm.CANCELLED)
        self.assertEqual(len(self.store.prune(older_than_days=1)["removed"]), 0)
        self.assertEqual(
            len(self.store.prune(older_than_days=1, include_cancelled=True)["removed"]), 1)

    def test_dentro_da_retencao_fica(self):
        self.preparar("s-nova", rm.ABANDONED, idade_dias=0.0)
        relatorio = self.store.prune(older_than_days=14, dry_run=False)
        self.assertEqual(len(relatorio["removed"]), 0)
        self.assertIn("retencao", relatorio["kept"][0]["reason"])

    def test_ativo_sobrevive_a_retencao_zero(self):
        self.store.open_run(session_id="s-viva", goal="g", plan_path="p",
                            phases=[{"id": "f1", "title": "t"}], planned_tests=(), acceptance=())
        caminho = rm.manifest_path("s-viva")
        antigo = time.time() - 999 * 86400.0
        os.utime(caminho, (antigo, antigo))
        relatorio = self.store.prune(older_than_days=0, include_completed=True,
                                     include_cancelled=True, dry_run=False)
        self.assertEqual(len(relatorio["removed"]), 0)
        self.assertTrue(caminho.exists(), "manifesto ativo foi removido")

    def test_sessao_atual_sobrevive(self):
        caminho = self.preparar("s-atual", rm.ABANDONED)
        relatorio = self.store.prune(older_than_days=1, current_session="s-atual", dry_run=False)
        self.assertEqual(len(relatorio["removed"]), 0)
        self.assertTrue(caminho.exists())

    def test_arquivo_desconhecido_nao_e_apagado(self):
        estranho = rm.runs_dir() / "nao-e-manifesto.json"
        estranho.parent.mkdir(parents=True, exist_ok=True)
        estranho.write_text('{"algo": 1}', encoding="utf-8")
        self.store.prune(older_than_days=0, dry_run=False, include_completed=True)
        self.assertTrue(estranho.exists(), "limpeza apagou arquivo que nao entende")


class TestCompatibilidade(BaseIsolada):
    def test_manifesto_antigo_le_como_ativo(self):
        """Arquivo gravado antes dos campos de ciclo de vida. Era ativo; tem de continuar ativo."""
        antigo = {"schemaVersion": 1, "sessionId": "s-antiga", "goal": "g", "planPath": "p",
                  "planSignature": "x", "state": "RUNNING",
                  "phases": [{"id": "f1", "title": "t", "status": "planned"}],
                  "tests": [], "acceptance": [], "suggestions": [], "notified": [],
                  "lastSignatures": {}, "verifyCycles": 0,
                  "createdAt": "2026-07-01T00:00:00Z", "updatedAt": "2026-07-01T00:00:00Z"}
        manifesto = rm.RunManifest.from_dict(antigo)
        self.assertEqual(manifesto.lifecycle, rm.ACTIVE)
        self.assertEqual(manifesto.closed_at, "")
        self.assertEqual(manifesto.approval_key, "")
        self.assertEqual(manifesto.pending_interaction, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
