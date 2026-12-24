"""Conclusao so com prova; devolucao enquanto ha progresso (GATE-20261223-14)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import manifest_bootstrap as hook  # noqa: E402
import stop_verifier as sv  # noqa: E402
import suite_cli  # noqa: E402
from suite_core import async_watch, guard_policy, session_outcome as so  # noqa: E402
from suite_core.manifest_bootstrap import extract_phases  # noqa: E402
from suite_core.run_manifest import ManifestStore  # noqa: E402

LISTA = "faça:\n1. corrigir o login\n2. criar a tela nova"


class ConclusaoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="concl-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp / "cfg"),
                                           "GATEKEEPER_UI_LANGUAGE": "pt"})
        env.start()
        self.addCleanup(env.stop)
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        self.t = self.tmp / "cfg" / "projects" / "p" / "s1.jsonl"
        self.t.parent.mkdir(parents=True)
        self.t.write_text("", encoding="utf-8")
        self.loja, self.n, self.avisos = ManifestStore(), 0, []

    # ── apoio ──
    def pede(self, texto):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            hook.main(json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": texto}))
        return saida.getvalue()

    def usa(self, nome, saida="", **entrada):
        self.n += 1
        if entrada.get("file_path"):
            # Data antiga de proposito: quem prova a edicao aqui e o transcript, nao o disco.
            Path(entrada["file_path"]).write_text("x", encoding="utf-8")
            os.utime(entrada["file_path"], (1, 1))
        quando = datetime.fromtimestamp(time.time() + self.n, timezone.utc).isoformat()
        with open(self.t, "a", encoding="utf-8") as f:
            for b in ({"type": "tool_use", "id": f"t{self.n}", "name": nome, "input": entrada},
                      {"type": "tool_result", "tool_use_id": f"t{self.n}", "content": saida}):
                f.write(json.dumps({"timestamp": quando, "message": {"content": [b]}}) + "\n")

    def feito(self, fase, *prova):
        self.loja.record_phase("s1", fase, "done", evidence=prova)

    def para(self, reentrante=False):
        def avisa(texto, **_k):
            self.avisos.append(texto)
            return True
        return sv.run({"session_id": "s1", "cwd": str(self.proj), "transcript_path": str(self.t),
                       "stop_hook_active": reentrante}, notifier=avisa, publisher=lambda _m: True)

    def fim(self):
        return so.load("s1").get("outcome")

    # ── casos ──
    def test_pedido_em_lista_avisa_o_agente_dos_itens(self):
        saida = json.loads(self.pede(LISTA))
        contexto = saida["hookSpecificOutput"]["additionalContext"]
        self.assertIn("item-2", contexto)
        self.assertIn("manifest phase", contexto)
        self.assertEqual(self.pede("só uma pergunta"), "")

    def test_item_faltando_devolve_e_so_o_completo_ganha_selo(self):
        self.pede(LISTA)
        self.usa("Edit", file_path=str(self.proj / "login.py"))
        self.usa("Bash", command="python -m pytest -q")
        self.feito("item-1", "login.py")
        r = self.para()
        self.assertEqual(r.response["decision"], "block")
        self.assertIn("criar a tela nova", r.response["reason"])
        self.assertNotIn("corrigir o login", r.response["reason"])
        self.assertEqual(self.fim(), so.INCOMPLETE)
        self.usa("Write", file_path=str(self.proj / "tela.py"))
        self.usa("Bash", command="python -m pytest -q")
        self.feito("item-2", "tela.py")
        self.assertIsNone(self.para(True).response)
        self.assertEqual(self.fim(), so.COMPLETED)

    def test_sem_progresso_devolve_duas_vezes_e_para(self):
        self.pede(LISTA)
        self.assertEqual([bool(self.para(i > 0).response) for i in range(4)], [True, True, False, False])
        self.assertEqual((self.fim(), len(self.avisos)), (so.INCOMPLETE, 1))
        self.pede("continue")
        self.assertTrue(self.para().response, "o dono mandou continuar: volta a cobrar")

    def test_com_progresso_continua_devolvendo(self):
        self.pede(LISTA)
        for i in range(8):
            self.usa("Edit", file_path=str(self.proj / f"a{i}.md"))
            self.assertTrue(self.para(i > 0).response, i)

    def test_prova_inventada_ou_repetida_nao_conclui(self):
        self.pede(LISTA)
        antigo = self.proj / "antigo.py"
        antigo.write_text("x", encoding="utf-8")
        os.utime(antigo, (1, 1))
        self.feito("item-1", "antigo.py")
        self.assertIn("corrigir o login", self.para().response["reason"])
        self.usa("Edit", file_path=str(self.proj / "b.md"))
        self.feito("item-1", "b.md")
        self.feito("item-2", "b.md")
        self.assertIn("criar a tela nova", self.para(True).response["reason"])

    def test_comando_commit_e_chamada_externa_servem_de_prova(self):
        self.pede(LISTA)
        self.usa("Bash", saida="[feat/a a4a2ac5] x", command="git commit -m x")
        self.usa("mcp__atlassian__jira_transition_issue", issue_key="LGO-368")
        self.feito("item-1", "a4a2ac5")
        self.feito("item-2", "LGO-368")
        self.assertIsNone(self.para().response)
        self.assertEqual(self.fim(), so.COMPLETED)

    def test_edicao_depois_do_teste_pede_nova_verificacao(self):
        self.pede(LISTA)
        self.usa("Bash", command="python -m pytest -q")
        for n in (1, 2):
            self.usa("Edit", file_path=str(self.proj / f"c{n}.py"))
            self.feito(f"item-{n}", f"c{n}.py")
        self.assertIn("última edição", self.para().response["reason"])
        self.usa("Bash", command="python -m pytest -q")
        self.assertIsNone(self.para(True).response)

    def test_item_dispensado_exige_motivo_e_fase_de_plano_dispensada_nao_e_conclusao(self):
        def cli(*args):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return suite_cli.main(["manifest", "phase", *args, "--session", "s1"])
        self.pede(LISTA)
        self.assertEqual(cli("item-1", "skipped"), 2)
        self.assertEqual(cli("item-1", "done"), 2)
        for i in (1, 2):
            self.assertEqual(cli(f"item-{i}", "skipped", "--reason", "é só contexto"), 0)
        self.assertIsNone(self.para().response)
        self.assertEqual(self.fim(), so.UNVERIFIED, "dispensar tudo nao e concluir")
        self.assertIn("só contexto", so.load("s1")["reason"])
        self.loja.open_run(session_id="s1", goal="g", plan_path="p", phases=[{"id": "f1"}], planned_tests=(), acceptance=())
        cli("f1", "skipped", "--reason", "não deu")
        self.para()
        self.assertEqual(self.fim(), so.INCOMPLETE)
        self.assertTrue(guard_policy._is_own_phase(["manifest", "phase", "f1", "skipped", "--reason", "x", "--session", "s1"], "s1"))

    def test_sem_manifesto_fica_nao_verificada(self):
        self.pede("arrume o botão")
        self.para()
        self.assertEqual((self.fim(), self.avisos), (so.UNVERIFIED, []))

    def test_conclusao_antiga_nao_vale_para_pedido_novo(self):
        self.pede(LISTA)
        for i in (1, 2):
            self.loja.record_phase("s1", f"item-{i}", "skipped")
        self.para()
        time.sleep(1.1)
        self.pede("e agora arrume o botão")
        self.para()
        self.assertEqual(self.fim(), so.UNVERIFIED)

    def test_registro_da_fase_nao_prova_a_si_mesmo(self):
        self.pede(LISTA)
        self.usa("Bash", command='python suite_cli.py manifest phase item-1 done --session s1 --evidence "refatorei tudo mesmo"')
        self.usa("Bash", command='echo "refatorei tudo mesmo"')
        self.feito("item-1", "refatorei tudo mesmo")
        self.assertIn("corrigir o login", self.para().response["reason"])

    def test_lista_entregue_ao_dono_nao_persegue_outro_assunto(self):
        self.pede(LISTA)
        for i in range(3):
            self.para(i > 0)
        self.assertEqual(len(self.avisos), 1)
        for _ in range(2):
            self.pede("que horas são")
            self.usa("Edit", file_path=str(self.proj / "x.md"))
            self.assertIsNone(self.para().response)
        self.assertEqual((len(self.avisos), self.fim()), (1, so.UNVERIFIED))
        self.assertNotIn("corrigir o login", self.pede("1. outra coisa\n2. mais uma coisa"))
        self.pede("continue")
        self.assertIn("outra coisa", self.para().response["reason"])

    def test_stop_le_utf8_no_windows(self):
        import subprocess
        fala = "Posso apagar a “tabela” de opções?"
        env = {**os.environ, "GATEKEEPER_REMOTE": "", "PYTHONIOENCODING": "cp1252"}
        subprocess.run([sys.executable, str(ROOT / "stop_verifier.py")], env=env, timeout=60, check=True, input=json.dumps(
            {"session_id": "s1", "cwd": str(self.proj), "last_assistant_message": fala}, ensure_ascii=False).encode("utf-8"))
        self.assertEqual(so.load("s1")["reason"], fala)

    def test_prova_em_outro_worktree_nao_e_arquivo_ausente(self):
        self.pede(LISTA)
        fora = self.tmp / "wt" / "src"
        fora.mkdir(parents=True)
        self.usa("Edit", file_path=str(fora / "a.md"))
        self.feito("item-1", "src/a.md")
        motivo = self.para().response["reason"]
        self.assertNotIn("corrigir o login", motivo)

    def test_lista_do_plano_sem_fases_vira_itens(self):
        def titulos(plano):
            return [f["title"] for f in extract_phases(plano)]
        self.assertEqual(titulos("# P\n1. **criar rota**\n2. testar rota"), ["criar rota", "testar rota"])
        self.assertEqual(titulos("# P\n- [x] feito\n- [ ] criar tela\n- [ ] testar tela\n\n1. nota"),
                         ["criar tela", "testar tela"])
        for plano in ("# P\n1. a b\n2. c d\n\n## Riscos\n1. x y\n2. z w", "# P\n- contexto um\n- contexto dois",
                      "# P\n```\n1. a\n2. b\n```"):
            self.assertEqual(len(titulos(plano)), 1, plano)
        self.assertEqual([f["id"] for f in extract_phases("## Fase 1 — x\n1. a\n2. b")], ["fase-1"])

    def test_subagente_vivo_ha_mais_de_meia_hora_segura_a_cobranca(self):
        sub = self.t.with_suffix("") / "subagents" / "agent-abc.jsonl"
        sub.parent.mkdir(parents=True)
        sub.write_text("{}", encoding="utf-8")
        async_watch.partition(["abc"], session_id="s1", now=time.time() - 7200)
        self.assertEqual(async_watch.partition(["abc"], session_id="s1"), (("abc",), ()))
        os.utime(sub, (1, 1))
        self.assertEqual(async_watch.partition(["abc"], session_id="s1"), ((), ("abc",)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
