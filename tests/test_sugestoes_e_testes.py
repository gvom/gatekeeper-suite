"""Sugestões fora do pedido e registro automático de testes (GATE-20261224-01)."""
import contextlib
import io
import json
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import stop_verifier as sv  # noqa: E402
import suite_cli  # noqa: E402
from suite_core import guard_policy, session_inbox, session_registry, suggestions  # noqa: E402
from suite_core.instructions import session_context  # noqa: E402
from suite_core.miniapp import changes, routes  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402
from tests import test_conclusao_r12 as base  # noqa: E402

LISTA = base.LISTA
DONO = VerifiedInitData(user_id=1, auth_date=1)


class _Caso(base.ConclusaoTests):
    """Só o apoio de `ConclusaoTests`; os testes dela rodam no arquivo dela."""

    def falha(self, comando, saida):
        self.usa("Bash", saida, command=comando)
        linhas = self.t.read_text(encoding="utf-8").splitlines()
        ultima = json.loads(linhas[-1])
        ultima["message"]["content"][0]["is_error"] = True
        self.t.write_text("\n".join(linhas[:-1] + [json.dumps(ultima)]) + "\n", encoding="utf-8")

    def resultados(self):
        return {t.runner: t.status for t in self.loja.load("s1").tests}


for _nome in [n for n in dir(base.ConclusaoTests) if n.startswith("test_")]:
    setattr(_Caso, _nome, None)


class TestesAutomaticos(_Caso):
    def setUp(self):
        super().setUp()
        self.pede(LISTA)
        for item, arquivo in (("item-1", "login.md"), ("item-2", "tela.md")):
            self.usa("Edit", file_path=str(self.proj / arquivo))
            self.feito(item, arquivo)

    def test_passou_aparece_no_aviso_sem_caminho(self):
        self.usa("Bash", "12 passed in 1s", command="python -m pytest tests/cliente_x -q")
        r = self.para()
        self.assertEqual((r.verdict.state, self.resultados()), ("COMPLETED", {"pytest": "passed"}))
        self.assertIn("pytest passou", self.avisos[-1])
        self.assertNotIn("cliente_x", self.avisos[-1])

    def test_falha_volta_como_trabalho_e_nao_chama_o_dono(self):
        self.falha("pytest -q", "Exit code 1\n1 failed, 3 passed")
        r = self.para()
        self.assertEqual(r.verdict.state, "PENDING_WORK")
        self.assertIn("pytest", r.response["reason"])
        self.assertEqual(self.avisos, [])

    def test_execucao_nova_do_mesmo_programa_substitui_a_falha(self):
        self.falha("pytest tests/test_a.py", "Exit code 1\n1 failed")
        self.para()
        self.usa("Bash", "4 passed", command="pytest")
        self.assertEqual(self.para().verdict.state, "COMPLETED")
        self.assertEqual(self.resultados(), {"pytest": "passed"})

    def test_outro_programa_nao_apaga_a_falha(self):
        self.falha("pytest", "Exit code 1\n1 failed")
        self.usa("Bash", "All checks passed!", command="ruff check .")
        self.assertEqual(self.para().verdict.state, "PENDING_WORK")
        self.assertEqual(self.resultados(), {"pytest": "failed", "ruff": "passed"})

    def test_falha_escondida_por_pipe_conta(self):
        self.usa("Bash", "2 failed, 1 passed", command="pytest | tail -5")
        self.assertEqual(self.para().verdict.state, "PENDING_WORK")

    def test_o_que_nao_e_falha_de_teste_nao_conta(self):
        for comando, saida in (("pytest", "PreToolUse:Bash hook error: denied"),
                               ("pytest; grep x y", "Exit code 1\n3 passed"),
                               ("pytest", "Exit code 127\npytest: command not found")):
            self.falha(comando, saida)
        self.assertEqual(self.para().verdict.state, "COMPLETED")
        self.assertEqual(self.resultados(), {})


    def test_so_o_que_cobre_a_falha_a_desfaz(self):
        self.falha("pytest tests/test_a.py", "Exit code 1\n1 failed")
        for comando in ("pytest tests/test_b.py", "pytest -k outro"):
            self.usa("Bash", "4 passed", command=comando)
            self.assertEqual(self.para().verdict.state, "PENDING_WORK", comando)
        self.usa("Bash", "9 passed", command="pytest tests")
        self.assertEqual(self.para().verdict.state, "COMPLETED")

    def test_duas_verificacoes_juntas_nao_culpam_as_duas(self):
        self.falha("ruff check . && pytest -q", "Exit code 1\n1 failed")
        self.assertEqual(self.para().verdict.state, "COMPLETED")
        self.assertEqual(self.resultados(), {})

    def test_log_impresso_antes_nao_vira_falha(self):
        self.usa("Bash", "3 failed in ci\n5 passed", command="cat ci.log && pytest -q")
        self.assertEqual(self.para().verdict.state, "COMPLETED")
        self.assertEqual(self.resultados(), {"pytest": "passed"})

    def test_compilador_que_sai_com_2_conta_como_falha(self):
        self.falha("npx tsc --noEmit", "Exit code 2\na.ts(1,1): error TS2322: x")
        self.assertEqual(self.para().verdict.state, "PENDING_WORK")
        self.assertEqual(self.resultados(), {"tsc": "failed"})

    def test_registro_no_mesmo_comando_nao_esconde_a_falha(self):
        self.usa("Bash", "1 failed", command="pytest -q; python suite_cli.py manifest suggest --session s1 --title x")
        self.assertEqual(self.para().verdict.state, "PENDING_WORK")


