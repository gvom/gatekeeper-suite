"""Rodada 12, Fase 2 (GATE-20261223-01/07/09): entrega, vencimento e execução do plano."""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT, ROOT / "gatekeeper"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from governor.remote import RemoteInteractionBridge  # noqa: E402
from plan_review import protocol, store as st  # noqa: E402

PLANO = "# Plano\n\n## Fase 1\nFazer.\n"


class IsoladoTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="plan-r12-")
        env = {"CLAUDE_CONFIG_DIR": self.tmp}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)


class Transporte:
    """Transporte roteirizado: `updates` é a sequência de respostas do getUpdates com offset."""

    def __init__(self, updates=(), envio_ok=True):
        self.updates = list(updates)
        self.envio_ok = envio_ok
        self.chamadas = []

    def __call__(self, metodo, params, timeout):
        self.chamadas.append((metodo, params))
        if metodo == "sendMessage":
            if not self.envio_ok:
                raise OSError("broker inalcancavel")
            self.nonce = params["reply_markup"]["inline_keyboard"][0][0]["callback_data"].split(":")[1]
            return {"ok": True, "result": {"message_id": 7}}
        if metodo == "getUpdates" and "offset" in params:
            passo = self.updates.pop(0) if self.updates else {"ok": True, "result": []}
            if isinstance(passo, Exception):
                raise passo
            if passo == "clique":
                return {"ok": True, "result": [{"update_id": 1, "callback_query": {
                    "id": "cq", "from": {"id": 42}, "data": f"execute:{self.nonce}",
                    "message": {"message_id": 7}}}]}
            time.sleep(0.02)
            return passo
        return {"ok": True, "result": []}

    def de(self, metodo):
        return [p for m, p in self.chamadas if m == metodo]


def _ponte(t, timeout=5):
    p = RemoteInteractionBridge(enabled=True, transport=t, chat_id="42", timeout=timeout)
    p._retry_wait_s = 0.01
    return p


OPCOES = [("Executar", "execute"), ("Modificar", "modify")]


class EsperaTests(IsoladoTestCase):
    def test_falha_de_rede_isolada_nao_encerra_a_espera(self):
        for falha in (OSError("rede"), {}, {"ok": False}):
            t = Transporte([falha, "clique"])
            self.assertEqual(_ponte(t).ask("p", OPCOES), "execute", falha)

    def test_vencimento_tira_os_botoes_e_avisa(self):
        t = Transporte()
        p = _ponte(t, timeout=1)
        self.assertIsNone(p.ask("pergunta", OPCOES))
        self.assertTrue(p.last_ask_delivered)
        edicao = t.de("editMessageText")[0]
        self.assertEqual(edicao["message_id"], 7)
        self.assertEqual(edicao["reply_markup"], {"inline_keyboard": []})
        self.assertIn("pergunta", edicao["text"])
        self.assertIn("terminal", edicao["text"].lower())

    def test_mensagem_no_limite_perde_so_os_botoes(self):
        t = Transporte()
        _ponte(t, timeout=1).ask("x" * 4090, OPCOES)
        self.assertEqual(t.de("editMessageText"), [])
        self.assertEqual(t.de("editMessageReplyMarkup")[0]["reply_markup"], {"inline_keyboard": []})

    def test_envio_que_falhou_nao_conta_como_entregue(self):
        p = _ponte(Transporte(envio_ok=False))
        self.assertIsNone(p.ask("p", OPCOES))
        self.assertFalse(p.last_ask_delivered)


