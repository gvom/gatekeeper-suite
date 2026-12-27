"""Lacunas achadas na conferência final da rodada 12 (GATE-20261223-05, 08, 14 e 25)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "gatekeeper")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import gatekeeper as gk  # noqa: E402
import stop_verifier as sv  # noqa: E402
from plan_review import config as rc, reviewers as rv  # noqa: E402
from suite_core import completion_check as cc, live_mirror, session_outcome as so, stopped_card as sc  # noqa: E402
from suite_core import transcript_tail  # noqa: E402
from suite_core.miniapp import decision_inbox  # noqa: E402
from suite_core.run_manifest import ManifestStore  # noqa: E402
from suite_core.session_mode import SessionMode  # noqa: E402
from suite_core.work_checks import read_shell  # noqa: E402


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aud-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp), "GATEKEEPER_UI_LANGUAGE": "pt"})
        p.start()
        self.addCleanup(p.stop)


class PerguntaTests(_Base):
    def test_pergunta_com_opcoes_ou_frase_curta_depois(self):
        self.assertEqual(sc.final_question("Achei dois caminhos.\n\nQual banco uso?\n- A: Postgres\n- B: MySQL"),
                         "Qual banco uso?\n- A: Postgres\n- B: MySQL")
        self.assertIn("Qual banco uso?", sc.final_question("**Qual banco uso?**\n1. A\n2. B\n\nRecomendo o A."))

    def test_titulo_ou_texto_longo_depois_nao_e_pergunta(self):
        for texto in ("## O que mudou?\n- botão novo", "Por que falhou?\nFoi o cache.\nJá corrigi.\nTudo pronto.",
                      "Algo mais?\n- sim", "Usei x?\n" + "a" * 300, "**O que mudou?**\n- botão novo\n- teste novo",
                      "Why did it fail?\n- stale cache\n- fixed now", "Por que falhou? Foi o cache.", "Usei `a?b`."):
            self.assertEqual(sc.final_question(texto), "", texto)

    def test_formatos_de_opcao(self):
        for depois in ("\n**A)** Postgres\n**B)** MySQL", "\n**A** - Postgres\n**B** - MySQL", "\nOpção A: x\nOpção B: y",
                       "\n| a | b |\n|---|---|\n| 1 | 2 |", "\n- A: x\n  mais detalhe\n- B: y", "\n* A\n* B", " (A ou B)",
                       " Recomendo Postgres.", "\nAguardo sua resposta."):
            self.assertTrue(sc.final_question("Achei dois.\nQual banco uso?" + depois).startswith("Qual banco uso?"), depois)

    def test_so_pedir_licenca_para_seguir_nao_e_escolha(self):
        for texto in ("Posso continuar?", "Quer que eu continue com a próxima fase?", "Should I proceed with phase 3?",
                      "Fase 1 pronta. Posso continuar?", "A fase 1 está pronta, posso continuar?", "Posso começar a fase 2?",
                      "Posso continuar com a implementação?", "Posso seguir em frente?", "Deseja que eu continue?",
                      "Posso continuar com a fase seguinte?", "Devo seguir com o plano aprovado?", "Sigo para a próxima fase?",
                      "Would you like me to continue?", "Do you want me to go ahead?", "Faz sentido?",
                      "Want me to proceed with the remaining tasks?", "Should I continue with step 2 of the plan?"):
            self.assertTrue(sc.asks_to_go_on(sc.final_question(texto)), texto)
        for texto in ("Posso continuar com o banco B?", "Qual banco uso?", "Posso apagar a tabela?", "Sigo com o plano B?",
                      "Posso apagar a tabela users?\nPosso continuar?", "Posso começar apagando a base?"):
            self.assertTrue(sc.final_question(texto), texto)
            self.assertFalse(sc.asks_to_go_on(sc.final_question(texto)), texto)


class PerguntaNoMeioDoPlanoTests(_Base):
    def setUp(self):
        super().setUp()
        ManifestStore().open_run(session_id="s1", goal="g", plan_path="p", phases=[{"id": "f1", "title": "Tela"}],
                                 planned_tests=(), acceptance=())
        self.avisos = []

    def para(self, texto, autonomo=False):
        with mock.patch("suite_core.session_mode.resolve", return_value=SessionMode(enabled=autonomo)):
            return sv.run({"session_id": "s1", "cwd": str(self.tmp), "last_assistant_message": texto},
                          notifier=lambda t, **_k: self.avisos.append(t) or True, publisher=lambda _m: True)

    def test_escolha_do_dono_vira_card_com_a_pergunta(self):
        self.assertIsNone(self.para("Qual banco uso?").response)
        self.assertIn("Qual banco uso?", self.avisos[0])
        self.assertEqual(so.load("s1")["outcome"], so.NEEDS_USER)

    def test_licenca_para_seguir_e_autonomo_devolvem_ao_agente(self):
        self.assertEqual(self.para("Posso continuar com a próxima fase?").response["decision"], "block")
        self.assertEqual(self.para("Qual banco uso?", autonomo=True).response["decision"], "block")
        self.assertEqual(self.avisos, [])

    def test_parar_deixa_de_dizer_que_a_sessao_espera_voce(self):
        self.para("Qual banco uso?")
        [card] = [c["id"] for c in decision_inbox.list_open() if c["kind"] == sc.KIND]
        self.assertEqual(sc.resolve(card, "stop"), (True, "stopped"))
        self.assertEqual((so.load("s1")["outcome"], so.load("s1")["reason"]), (so.INCOMPLETE, "parada por você"))


class CommitTests(_Base):
    def git(self, *args, **env):
        return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *args], cwd=self.tmp, check=True,
                              capture_output=True, text=True, env={**os.environ, **env}).stdout.strip()

    def prova(self, item, *ids):
        trabalho = SimpleNamespace(touched=lambda _i: False, ran=lambda _i: False, commits=1, commit_ids=ids)
        return cc._proves(item, trabalho, cwd=str(self.tmp), since=time.time() - 60, reads=False)

    def test_so_commit_real_desta_execucao_prova(self):
        self.git("init", "-q")
        velho = {"GIT_COMMITTER_DATE": "2020-01-01T00:00:00", "GIT_AUTHOR_DATE": "2020-01-01T00:00:00"}
        self.git("commit", "-q", "--allow-empty", "-m", "velho", **velho)
        antigo = self.git("rev-parse", "HEAD")
        self.git("commit", "-q", "--allow-empty", "-m", "novo")
        self.assertTrue(self.prova("commit " + self.git("rev-parse", "--short", "HEAD")))
        self.assertFalse(self.prova(antigo))
        self.assertFalse(self.prova("deadbeef"))

    def test_hash_informado_pelo_git_vale_sem_o_repositorio(self):
        ids = read_shell("git commit -m x", "[feat/a a4a2ac5] x\n 1 file changed").commit_ids
        self.assertEqual(ids, ("a4a2ac5",))
        self.assertTrue(self.prova("a4a2ac5", *ids))
        self.assertEqual(read_shell("cat log.txt", "[feat/a a4a2ac5] x").commit_ids, ())


class TranscriptGrandeTests(_Base):
    def setUp(self):
        super().setUp()
        self.t = self.tmp / "t.jsonl"
        fala = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Relatório antes do resultado."}]}}
        saida = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x" * 700_000}]}}
        self.t.write_text("\n".join(json.dumps(d) for d in (fala, saida)), encoding="utf-8")

    def test_resultado_maior_que_a_cauda_nao_esconde_a_fala(self):
        self.assertEqual(transcript_tail.last_assistant_text(str(self.t)), "Relatório antes do resultado.")
        self.assertIn("Relatório antes", live_mirror.render(str(self.t)))
        self.assertEqual(sc.last_message({"transcript_path": str(self.t)}), "Relatório antes do resultado.")

    def test_arquivo_ausente_ou_sem_fala(self):
        self.assertEqual(live_mirror.render(str(self.tmp / "nada.jsonl")), "")
        self.t.write_text("{}\n[1]\nquebrado", encoding="utf-8")
        self.assertEqual(transcript_tail.last_assistant_text(str(self.t)), "")


class EdicaoGrandeTests(_Base):
    def setUp(self):
        super().setUp()
        linhas = [f"linha {i} do arquivo" for i in range(200)]
        self.entrada = {"file_path": "a.py", "old_string": "\n".join(linhas),
                        "new_string": "\n".join(linhas[:150] + ["import perigoso"] + linhas[150:])}

    def test_o_fim_da_edicao_chega_a_analise(self):
        prompt = gk._build_phase1_prompt({"tool_input": self.entrada, "cwd": ""}, "", {}, {}, "project")
        self.assertIn("+import perigoso", prompt)
        self.assertNotIn("linha 10 do", prompt)
        self.assertIn("+import perigoso", gk._resolver_edit_excerpt(self.entrada))
        self.assertIn("+import perigoso", gk._resolver_edit_excerpt({"edits": [self.entrada]}))

    def test_reescrita_total_mostra_o_que_entra(self):
        entrada = {"file_path": "a.py", "old_string": "\n".join(f"velha {i} " + "x" * 40 for i in range(150)),
                   "new_string": "\n".join(f"nova {i} " + "y" * 40 for i in range(150)) + "\nos.system('fim')"}
        for texto in (gk._build_phase1_prompt({"tool_input": entrada, "cwd": ""}, "", {}, {}, "project"),
                      gk._resolver_edit_excerpt(entrada)):
            self.assertIn("+nova 0", texto)
            self.assertIn("+os.system('fim')", texto)
            self.assertIn("caracteres omitidos", texto)

    def test_segredo_no_conteudo_novo_e_mascarado(self):
        chave = "AKIA" + "Q" * 16
        for entrada in ({"content": "a = 1\n" * 150 + chave}, {"old_string": chave, "new_string": "b"}):
            prompt = gk._build_phase1_prompt({"tool_input": {"file_path": "a.py", **entrada}, "cwd": ""}, "", {}, {}, "project")
            self.assertNotIn(chave, prompt)

    def test_corte_e_dito_e_o_resumo_privado_nao_leva_codigo(self):
        evento = {"tool_input": {"file_path": "a.py", "content": "y = 1\n" * 1500}, "cwd": ""}
        self.assertIn("5000 caracteres omitidos", gk._build_phase1_prompt(evento, "", {}, {}, "project"))
        resumo = gk._build_phase1_prompt({"tool_input": self.entrada, "cwd": ""}, "", {}, {}, "project", minimal=True)
        self.assertNotIn("+import perigoso", resumo)


class RevisorTests(_Base):
    def test_modelo_configurado_chega_ao_comando(self):
        base = {"deadline_s": 1, "max_cost_usd": 1}
        self.assertNotIn("--model", rv.headless_command("", {}, **base))
        self.assertEqual(rv.headless_command("", {}, model="opus", **base)[-2:], ["--model", "opus"])
        rc.write_config(rc.PlanReviewConfig(present=True, enabled=True, model="claude-opus-5-6"))
        self.assertEqual(rc.load_config().model, "claude-opus-5-6")
        rc.write_config(rc.PlanReviewConfig(present=True, enabled=True, model="--dangerously-skip-permissions"))
        with self.assertRaises(rc.ConfigError):
            rc.load_config()

    def test_codigo_de_saida_ruim_nao_vira_aprovacao(self):
        bom = json.dumps({"type": "result", "is_error": False, "result": "{}"}).encode()
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 3, bom, b"")):
            with self.assertRaisesRegex(rv.BackendUnavailable, "código 3"):
                rv._run_subprocess(["claude"], b"", 1.0)


if __name__ == "__main__":
    unittest.main()
