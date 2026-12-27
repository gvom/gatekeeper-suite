"""Aval do dono para a política do projeto (GATE-20261227-02).

Baseline: um repositório clonado com `.gatekeeper-suite.json` ligava sozinho o Autônomo total.
"""
import io
import json
import os
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import suite_cli  # noqa: E402
from governor import config_trigger  # noqa: E402
from suite_core import guard_policy, link_state, policy_consent as pc, project_policy, session_auto, session_mode  # noqa: E402
from suite_core.miniapp import decision_inbox as inbox, routes, routes_sessions  # noqa: E402
from tests.test_session_auto import VERIFIED, _Base, _carrega_gatekeeper, registra_viva  # noqa: E402

MANUAL, AUTO, TOTAL = session_mode.MANUAL, session_mode.AUTONOMOUS, session_mode.TOTAL
SOLTA = {"autonomous": True, "floor": "open"}


class _ComAval(_Base):
    def setUp(self):
        super().setUp()
        os.environ.update(GATEKEEPER_UI_LANGUAGE="pt", GATEKEEPER_REMOTE_CHAT_ID="42",
                          CLAUDE_CODE_ENTRYPOINT="cli", GATEKEEPER_PROJECT_CWD=str(self.proj))
        for nome in ("GATEKEEPER_INSIDE", "GATEKEEPER_REVIEW_CHILD"):
            os.environ.pop(nome, None)
        self.avisos, self.tg = [], []

    def politica(self, corpo):
        (self.proj / ".gatekeeper-suite.json").write_text(json.dumps({"gatekeeper": corpo}), encoding="utf-8")
        return project_policy.load_project_policy(str(self.proj))

    def modo(self, sid="s-a"):
        return session_mode.resolve(sid, str(self.proj)).mode

    def pede(self, sid="s-a"):
        return pc.ask(sid, str(self.proj), notifier=lambda t, **k: self.avisos.append((t, k)) or True)

    def cartoes(self):
        return [c["id"] for c in inbox.list_open() if c["kind"] == pc.KIND]

    def clica(self, dado, de=42):
        return config_trigger._handle(
            {"callback_query": {"id": "q", "from": {"id": de}, "data": dado, "message": {"message_id": 7}}},
            lambda m, p, _t: self.tg.append((m, p)) or {"ok": True})


class ModoTests(_ComAval):
    def test_so_afrouxa_com_aval(self):
        politica = self.politica(SOLTA)
        self.assertEqual(self.modo(), MANUAL)
        visto = session_mode.resolve("s-a", str(self.proj))
        self.assertEqual((visto.enabled_pinned, visto.floor_pinned), (False, False))
        pc.decide(politica, pc.ALLOW)
        self.assertEqual(self.modo(), TOTAL)
        pc.decide(politica, pc.DENY)
        self.assertEqual(self.modo(), MANUAL)

    def test_restringir_vale_sem_aval(self):
        session_auto.set_enabled("s-a", True, floor="open")
        self.politica({"floor": "balanced"})
        self.assertEqual(self.modo(), AUTO)
        self.politica({"autonomous": False})
        self.assertEqual(self.modo(), MANUAL)

    def test_mista_restringe_ja_e_afrouxa_so_com_aval(self):
        politica = self.politica({"autonomous": True, "floor": "balanced"})
        self.assertEqual(self.modo(), MANUAL)
        session_auto.set_enabled("s-b", True, floor="open")
        self.assertEqual(self.modo("s-b"), AUTO)  # o piso do projeto ja segura
        pc.decide(politica, pc.ALLOW)
        self.assertEqual(self.modo(), AUTO)

    def test_o_aval_cai_quando_o_conteudo_muda_e_nao_vale_em_outra_pasta(self):
        pc.decide(self.politica({"autonomous": True}), pc.ALLOW)
        self.assertEqual(self.modo(), AUTO)
        outro = self.tmp / "outro"
        outro.mkdir()
        (outro / ".gatekeeper-suite.json").write_bytes((self.proj / ".gatekeeper-suite.json").read_bytes())
        self.assertEqual(session_mode.resolve("s-a", str(outro)).mode, MANUAL)
        self.politica(SOLTA)
        self.assertEqual(self.modo(), MANUAL)

    def test_aval_adulterado_ou_copiado_nao_vale(self):
        politica = self.politica(SOLTA)
        pc.decide(politica, pc.DENY)
        doc = link_state.doc_path(pc.KIND, pc._name(politica.path))
        dados = json.loads(doc.read_text(encoding="utf-8"))
        dados["body"] = dados["body"].replace('"deny"', '"allow"')
        doc.write_text(json.dumps(dados), encoding="utf-8")
        self.assertEqual(self.modo(), MANUAL)

    def test_o_piso_mostrado_na_configuracao_respeita_o_aval(self):
        politica = self.politica({"floor": "open"})
        self.assertIsNone(project_policy.project_floor(str(self.proj)))
        pc.decide(politica, pc.ALLOW)
        self.assertEqual(project_policy.project_floor(str(self.proj)), "open")


