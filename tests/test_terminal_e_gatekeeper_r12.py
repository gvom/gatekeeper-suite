"""Terminal e Gatekeeper ao mesmo tempo (GATE-20261223-23)."""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "gatekeeper")):
    if p not in sys.path:
        sys.path.insert(0, p)

import gatekeeper as gk  # noqa: E402
import plan_gate  # noqa: E402
from plan_review import config as cfgmod  # noqa: E402
from suite_core import dual_surface as ds  # noqa: E402
from suite_core import hook_budget  # noqa: E402
from suite_core.miniapp import decision_inbox as inbox  # noqa: E402
from suite_core.miniapp import routes  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

LIGADO = {"GATEKEEPER_DUAL_SURFACE": "true", "GATEKEEPER_REMOTE": "telegram", "GATEKEEPER_REMOTE_MODE": "hybrid",
          "GATEKEEPER_REMOTE_TOKEN": "1:x", "GATEKEEPER_REMOTE_CHAT_ID": "1", "CLAUDE_CODE_ENTRYPOINT": "cli",
          "GATEKEEPER_MINIAPP": "true"}
PERGUNTAS = [{"question": "Qual banco?", "header": "Banco", "multiSelect": False,
              "options": [{"label": "Postgres"}, {"label": "SQLite"}]}]
PLANO = "# Plano\n\n## Fase 1\nFazer.\n"


def morto() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