class Sugestoes(_Caso):
    def setUp(self):
        super().setUp()
        self.entregas, self.viva, self.publicadas = [], True, []
        for alvo, nome, falso in (
                (session_registry, "find", lambda sid: mock.Mock(status="idle") if self.viva else None),
                (session_inbox, "post", lambda sid, tipo, texto: self.entregas.append((sid, tipo, texto)) or {"nonce": "n", "ts": 1})):
            p = mock.patch.object(alvo, nome, side_effect=falso)
            p.start()
            self.addCleanup(p.stop)

    def cli(self, *args):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            return suite_cli.main(["manifest", "suggest", "--session", "s1", *args]), saida.getvalue()

    def encerra(self):
        return sv.run({"session_id": "s1", "cwd": str(self.proj), "transcript_path": str(self.t),
                       "last_assistant_message": "Pronto."}, notifier=lambda *_a, **_k: True,
                      publisher=lambda m: self.publicadas.append([s.title for s in m.pending_suggestions()]))

    def test_sessao_sem_plano_registra_e_oferece_no_fim(self):
        self.assertEqual(self.cli("--title", "trocar  X", "--why", "mais simples")[0], 0)
        self.assertIsNone(self.encerra().response)
        self.assertEqual(self.publicadas, [["trocar X"]])
        # O pedido seguinte em lista abre o controle dele e mantém a sugestão.
        self.pede(LISTA)
        self.assertEqual(len(self.loja.load("s1").phases), 2)
        self.assertEqual(len(self.loja.load("s1").pending_suggestions()), 1)

    def test_no_autonomo_total_nada_vai_ao_chat(self):
        self.cli("--title", "trocar X")
        with mock.patch.object(sv, "_total", return_value=True):
            self.encerra()
        self.assertEqual(self.publicadas, [])
        self.assertEqual(len(suggestions.cards()), 1)

    def test_limites_e_segredo(self):
        self.assertEqual(self.cli("--title", " ")[0], 2)
        self.cli("--title", "usar sk-" + "a1B2" * 12, "--why", "y " * 450)
        s = self.loja.load("s1").suggestions[0]
        self.assertNotIn("a1B2a1B2", s.title)
        self.assertEqual(len(s.why), 240)
        for n in range(suggestions.MAX_PENDING - 1):
            self.assertEqual(self.cli("--title", f"t{n}")[0], 0)
        self.assertEqual(self.cli("--title", "demais")[0], 2)

    def test_executar_entrega_uma_vez_so(self):
        self.cli("--title", "trocar X", "--why", "mais simples")
        antes = changes._actions({})
        card = routes.pending(DONO, {})[1]["cards"][0]
        self.assertEqual((card["kind"], card["label"], card["sessionId"]), ("suggestion", "trocar X", "s1"))
        corpo = {"id": card["id"], "value": "run"}
        self.assertEqual(routes.suggestion_decide(DONO, corpo, "s1")[0], 200)
        self.assertEqual(routes.suggestion_decide(DONO, corpo, "s1"), (409, {"ok": False, "code": "not_open"}))
        self.assertEqual(len(self.entregas), 1)
        self.assertEqual(self.entregas[0][:2], ("s1", "play"))
        self.assertIn("trocar X (mais simples)", self.entregas[0][2])
        self.assertEqual(routes.pending(DONO, {})[1]["cards"], [])
        self.assertNotEqual(changes._actions({}), antes)

    def test_sessao_fechada_ou_entrega_falha_mantem_a_sugestao(self):
        self.cli("--title", "trocar X")
        sid = suggestions.cards()[0]["id"]
        self.viva = False
        self.assertEqual(suggestions.resolve("s1", [sid], "run"), (False, "no_session"))
        self.viva = True
        with mock.patch.object(session_inbox, "post", side_effect=session_inbox.InboxError("no_key")):
            self.assertEqual(suggestions.resolve("s1", [sid], "run"), (False, "no_key"))
        self.assertEqual(self.loja.load("s1").suggestions[0].status, "pending")
        self.assertFalse(self.loja.load("s1").suggestions[0].authorised)

    def test_lote_e_tudo_ou_nada(self):
        self.cli("--title", "A")
        self.cli("--title", "B")
        a, b = [s.id for s in self.loja.load("s1").suggestions]
        self.loja.decide_suggestion("s1", b, "rejected")
        with self.assertRaises(KeyError):
            self.loja.decide_suggestion("s1", [a, b], "approved", only=suggestions.UNDECIDED)
        self.assertEqual(self.loja.load("s1").suggestions[0].status, "pending")

    def test_caractere_invisivel_nao_muda_o_que_a_tela_mostra(self):
        self.cli("--title", "apagar \u202egol\u2066 X\u200b")
        self.assertEqual(suggestions.cards()[0]["label"], "apagar gol X")

    def test_adiada_continua_na_lista_e_recusada_sai(self):
        self.cli("--title", "trocar X")
        sid = suggestions.cards()[0]["id"]
        self.assertEqual(suggestions.resolve("s1", [sid], "defer"), (True, "deferred"))
        self.assertTrue(suggestions.cards()[0]["deferred"])
        self.assertEqual(suggestions.resolve("s1", [sid], "reject"), (True, "rejected"))
        self.assertEqual((suggestions.cards(), self.entregas), ([], []))
        self.assertEqual(suggestions.resolve("s1", [sid], "apagar"), (False, "bad_answer"))

    def test_o_agente_so_sugere_na_propria_sessao(self):
        base = ["manifest", "suggest", "--title", "x", "--why", "y"]
        self.assertTrue(guard_policy._is_own_phase(base + ["--session", "s1"], "s1"))
        for args in (base, base + ["--session", "s2"], base + ["--session", "s1", "solto"],
                     base + ["--session", "s1", "--apply"]):
            self.assertFalse(guard_policy._is_own_phase(args, "s1"), args)

    def test_a_sessao_nova_aprende_o_comando(self):
        texto = session_context("abc")
        self.assertIn("manifest suggest --session abc", texto)
        self.assertTrue(texto.isascii())


if __name__ == "__main__":
    unittest.main()