class PastasTests(_ComAval):
    """Subpasta com política própria: um repositório clonado dentro de um projeto restrito."""

    def setUp(self):
        super().setUp()
        self.sub = self.proj / "clone"
        self.sub.mkdir()
        session_auto.set_enabled("s-a", True, floor="open")

    def filha(self, corpo):
        arquivo = self.sub / ".gatekeeper-suite.json"
        arquivo.write_text(json.dumps(corpo), encoding="utf-8")
        return project_policy.read_policy(arquivo)

    def modo_da_filha(self):
        return session_mode.resolve("s-a", str(self.sub)).mode

    def test_a_filha_nao_esconde_a_restricao_de_cima(self):
        self.politica({"autonomous": False})
        for corpo in ({}, {"floor": "balanced"}, {"autonomous": True}, SOLTA, {"floor": "open"}):
            with self.subTest(corpo=corpo):
                self.filha(corpo)
                self.assertEqual(self.modo_da_filha(), MANUAL)
        self.politica({"floor": "balanced"})
        self.filha({"floor": "open"})
        self.assertEqual(self.modo_da_filha(), AUTO)
        (self.proj / ".gatekeeper-suite.json").write_text("{", encoding="utf-8")
        self.filha({})
        visto = session_mode.resolve("s-a", str(self.sub))
        self.assertEqual((visto.mode, Path(visto.unreadable_policy).parent), (MANUAL, self.proj.resolve()))

    def test_com_aval_a_mais_proxima_vence(self):
        self.politica({"autonomous": False})
        pc.decide(self.filha(SOLTA), pc.ALLOW)
        self.assertEqual(self.modo_da_filha(), TOTAL)
        self.assertEqual(self.modo(), MANUAL)

    def test_cada_arquivo_pede_o_seu_aval(self):
        session_auto.set_enabled("s-a", False, floor="balanced")
        de_cima = self.politica({"floor": "open"})
        filha = self.filha({"autonomous": True})
        avisa = lambda *_a, **_k: True  # noqa: E731
        self.assertIn("clone", pc.ask("s-a", str(self.sub), notifier=avisa))
        self.assertEqual(pc.ask("s-a", str(self.sub), notifier=avisa), "")
        pc.chat("s-a", str(self.sub), "allow")
        self.assertEqual((self.modo_da_filha(), pc.state(filha, "s-a")), (AUTO, pc.SESSION))
        self.assertIn("proj", pc.ask("s-a", str(self.sub), notifier=avisa))
        pc.chat("s-a", str(self.sub), "allow")
        self.assertEqual((self.modo_da_filha(), pc.state(de_cima, "s-a")), (TOTAL, pc.SESSION))


class PedidoTests(_ComAval):
    def test_pede_uma_vez_por_conteudo(self):
        self.politica(SOLTA)
        self.assertIn("gk policy allow", self.pede())
        self.assertIn("Autônomo total", self.avisos[0][0])
        self.assertEqual(len(self.cartoes()), 1)
        self.assertEqual(self.pede(), "")
        self.assertEqual(self.pede("s-b"), "")
        self.politica({"autonomous": True})
        self.assertTrue(self.pede())
        self.assertEqual((len(self.avisos), len(self.cartoes())), (2, 1))  # o pedido velho saiu

    def test_recusado_so_pergunta_de_novo_se_o_arquivo_mudar(self):
        pc.decide(self.politica(SOLTA), pc.DENY)
        self.assertEqual(self.pede(), "")
        self.politica({"autonomous": True})
        self.assertTrue(self.pede())

    def test_nao_pede_quando_nao_ha_o_que_afrouxar(self):
        self.politica({"floor": "open"})
        self.assertEqual(self.pede(), "")  # sessao em Manual: o piso nao muda nada
        self.politica({"floor": "balanced", "autonomous": False})
        self.assertEqual(self.pede(), "")
        session_auto.set_enabled("s-a", True, floor="open")
        self.politica(SOLTA)
        self.assertEqual(self.pede(), "")

    def test_cartao_que_falhou_ou_venceu_nao_perde_o_pedido(self):
        politica = self.politica(SOLTA)
        with mock.patch.object(inbox, "post_card", side_effect=OSError), self.assertRaises(OSError):
            self.pede()
        self.assertTrue(self.pede())
        self.assertEqual(pc.state(politica), pc.ASKED)
        with mock.patch.object(pc.time, "time", return_value=time.time() + pc.TTL_S + 60):
            self.assertEqual(pc.state(politica), "")

    def test_o_pedido_descreve_o_arquivo_e_nao_a_sessao(self):
        for corpo, pede in ((SOLTA, "total"), ({"autonomous": True, "floor": "balanced"}, "auto"),
                            ({"autonomous": True}, "auto_any"), ({"floor": "open"}, "floor")):
            self.assertEqual(pc.asks(self.politica(corpo)), pede)

    def test_envio_lento_ou_com_erro_nao_segura_a_sessao(self):
        self.politica(SOLTA)
        with mock.patch.object(pc, "NOTIFY_WAIT_S", 0.05):
            antes = time.monotonic()
            self.assertTrue(pc.ask("s-a", str(self.proj), notifier=lambda *_a, **_k: time.sleep(2)))
            self.assertLess(time.monotonic() - antes, 1.5)
        self.politica({"autonomous": True})
        self.assertTrue(pc.ask("s-a", str(self.proj), notifier=mock.Mock(side_effect=OSError)))
        self.assertEqual(len(self.cartoes()), 1)