class CliqueOrfaoTests(IsoladoTestCase):
    def _clique(self, dado, idade=0):
        from governor import config_trigger
        t = Transporte()
        with mock.patch.object(config_trigger, "_authorized_chat", return_value="42"):
            r = config_trigger._handle({"callback_query": {
                "id": "cq", "from": {"id": 42}, "data": dado,
                "message": {"message_id": 7, "date": int(time.time() - idade)}}}, t)
        return r, t

    def test_clique_depois_do_prazo_recebe_resposta(self):
        t = Transporte()
        _ponte(t, timeout=1).ask("p", OPCOES)
        r, u = self._clique(f"execute:{t.nonce}")
        self.assertTrue(r)
        self.assertTrue(u.de("answerCallbackQuery")[0]["text"])
        self.assertEqual(u.de("editMessageReplyMarkup")[0]["message_id"], 7)

    def test_clique_ja_atendido_pelo_dono_da_pergunta_e_ignorado(self):
        t = Transporte(["clique"])
        self.assertEqual(_ponte(t).ask("p", OPCOES), "execute")
        r, u = self._clique(f"execute:{t.nonce}")
        self.assertFalse(r)
        self.assertEqual(u.chamadas, [])

    def test_pergunta_ainda_aberta_e_ignorada(self):
        from suite_core import ask_registry
        ask_registry.opened("abcd1234", time.time() + 60)
        self.assertFalse(self._clique("execute:abcd1234")[0])

    def test_dono_da_pergunta_morto_conta_como_orfao(self):
        from suite_core import ask_registry
        ask_registry.opened("abcd1234", time.time() + 60, pid=999999999)
        self.assertTrue(self._clique("execute:abcd1234")[0])

    def test_mensagem_de_antes_do_registro(self):
        self.assertFalse(self._clique("execute:00000000", idade=5)[0])
        self.assertTrue(self._clique("execute:00000000", idade=3600)[0])

    def test_callback_de_outro_fluxo_ou_de_outra_pessoa_nao_e_tocado(self):
        self.assertFalse(self._clique("a:0123456789", idade=3600)[0])
        from governor import config_trigger
        t = Transporte()
        with mock.patch.object(config_trigger, "_authorized_chat", return_value="42"):
            self.assertFalse(config_trigger._handle({"callback_query": {
                "id": "x", "from": {"id": 7}, "data": "execute:00000000",
                "message": {"message_id": 1, "date": 1}}}, t))
        self.assertEqual(t.chamadas, [])


def _evento(**kw):
    base = {"hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "session_id": "sess-1",
            "prompt_id": "p1", "cwd": "/x", "permission_mode": "plan", "transcript_path": "",
            "tool_input": {"plan": PLANO, "planFilePath": "/p/plan.md"}}
    base.update(kw)
    return base


class CardTests(IsoladoTestCase):
    def test_card_leva_a_sessao_do_pedido(self):
        from plan_review import manual
        visto = {}

        class Canal:
            _bridge = None

            def available(self): return True

            def ask_decision(self, prompt, *, offer_panel=False, context=None):
                from plan_review.telegram import Answer
                visto.update(context)
                return Answer()
        loja = st.PlanReviewStore()
        self.addCleanup(loja.close)
        pedido = protocol.build_request(_evento())
        c, r, _ = loja.capture(session_id="sess-1", prompt_id="p1", cwd="/x", plan=PLANO)
        manual.resolve_manual(pedido, c, r, store=loja, channel=Canal())
        self.assertEqual(visto["session_id"], "sess-1")

    def test_card_publicado_com_a_sessao(self):
        from plan_review.telegram import PlanDecisionChannel
        from suite_core.miniapp import decision_inbox as inbox
        canal = PlanDecisionChannel(_ponte(Transporte()))
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row", return_value=None):
            card_id, _ = canal._miniapp_card({"revision_hash": "h", "session_id": "sess-1"}, ["execute"])
        self.assertEqual(inbox.read(card_id)["session_id"], "sess-1")


class DedupTests(IsoladoTestCase):
    def _roda(self, transporte):
        import plan_gate
        from plan_review.telegram import PlanDecisionChannel
        cfg = mock.Mock(panel_enabled=False, decision_timeout_s=1)
        with mock.patch("plan_review.manual.build_channel",
                        return_value=PlanDecisionChannel(_ponte(transporte, 1))), \
                mock.patch.object(plan_gate, "_marca_card_enviado") as marca, \
                redirect_stdout(io.StringIO()):
            plan_gate._so_botoes(cfg, json.dumps(_evento()))
        return marca

    def test_envio_que_falhou_nao_suprime_o_aviso_de_reserva(self):
        self._roda(Transporte(envio_ok=False)).assert_not_called()

    def test_envio_feito_marca(self):
        self._roda(Transporte()).assert_called_once()