class Telegram:
    """Bot de mentira: guarda o que saiu e toca o botao pedido assim que o teclado aparece."""

    def __init__(self, toque: str = "", ao_ler=None):
        self.toque, self.ao_ler = toque, ao_ler
        self.enviados, self.limpos, self.fila, self.lidos, self.id = [], [], [], 0, 0

    def __call__(self, metodo, params, *_a, **_k):
        if metodo == "sendMessage":
            self.enviados.append(params)
            for linha in (params.get("reply_markup") or {}).get("inline_keyboard") or []:
                for b in linha:
                    if self.toque and str(b.get("callback_data", "")).startswith(self.toque):
                        self.id += 1
                        self.fila.append({"update_id": self.id, "callback_query": {
                            "id": str(self.id), "from": {"id": 1}, "data": b["callback_data"], "message": {"message_id": 7}}})
                        self.toque = ""
            return {"ok": True, "result": {"message_id": 7}}
        if metodo == "getUpdates":
            if params.get("timeout"):
                self.lidos += 1
                if self.lidos > 40:
                    raise AssertionError("a espera nao terminou")
                if self.ao_ler:
                    self.ao_ler(self.lidos)
            saida, self.fila = [u for u in self.fila if u["update_id"] >= params.get("offset", 0)], []
            return {"ok": True, "result": saida}
        if metodo.startswith("editMessage"):
            self.limpos.append(params["message_id"])
        return {"ok": True, "result": {}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dual-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.transcript = self.tmp / "s1.jsonl"
        self.transcript.write_text("", encoding="utf-8")
        self.liga(mock.patch.dict(os.environ, {**LIGADO, "CLAUDE_CONFIG_DIR": str(self.tmp)}))
        for alvo, valor in (("REMOTE_ENABLED", True), ("REMOTE_TOKEN", "1:x"), ("REMOTE_CHAT_ID", "1"),
                            ("REMOTE_MODE", "legacy"), ("REMOTE_TIMEOUT", 5),
                            ("REMOTE_ASK_FILE", str(self.tmp / "asks.json")),
                            ("QUESTION_ANSWERS_FILE", str(self.tmp / "respostas.json")),
                            ("SESSION_FILE", str(self.tmp / "sessao.json")),
                            ("CACHE_FILE", str(self.tmp / "cache.json")),
                            ("LOG_FILE", str(self.tmp / "gk.log")),
                            ("_is_autonomous", lambda *_a, **_k: False),
                            ("_content_review", lambda *_a, **_k: None),
                            ("make_decision", lambda _e: ("ask", "motivo"))):
            self.liga(mock.patch.object(gk, alvo, valor))
        self.politica = self.tmp / "politica.json"
        self.liga(mock.patch.object(ds, "_policy_file", lambda: self.politica))
        self.liga(mock.patch.object(ds, "_CHECK_EVERY_S", 0.0))
        self.liga(mock.patch.object(ds.LocalAnswer, "_live", lambda _s, unknown: unknown))

    def liga(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def bot(self, *a, **k):
        t = Telegram(*a, **k)
        self.liga(mock.patch.object(gk, "_tg_api", t))
        return t

    def evento(self, evento="PermissionRequest", tool="Bash", entrada=None, **kw):
        return {"hook_event_name": evento, "session_id": "s1", "cwd": str(self.tmp), "tool_name": tool,
                "tool_input": entrada or {"command": "curl --version"}, "transcript_path": str(self.transcript),
                "prompt_id": "p1", **kw}

    def grava(self, *blocos):
        with open(self.transcript, "a", encoding="utf-8") as f:
            for b in blocos:
                papel = "assistant" if b["type"] == "tool_use" else "user"
                f.write(json.dumps({"type": papel, "message": {"content": [b]}}) + "\n")

    def roda(self, evento):
        saida = io.StringIO()
        entrada = mock.Mock(buffer=io.BytesIO(json.dumps(evento).encode("utf-8")))
        with redirect_stdout(saida), mock.patch.object(gk.sys, "stdin", entrada), \
                mock.patch.object(gk.sys, "argv", ["gatekeeper.py"]):
            try:
                gk.main()
            except SystemExit:
                pass
        return json.loads(saida.getvalue() or "{}")

    def esperas(self):
        return list((self.tmp / "gatekeeper-suite" / "dual-waits").glob("*.json"))


class AnaliseUmaVezTests(Base):
    """O dialogo ja esta aberto: refazer a analise ali atrasava o celular ate o dono responder no terminal."""

    def setUp(self):
        super().setUp()
        (self.tmp / "gatekeeper_secret.key").write_text("e" * 64, encoding="utf-8")
        self.analises, self.leituras = [], []
        self.liga(mock.patch.object(gk, "make_decision", lambda e: (
            self.analises.append(e["hook_event_name"]), ("ask", "motivo da analise"))[1]))
        self.liga(mock.patch.object(gk, "_content_review", lambda e, _t: (
            self.leituras.append(e["hook_event_name"]), (None, "nota do conteudo"))[1]))

    def decide(self, evento):
        return self.roda(evento)["hookSpecificOutput"]["decision"]["behavior"]

    def test_o_celular_recebe_o_que_a_primeira_passagem_apurou(self):
        t = self.bot("a:")
        self.roda(self.evento("PreToolUse"))
        self.assertEqual(self.decide(self.evento()), "allow")
        self.assertEqual((self.analises, self.leituras), (["PreToolUse"], ["PreToolUse"]))
        self.assertIn("nota do conteudo", str(t.enviados))

    def test_vale_uma_vez_e_so_para_a_mesma_chamada(self):
        self.roda(self.evento("PreToolUse"))
        for outro in (self.evento(entrada={"command": "curl --help"}), self.evento(session_id="s2")):
            self.bot("a:")
            self.decide(outro)
        self.assertEqual(self.leituras.count("PermissionRequest"), 2)
        for _ in range(2):
            self.bot("a:")
            self.decide(self.evento())
        self.assertEqual(self.leituras.count("PermissionRequest"), 3)

    def test_analise_velha_ou_adulterada_nao_vale(self):
        self.roda(self.evento("PreToolUse"))
        with mock.patch.object(gk, "_HANDED_OVER_S", -1.0):
            self.bot("a:")
            self.decide(self.evento())
        self.assertEqual(self.leituras.count("PermissionRequest"), 1)
        self.roda(self.evento("PreToolUse"))
        (nota,) = (self.tmp / "gatekeeper-suite" / "link-state" / "analysis").glob("*.json")
        nota.write_text(nota.read_text(encoding="utf-8").replace("motivo", "forjado"), encoding="utf-8")
        t = self.bot("a:")
        self.decide(self.evento())
        self.assertNotIn("forjado", str(t.enviados))
        self.assertEqual(self.leituras.count("PermissionRequest"), 2)

    def test_sem_onde_guardar_a_pergunta_sai_do_mesmo_jeito(self):
        from suite_core import link_state
        with mock.patch.object(link_state, "write_doc", side_effect=OSError):
            r = self.roda(self.evento("PreToolUse"))
        self.assertEqual(r["hookSpecificOutput"]["permissionDecision"], "ask")
        self.bot("a:")
        self.assertEqual(self.decide(self.evento()), "allow")

    def test_com_o_dialogo_aberto_a_leitura_de_conteudo_e_curta(self):
        self.assertEqual(gk._content_timeout(), gk.CONTENT_ANALYSIS_TIMEOUT)
        with mock.patch.dict(gk._DUAL, {"wait": mock.Mock()}):
            self.assertLessEqual(gk._content_timeout(), 20)


class PermissaoTests(Base):
    def test_o_pretooluse_devolve_na_hora_e_o_dialogo_leva_ao_telegram(self):
        t = self.bot("a:")
        r = self.roda(self.evento("PreToolUse"))
        self.assertEqual(r["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertEqual(t.enviados, [])
        r = self.roda(self.evento())
        self.assertEqual(r["hookSpecificOutput"]["decision"]["behavior"], "allow")
        self.assertEqual(self.esperas(), [])

    def test_desligado_legado_e_sessao_sem_dialogo_continuam_como_antes(self):
        for muda in ({"GATEKEEPER_DUAL_SURFACE": "false"}, {"GATEKEEPER_REMOTE_MODE": "legacy"},
                     {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            with self.subTest(muda=muda), mock.patch.dict(os.environ, muda), \
                    mock.patch.object(gk, "REMOTE_ASK_FILE", str(self.tmp / f"{len(str(muda))}.json")):
                self.bot("a:")
                r = self.roda(self.evento("PreToolUse"))
                self.assertEqual(r["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_espera_passa_do_prazo_curto(self):
        relogio = [time.time()]
        self.liga(mock.patch.object(gk.time, "time", lambda: relogio[0]))

        def horas_depois(n):
            relogio[0] += 3600
            if n == 5:
                t.fila.append({"update_id": 99, "callback_query": {"id": "9", "from": {"id": 1}, "message": {"message_id": 7},
                              "data": t.enviados[0]["reply_markup"]["inline_keyboard"][0][1]["callback_data"]}})
        t = self.bot(ao_ler=horas_depois)
        self.assertEqual(self.roda(self.evento())["hookSpecificOutput"]["decision"]["behavior"], "deny")

    def test_resposta_no_terminal_encerra_o_remoto_sem_decidir(self):
        uso = {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "curl --version"}}
        antigo = {**uso, "id": "t1"}
        self.grava(antigo, {"type": "tool_result", "tool_use_id": "t1"}, uso)
        t = self.bot(ao_ler=lambda n: n == 3 and self.grava({"type": "tool_result", "tool_use_id": "t2"}))
        self.assertNotIn("hookSpecificOutput", self.roda(self.evento()))
        self.assertGreaterEqual(t.lidos, 3, "chamada igual e antiga nao conta como resposta")
        self.assertIn(7, t.limpos)
        self.assertEqual(self.esperas(), [])

    def test_chamada_igual_pergunta_de_novo(self):
        t = self.bot("a:")
        self.roda(self.evento())
        t.toque = "d:"
        r = self.roda(self.evento())
        self.assertEqual((len(t.enviados), r["hookSpecificOutput"]["decision"]["behavior"]), (2, "deny"))

    def test_pedido_vivo_de_outra_chamada_igual_nao_e_dividido(self):
        escopo = gk._ask_scope("s1", gk.make_cache_key(self.evento()))
        (self.tmp / "asks.json").write_text(json.dumps({"active": {escopo: "outro"}, "asks": {"outro": {
            "cache_key": escopo, "message_id": 5, "ts": time.time(), "state": "pending", "wait": 9999,
            "pid": os.getppid()}}}), encoding="utf-8")
        t = self.bot("a:")
        self.roda(self.evento())
        self.assertEqual(len(t.enviados), 1)
        self.assertEqual(gk._remote_ask_by_nonce("outro")["state"], "pending")

    def test_sem_dialogo_nao_ha_espera_longa(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}):
            self.assertFalse(ds.waits_here(self.evento()))


class PerguntaTests(Base):
    def test_formulario_sai_no_dialogo_e_a_resposta_volta(self):
        t = self.bot("t:")
        ev = dict(tool="AskUserQuestion", entrada={"questions": PERGUNTAS})
        r = self.roda(self.evento("PreToolUse", **ev))
        self.assertNotIn("updatedInput", r["hookSpecificOutput"])
        self.assertEqual(t.enviados, [])
        r = self.roda(self.evento(**ev))
        self.assertEqual(r["hookSpecificOutput"]["decision"]["updatedInput"]["answers"], {"Qual banco?": "Postgres"})

    def test_mesma_pergunta_de_novo_nao_leva_a_resposta_antiga(self):
        t = self.bot("t:")
        ev = dict(tool="AskUserQuestion", entrada={"questions": PERGUNTAS})
        self.roda(self.evento(**ev))
        self.roda(self.evento("PreToolUse", tool_use_id="q2", **ev))
        t.toque = "x:"
        self.assertEqual(self.roda(self.evento(**ev)), {})
        self.assertEqual(len(t.enviados), 2)

    def test_resposta_no_terminal_encerra_o_formulario(self):
        uso = {"type": "tool_use", "id": "q1", "name": "AskUserQuestion", "input": {"questions": PERGUNTAS}}
        t = self.bot(ao_ler=lambda n: self.grava(uso) if n == 1 else n == 3 and self.grava(
            {"type": "tool_result", "tool_use_id": "q1"}))
        r = self.roda(self.evento(tool="AskUserQuestion", entrada={"questions": PERGUNTAS}))
        self.assertEqual(r, {})
        self.assertIn(7, t.limpos)


class PlanoTests(Base):
    def setUp(self):
        super().setUp()
        (self.tmp / "gatekeeper-suite").mkdir(exist_ok=True)
        cfgmod.write_config(cfgmod.PlanReviewConfig(present=True, enabled=True, on_undecided="deny"))
        (self.tmp / "settings.json").write_text(json.dumps({"hooks": {"PermissionRequest": [
            {"hooks": [{"command": "py plan_gate.py"}]}]}}), encoding="utf-8")

    def gate(self, evento, bot, **kw):
        ev = self.evento(evento, "ExitPlanMode", {"plan": PLANO, "planFilePath": "/p/plano.md", "allowedPrompts": [1]}, **kw)
        saida = io.StringIO()
        with redirect_stdout(saida), mock.patch("governor.remote.RemoteInteractionBridge._get_transport",
                                                lambda _s: bot):
            plan_gate.main(stdin_text=json.dumps(ev))
        return json.loads(saida.getvalue() or "{}")

    def test_executar_ao_lado_do_dialogo(self):
        t = Telegram("execute")
        r = self.gate("PreToolUse", t)
        self.assertEqual((r["hookSpecificOutput"]["permissionDecision"], t.enviados), ("defer", []))
        d = self.gate("PermissionRequest", t)["hookSpecificOutput"]["decision"]
        self.assertEqual((d["behavior"], d["updatedInput"]["plan"]), ("allow", PLANO))
        self.assertNotIn("allowedPrompts", d["updatedInput"])

    def test_instalacao_sem_o_hook_novo_pergunta_antes_do_dialogo(self):
        (self.tmp / "settings.json").write_text("{}", encoding="utf-8")
        r = self.gate("PreToolUse", Telegram("execute"))
        self.assertEqual(r["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_clique_em_plano_ja_trocado_nao_decide(self):
        from plan_review.store import PlanReviewStore

        def troca(n):
            loja = PlanReviewStore()
            loja.capture(session_id="s1", prompt_id="p1", cwd="/x", plan="# Outro", plan_file_path="/p/plano.md")
            loja.close()
            t.toque = "execute"
            t("sendMessage", t.enviados[0])
        t = Telegram(ao_ler=lambda n: n == 1 and troca(n))
        self.assertEqual(self.gate("PermissionRequest", t), {})
        loja = PlanReviewStore()
        self.addCleanup(loja.close)
        self.assertEqual(self.gate("PreToolUse", Telegram())["hookSpecificOutput"]["permissionDecision"], "defer")

    def test_terminal_primeiro_nao_decide_nada(self):
        entrada = {"plan": PLANO, "planFilePath": "/p/plano.md", "allowedPrompts": [1]}
        self.grava({"type": "tool_use", "id": "x1", "name": "ExitPlanMode", "input": entrada})
        t = Telegram(ao_ler=lambda n: n == 2 and self.grava({"type": "tool_result", "tool_use_id": "x1"}))
        self.assertEqual(self.gate("PermissionRequest", t), {})

    def test_plano_de_subagente_e_flag_desligada_nao_esperam(self):
        t = Telegram("execute")
        self.assertEqual(self.gate("PermissionRequest", t, agent_id="a1"), {})
        with mock.patch.dict(os.environ, {"GATEKEEPER_DUAL_SURFACE": "false"}):
            self.assertEqual(self.gate("PermissionRequest", t), {})
        self.assertEqual(t.enviados, [])


class LimpezaTests(Base):
    def test_hook_morto_pelo_terminal_solta_card_e_botoes(self):
        card = inbox.post_card("permission", {}, ["a", "d"], 999.0, session_id="s1")
        with ds.waiting("s1") as espera:
            from suite_core.run_manifest import ManifestStore
            loja = ManifestStore()
            loja.open_run(session_id="s1", goal="x", plan_path="", phases=[{"id": "f1", "title": "Um"}],
                          planned_tests=(), acceptance=())
            with mock.patch.dict(gk._DUAL, {"wait": espera}):
                gk._manifest_open_interaction("s1", "perm-1", "PERMISSION_REQUEST", description="x")
            self.assertTrue(loja.load("s1").pending_interaction)
            espera.note(card=card.id, message_id=42)
            self.assertEqual(ds.reap(), 0, "quem ainda espera nao e tocado")
            arquivo = self.esperas()[0]
            arquivo.rename(arquivo.with_name(f"{morto()}-1.json"))
        self.assertEqual(ds.reap(), 1)
        self.assertEqual(ds.reap(), 0)
        self.assertFalse(loja.load("s1").pending_interaction)
        status, _ = routes.card_answer(VerifiedInitData(user_id=1, auth_date=0), {"decision": "a"}, card.id)
        self.assertNotEqual(status, 200, "clique tardio nao decide nada")
        self.assertTrue((self.tmp / "gatekeeper-suite" / "stale-buttons" / "42.json").exists())

    def test_resposta_no_terminal_nao_gera_aviso_de_terminal_esperando(self):
        """24/12, 01:39: o aviso foi calado durante a espera e saiu logo depois da resposta."""
        from suite_core import permission_watch
        entrada = {"questions": PERGUNTAS}
        self.grava({"type": "tool_use", "id": "x1", "name": "AskUserQuestion", "input": entrada})

        def ao_ler(n):
            if n == 1:
                self.assertTrue(permission_watch.should_silence("s1"))
            if n == 2:
                self.grava({"type": "tool_result", "tool_use_id": "x1"})
        self.bot(ao_ler=ao_ler)
        with mock.patch.object(gk, "_notify_terminal_waiting") as aviso:
            self.assertEqual(self.roda(self.evento(tool="AskUserQuestion", entrada=entrada)), {})
        aviso.assert_not_called()

    def test_sessao_fechada_encerra_a_espera(self):
        with mock.patch.object(ds.LocalAnswer, "_live", side_effect=[True, False]):
            self.assertTrue(ds.LocalAnswer(self.evento()).given())


class LimiteInstaladoTests(Base):
    """24/12: chave ligada depois da instalacao; a politica ficou com 437 s, o hook esperou alem
    disso e o Claude Code o matou, derrubando a pergunta."""

    def instala(self, limite, arquivo=None):
        (arquivo or self.politica).write_text(json.dumps({"hooks": {"PermissionRequest": [
            {"matcher": "ExitPlanMode", "hooks": [{"command": "py plan_gate.py", "timeout": 346200}]},
            {"matcher": ".*", "hooks": [{"command": "py run_gatekeeper.py", "timeout": limite}]}]}}), "utf-8")

    def test_a_espera_cabe_no_limite_que_esta_instalado(self):
        self.assertEqual(ds.wait_s(), ds.WAIT_S)
        self.instala(ds.HOOK_TIMEOUT_S)
        self.assertEqual(ds.wait_s(), ds.WAIT_S)
        self.instala(437)
        self.assertEqual(ds.wait_s(), 377)
        self.instala(300, self.tmp / "settings.json")
        self.assertEqual(ds.wait_s(), 240, "vale o menor dos dois registros")

    def test_fim_da_espera_curta_deixa_a_pergunta_no_terminal(self):
        self.instala(437)
        agora = time.monotonic()
        with mock.patch.object(gk, "_PROCESS_START", agora - 376):
            self.bot(ao_ler=lambda _n: time.sleep(0.2))
            r = self.roda(self.evento(tool="AskUserQuestion", entrada={"questions": PERGUNTAS}))
        self.assertNotIn("hookSpecificOutput", r)
        self.assertLess(time.monotonic() - agora, 20)
        self.assertEqual(self.esperas(), [])

    def test_ligar_a_chave_com_politica_antiga_pede_reinstalacao(self):
        self.instala(437)
        self.assertTrue(ds.needs_reinstall(LIGADO))
        self.assertFalse(ds.needs_reinstall({}))
        self.instala(ds.HOOK_TIMEOUT_S)
        self.assertFalse(ds.needs_reinstall(LIGADO))


class LimiteDoHookTests(unittest.TestCase):
    def test_so_o_permission_request_ganha_o_limite_longo(self):
        def hooks():
            return {"hooks": {e: [{"hooks": [{"command": "py gatekeeper.py", "timeout": 420}]}]
                              for e in ("PreToolUse", "PermissionRequest")}}
        dados = hooks()
        self.assertEqual(hook_budget.permission_timeout({}, 300), 300)
        hook_budget.sync_hook_timeouts(dados, 300, hook_budget.permission_timeout(LIGADO, 300))
        self.assertEqual(dados["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"], 300)
        self.assertEqual(dados["hooks"]["PermissionRequest"][0]["hooks"][0]["timeout"], ds.HOOK_TIMEOUT_S)


class IsolamentoTests(unittest.TestCase):
    def test_nenhum_caminho_de_estado_aponta_para_a_instalacao_viva(self):
        vivo = str(Path.home() / ".claude").lower()
        for nome in ("LOG_FILE", "SESSION_FILE", "CACHE_FILE", "REMOTE_ASK_FILE", "QUESTION_ANSWERS_FILE"):
            self.assertFalse(str(getattr(gk, nome)).lower().startswith(vivo), nome)


if __name__ == "__main__":
    unittest.main(verbosity=2)