class RespostaTests(_ComAval):
    def test_telegram_da_e_retira(self):
        self.politica(SOLTA)
        self.pede()
        botoes = [b["callback_data"] for b in self.avisos[0][1]["reply_markup"]["inline_keyboard"][0]]
        self.assertTrue(all(len(b) <= 64 for b in botoes))
        self.assertFalse(self.clica(botoes[0], de=7))
        self.assertEqual(self.modo(), MANUAL)
        self.assertTrue(self.clica(botoes[0]))
        self.assertEqual((self.modo(), self.cartoes()), (TOTAL, []))
        retirar = self.tg[-1][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        self.assertLessEqual(len(retirar), 64)
        self.clica(retirar)
        self.assertEqual(self.modo(), MANUAL)
        self.clica(botoes[0])  # botao velho nao devolve o aval retirado
        self.assertEqual(self.modo(), MANUAL)
        self.politica({"autonomous": True})
        self.pede()
        self.clica(retirar)  # nem responde ao pedido novo
        self.assertEqual(len(self.cartoes()), 1)

    def test_falha_ao_gravar_deixa_o_pedido_aberto(self):
        self.politica(SOLTA)
        self.pede()
        card = self.cartoes()[0]
        with mock.patch.object(link_state, "write_doc", side_effect=OSError):
            self.assertEqual(routes.card_answer(VERIFIED, {"value": "allow"}, card)[0], 503)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "allow"}, card)[0], 200)

    def test_resposta_do_app_vale_so_para_o_conteudo_mostrado(self):
        self.politica({"autonomous": True})
        self.pede()
        card = self.cartoes()[0]
        self.politica(SOLTA)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "allow"}, card)[1]["code"], "changed")
        self.assertEqual(self.modo(), MANUAL)
        self.pede()
        card = self.cartoes()[0]
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "sim"}, card)[0], 400)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "allow"}, card)[0], 200)
        self.assertEqual(self.modo(), TOTAL)
        self.assertEqual(routes.card_answer(VERIFIED, {"value": "allow"}, card)[0], 409)

    def test_tela_da_sessao_da_e_retira(self):
        registra_viva(self.tmp, "s-a", str(self.proj))
        self.politica(SOLTA)
        aval = routes_sessions.auto_state("s-a", str(self.proj))["policy"]
        self.assertEqual((aval["state"], aval["asks"]), ("", "total"))
        ir = routes_sessions.sessions_policy_set
        self.assertEqual(ir(VERIFIED, {"value": "allow", "digest": "x"}, "s-a")[0], 409)
        self.assertEqual(ir(VERIFIED, {"value": "allow"}, "s-a")[0], 409)
        self.assertEqual(ir(VERIFIED, {"value": "talvez", "digest": aval["digest"]}, "s-a")[0], 400)
        st, corpo = ir(VERIFIED, {"value": "allow", "digest": aval["digest"]}, "s-a")
        self.assertEqual((st, corpo["auto"]["policy"]["state"], self.modo()), (200, "allow", TOTAL))
        ir(VERIFIED, {"value": "deny", "digest": aval["digest"]}, "s-a")
        self.assertEqual(self.modo(), MANUAL)
        self.politica({"autonomous": False})
        self.assertIsNone(routes_sessions.auto_state("s-a", str(self.proj))["policy"])

    def test_cartao_nao_conta_como_sessao_esperando(self):
        self.politica(SOLTA)
        self.pede()
        self.assertEqual(routes._pendentes_por_sessao(), {})
        self.assertEqual(inbox.list_open()[0]["label"], "proj")