class ExecutarTests(IsoladoTestCase):
    """PermissionRequest de ExitPlanMode: plano já autorizado não volta a perguntar no terminal."""

    def setUp(self):
        super().setUp()
        loja = st.PlanReviewStore()
        c, r, _ = loja.capture(session_id="sess-1", prompt_id="p1", cwd="/x", plan=PLANO)
        from plan_review import state_machine
        loja.set_state(c.cycle_id, state_machine.WAITING_USER)
        loja.record_approval(c.cycle_id, r.revision_hash, kind="USER_EXECUTE", actor="42")
        loja.authorize(c.cycle_id, r.revision_hash)
        loja.close()

    def _saida(self, **kw):
        import gatekeeper as gk
        return gk._approved_plan_output(_evento(hook_event_name="PermissionRequest", **kw))

    def test_plano_autorizado_libera_com_o_input_completo(self):
        d = self._saida()["hookSpecificOutput"]["decision"]
        self.assertEqual(d["behavior"], "allow")
        self.assertEqual(d["updatedInput"], _evento()["tool_input"])

    def test_nada_e_liberado_fora_do_que_foi_aprovado(self):
        outro = {"plan": PLANO + "mais", "planFilePath": "/p/plan.md"}
        for kw in ({"tool_input": outro}, {"session_id": "outra"}, {"prompt_id": "p2"},
                   {"agent_id": "sub-1"}, {"tool_input": {}}, {"tool_input": None}):
            self.assertIsNone(self._saida(**kw), kw)

    def test_aprovado_so_pelo_painel_ainda_pergunta_no_terminal(self):
        loja = st.PlanReviewStore()
        loja._conexao.execute("UPDATE approval SET kind = 'AUTO_APPROVED'")
        loja._conexao.commit()
        loja.close()
        self.assertIsNone(self._saida())

    def test_permissoes_pedidas_junto_do_plano_nao_passam_sem_o_dono_ver(self):
        com = {**_evento()["tool_input"], "allowedPrompts": [{"tool": "Bash", "prompt": "delete anything"}]}
        d = self._saida(tool_input=com)["hookSpecificOutput"]["decision"]
        self.assertEqual(d["updatedInput"], _evento()["tool_input"])

    def test_sem_banco_nao_cria_banco(self):
        os.remove(st.default_path())
        self.assertIsNone(self._saida())
        self.assertFalse(st.default_path().exists())


class NoTotalTestCase(IsoladoTestCase):
    """Sessão em Autônomo total, com os avisos guardados em `self.avisos`."""

    def setUp(self):
        super().setUp()
        import gatekeeper as gk
        from plan_review.config import PlanReviewConfig
        self.gk, self.modo, self.avisos = gk, (True, "open"), []
        self.config = mock.Mock(return_value=PlanReviewConfig())
        for p in (mock.patch.object(gk, "_is_autonomous", lambda *_a, **_k: self.modo[0]),
                  mock.patch.object(gk, "_auto_floor", lambda *_a, **_k: self.modo[1]),
                  mock.patch.object(gk, "REMOTE_ENABLED", True), mock.patch.object(gk, "REMOTE_TOKEN", "t"),
                  mock.patch.object(gk, "REMOTE_CHAT_ID", "1"), mock.patch.object(gk, "log", lambda *_a: None),
                  mock.patch.object(gk, "_tg_api", lambda _m, p, _t: self.avisos.append(p) or {"ok": True}),
                  mock.patch("plan_review.config.load_config", self.config)):
            p.start()
            self.addCleanup(p.stop)


class AutonomoTotalTests(NoTotalTestCase):
    """No Autônomo total o plano segue sem o dono (GATE-20261223-27)."""

    def _saida(self, **kw):
        return self.gk._total_plan_output(_evento(**{"hook_event_name": "PermissionRequest", **kw}))

    def test_libera_e_avisa_sem_as_permissoes_pedidas_junto(self):
        com = {**_evento()["tool_input"], "allowedPrompts": [{"tool": "Bash", "prompt": "delete anything"}]}
        d = self._saida(tool_input=com)["hookSpecificOutput"]["decision"]
        self.assertEqual((d["behavior"], d["updatedInput"]), ("allow", _evento()["tool_input"]))
        self.assertEqual(len(self.avisos), 1)
        self.assertNotIn("reply_markup", self.avisos[0])

    def test_aviso_que_falha_nao_segura_o_plano(self):
        with mock.patch.object(self.gk, "_tg_api", side_effect=OSError):
            self.assertIsNotNone(self._saida())

    def test_outros_modos_e_outros_eventos_nao_liberam(self):
        for self.modo in ((False, "open"), (True, "balanced")):
            self.assertIsNone(self._saida(), self.modo)
        self.modo = (True, "open")
        self.assertIsNone(self._saida(hook_event_name="PreToolUse"))
        self.assertIsNone(self._saida(tool_input={}))

    def test_revisao_ligada_ou_ilegivel_continua_decidindo(self):
        from plan_review.config import ConfigError, PlanReviewConfig
        self.config.return_value = PlanReviewConfig(present=True, enabled=True)
        self.assertIsNone(self._saida())
        self.config.side_effect = ConfigError("x")
        self.assertIsNone(self._saida())

    def test_card_com_botoes_so_sai_nos_outros_modos(self):
        import plan_gate
        from plan_review import autonomy
        from plan_review.config import PlanReviewConfig
        for ligado, piso, envia in ((True, "open", False), (True, "balanced", True), (False, "open", True)):
            poder = autonomy.Authority(may_auto_approve=False, floor=piso, autonomous=ligado)
            with self.subTest(ligado=ligado, piso=piso), \
                    mock.patch("plan_review.autonomy.panel_authority", return_value=poder), \
                    mock.patch("plan_review.manual.build_channel", return_value=None) as canal:
                self.assertEqual(plan_gate._so_botoes(PlanReviewConfig(), json.dumps(_evento())), 0)
                self.assertEqual(canal.called, envia)