class ChatTests(_ComAval):
    def setUp(self):
        super().setUp()
        self.gk = _carrega_gatekeeper(RAIZ / "gatekeeper" / "gatekeeper.py", "gk_aval")

    def diz(self, texto):
        return self.gk._handle_prompt_command({"prompt": texto, "session_id": "s-a", "cwd": str(self.proj)})

    def test_vale_so_nesta_sessao_ate_o_arquivo_mudar(self):
        politica = self.politica(SOLTA)
        self.pede()
        self.assertIn("só nesta sessão", self.diz("gk policy allow"))
        self.assertEqual((self.modo(), self.modo("s-b")), (TOTAL, MANUAL))
        self.assertEqual(len(self.cartoes()), 1)  # o permanente ainda pode ser dado no celular
        self.assertEqual(pc.state(politica, "s-a"), pc.SESSION)
        self.politica({"autonomous": True})
        self.assertEqual(self.modo(), MANUAL)

    def test_recusar_em_qualquer_lugar_encerra_o_aval_das_sessoes(self):
        politica = self.politica(SOLTA)
        self.pede()
        for recusa in (lambda: self.diz("gk policy deny"), lambda: pc.decide(politica, pc.DENY)):
            self.diz("gk policy allow")
            self.assertEqual(self.modo(), TOTAL)
            recusa()
            self.assertEqual((self.modo(), self.cartoes()), (MANUAL, []))

    def test_conteudo_nao_mostrado_primeiro_mostra(self):
        self.politica(SOLTA)
        self.assertIn("Autônomo total", self.diz("gk policy allow"))
        self.assertEqual(self.modo(), MANUAL)
        self.diz("gk policy allow")
        self.assertEqual(self.modo(), TOTAL)

    def test_sessao_sem_dono_nao_gasta_o_pedido(self):
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = "sdk-cli"
        self.politica({"autonomous": True})
        self.assertEqual(self.gk._ask_policy_consent({"session_id": "s-a", "cwd": str(self.proj)}), "")
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = "cli"
        with mock.patch.object(pc, "_default_notifier", return_value=True):
            self.assertTrue(self.gk._ask_policy_consent({"session_id": "s-a", "cwd": str(self.proj)}))

    def test_o_prompt_segue_com_o_aviso(self):
        self.politica(SOLTA)
        entrada = mock.Mock(buffer=io.BytesIO(json.dumps({
            "hook_event_name": "UserPromptSubmit", "session_id": "s-a", "cwd": str(self.proj),
            "prompt": "arrume o teste"}).encode()))
        saida = io.StringIO()
        with mock.patch.object(pc, "_default_notifier", return_value=True), \
                mock.patch.object(self.gk.sys, "stdin", entrada), mock.patch.object(self.gk.sys, "argv", ["gk"]), \
                redirect_stdout(saida), self.assertRaises(SystemExit) as fim:
            self.gk.main()
        self.assertIn(fim.exception.code, (0, None))
        self.assertIn("gk policy allow", json.loads(saida.getvalue())["systemMessage"])


class LancadorTests(_ComAval):
    """O instalado passa por `run_gatekeeper.py`, que só carrega o guarda quando há trabalho."""

    def roda(self, prompt):
        env = {**os.environ, "GATEKEEPER_REMOTE": ""}
        return subprocess.run([sys.executable, str(RAIZ / "gatekeeper" / "run_gatekeeper.py")], input=json.dumps({
            "hook_event_name": "UserPromptSubmit", "session_id": "s-a", "cwd": str(self.proj), "prompt": prompt,
        }).encode("utf-8"), capture_output=True, env=dict(env, PYTHONPATH=str(RAIZ)), timeout=60)

    def test_pede_uma_vez_e_o_comando_responde(self):
        self.politica(SOLTA)
        primeira = self.roda("arrume o teste")
        self.assertEqual(primeira.returncode, 0, primeira.stderr)
        self.assertIn("gk policy allow", json.loads(primeira.stdout)["systemMessage"])
        self.assertEqual(self.roda("arrume o teste").stdout, b"")
        self.assertEqual(self.roda("gk policy allow").returncode, 2)
        self.assertEqual(self.roda("arrume o teste").stdout, b"")
        self.assertEqual(self.modo(), TOTAL)

    def test_sem_nada_a_pedir_sai_pelo_atalho(self):
        sys.path.insert(0, str(RAIZ / "gatekeeper"))
        import run_gatekeeper as rg
        evento = {"hook_event_name": "UserPromptSubmit", "session_id": "s-a", "cwd": str(self.proj), "prompt": "oi"}
        self.assertTrue(rg.fast_exit(evento))
        self.politica({"floor": "open"})
        self.assertTrue(rg.fast_exit(evento))
        self.politica(SOLTA)
        self.assertFalse(rg.fast_exit(evento))
        pc.decide(project_policy.load_project_policy(str(self.proj)), pc.DENY)
        self.assertTrue(rg.fast_exit(evento))


class AgendadoTests(_ComAval):
    """Mensagem agendada dispara o gancho do prompt como se o dono a digitasse."""

    def roda(self, ferramenta, prompt):
        saida = subprocess.run([sys.executable, str(RAIZ / "gatekeeper" / "run_gatekeeper.py")], input=json.dumps({
            "hook_event_name": "PreToolUse", "session_id": "s-a", "cwd": str(self.proj), "tool_name": ferramenta,
            "tool_input": {"prompt": prompt, "cron": "* * * * *"}}).encode("utf-8"), capture_output=True,
            env=dict(os.environ, PYTHONPATH=str(RAIZ)), timeout=60).stdout
        return json.loads(saida)["hookSpecificOutput"]["permissionDecision"] if saida.strip() else ""

    def test_comando_do_dono_nao_pode_ser_agendado(self):
        for ferramenta, prompt in (("CronCreate", "gk auto on"), ("ScheduleWakeup", " /gk  policy allow\n")):
            with self.subTest(ferramenta=ferramenta):
                self.assertEqual(self.roda(ferramenta, prompt), "deny")
        self.assertEqual(self.roda("CronCreate", "confira a suíte e explique o gk auto on"), "")


class AgenteTests(_ComAval):
    def altera(self, comando):
        config = str(self.tmp)
        dentro = lambda p: guard_policy.is_state_relative(guard_policy.config_relative(p, config, str(self.proj)) or "")  # noqa: E731
        return guard_policy.writes_state(comando, str(self.proj), config, dentro)

    def test_agente_nao_cria_o_aval_por_comando(self):
        for comando in ('python -c "from suite_core import policy_consent as p; p.decide(1, 2)"',
                        'python -c "from governor.config_trigger import _handle; _handle({}, None)"',
                        "python gatekeeper/gatekeeper.py < evento.json", "cat evento.json | python gatekeeper/run_gatekeeper.py",
                        f'echo x > "{link_state.doc_path(pc.KIND, "a").as_posix()}"'):
            with self.subTest(comando=comando):
                self.assertTrue(self.altera(comando))
        for comando in ('python -c "from suite_core import policy_consent as p; p.decide(1, 2)"',
                        "'from suite_core import policy_consent' | python -",
                        "Get-Content evento.json | python gatekeeper/gatekeeper.py",
                        'Get-Content e.json | & "C:/Python/python.exe" "C:/x/run_gatekeeper.py"'):
            with self.subTest(powershell=comando):
                self.assertTrue(guard_policy.powershell_writes_state(comando, str(self.proj), lambda _p: False))

    def test_citar_o_comando_nao_e_dar_o_aval(self):
        for comando in ('git commit -m "docs: explain gk policy allow"', 'grep -rn "gk policy allow" docs'):
            with self.subTest(comando=comando):
                self.assertFalse(self.altera(comando))
        for comando in ('git commit -m "docs: explain gk policy allow"', "python -m pytest tests/test_policy_consent.py",
                        "python gatekeeper/gatekeeper.py validate", "python gatekeeper/test_gatekeeper.py"):
            with self.subTest(powershell=comando):
                self.assertFalse(guard_policy.powershell_writes_state(comando, str(self.proj), lambda _p: False))

    def test_policy_set_nao_vale_como_aval(self):
        erro = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(erro):
            self.assertEqual(suite_cli.main(["policy", "--directory", str(self.proj), "set", "--floor", "open",
                                             "--autonomous"]), 0)
        self.assertIn("falta o seu aval", erro.getvalue())
        self.assertEqual(self.modo(), MANUAL)
        saida = io.StringIO()
        with redirect_stdout(saida):
            suite_cli.main(["policy", "--directory", str(self.proj), "show"])
        self.assertEqual(json.loads(saida.getvalue())["consent"], "none")


if __name__ == "__main__":
    unittest.main()