class ServidorMcpNoTotalTests(NoTotalTestCase):
    """Confirmação pedida por servidor MCP: recusada, sem esperar."""

    def _responde(self, **campos):
        saida, perguntas = io.StringIO(), []
        ev = {"hook_event_name": "Elicitation", "session_id": "s1", "mcp_server_name": "srv", **campos}
        with mock.patch.object(self.gk, "_remote_choice", lambda *a, **k: perguntas.append(a)), \
                redirect_stdout(saida), self.assertRaises(SystemExit):
            self.gk._handle_elicitation_event_inner(ev)
        texto = saida.getvalue().strip()
        return (json.loads(texto)["hookSpecificOutput"] if texto else {}), len(perguntas)

    def test_recusa_sem_perguntar_e_avisa(self):
        campo = {"type": "object", "properties": {"u": {"type": "string"}}}
        for campos in ({"message": "Confirmar?"}, {"message": "Usuário?", "requested_schema": campo},
                       {"message": "Entre", "mode": "url", "url": "https://x.example"},
                       {"message": "Entre", "mode": "url", "url": "ftp://x"}):
            with self.subTest(campos=campos):
                self.avisos.clear()
                self.assertEqual(self._responde(**campos),
                                 ({"hookEventName": "Elicitation", "action": "decline"}, 0))
                self.assertEqual(len(self.avisos), 1)
                self.assertIn("srv", self.avisos[0]["text"])

    def test_outros_modos_perguntam(self):
        for self.modo in ((False, "open"), (True, "balanced")):
            self.assertEqual(self._responde(message="Confirmar?"), ({}, 1), self.modo)


class CardNaMiniAppTests(IsoladoTestCase):
    def test_card_vencido_nao_aceita_resposta(self):
        from suite_core.miniapp import decision_inbox as inbox
        card = inbox.post_card("plan", {}, ["execute"], 60, clock=lambda: 1000.0)
        self.assertFalse(inbox.answer(card.id, {"value": "execute"}, "42", clock=lambda: 1061.0))
        self.assertTrue(inbox.answer(card.id, {"value": "execute"}, "42", clock=lambda: 1059.0))

    def test_pendentes_dizem_qual_e_o_plano(self):
        from suite_core.miniapp import decision_inbox as inbox, routes
        inbox.post_card("plan", {"plan_file_path": "C:\\x\\plans\\meu-plano.md"}, [], 60, session_id="s")
        _codigo, corpo = routes.pending(None, {})
        self.assertEqual(corpo["cards"][0]["label"], "meu-plano.md")


class SuspensaoTests(IsoladoTestCase):
    def _servidor(self):
        from suite_core.remote.broker_server import BrokerServer
        self.agora = 1000.0
        return BrokerServer(transport=lambda *_: {}, chat_id="42", base_dir=Path(self.tmp),
                            clock=lambda: self.agora)

    def test_hibernacao_nao_conta_como_tempo_sem_resposta(self):
        s = self._servidor()
        s._marca_pesca_ok()
        self.agora += 5
        s._tique()
        self.agora += 3600                       # PC dormiu; o tique ainda não rodou
        self.assertLess(s._sem_resposta_s(), 60)
        s._tique()                               # agora rodou
        self.assertLess(s._sem_resposta_s(), 60)

    def test_poller_travado_ainda_encerra(self):
        from suite_core.remote.broker_server import NO_SUCCESS_MAX_S
        s = self._servidor()
        s._marca_pesca_ok()
        for _ in range(int(NO_SUCCESS_MAX_S / 5) + 2):
            self.agora += 5
            s._tique()
        self.assertGreater(s._sem_resposta_s(), NO_SUCCESS_MAX_S)


if __name__ == "__main__":
    unittest.main(verbosity=2)
