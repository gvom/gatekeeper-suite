"""Decisão manual do plano: Executar, Modificar, Auto revisar — e o terminal como fallback.

A regra que ordena o arquivo: **silêncio nunca é aprovação.** Canal fora do ar, prazo estourado ou
resposta ilegível terminam em `defer` (terminal decide) ou `deny` — nunca em `allow`.

Nenhum teste toca rede: o transporte e o canal são falsos.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plan_review import manual, protocol, state_machine as sm  # noqa: E402
from plan_review import store as st  # noqa: E402
from plan_review import telegram as tg  # noqa: E402

PLANO = "# Plano\n\n## Etapa 1\nFazer a coisa com acentuação.\n"


class PontoFalso:
    """Bridge falso com a superfície que o canal usa."""

    def __init__(self, escolha=None, texto="", enabled=True, transporte=object()):
        self.escolha = escolha
        self.texto = texto
        self._enabled = enabled
        self._transporte = transporte
        self._chat_id = "42"
        self.perguntas = []

    @property
    def enabled(self):
        return self._enabled

    def _get_transport(self):
        return self._transporte

    def ask(self, prompt, options):
        self.perguntas.append({"prompt": prompt, "options": list(options)})
        return self.escolha

    def notify(self, text, event="pause", critical=False):
        return True


class CanalFalso:
    """Canal falso: devolve a resposta combinada, sem Telegram."""

    def __init__(self, resposta=None, disponivel=True):
        self.resposta = resposta or tg.Answer()
        self.disponivel = disponivel
        self.prompts = []
        self.offer_panel = None
        self._bridge = PontoFalso()

    def available(self):
        return self.disponivel

    def ask_decision(self, prompt, *, offer_panel=False, context=None):
        self.context = context
        self.prompts.append(prompt)
        self.offer_panel = offer_panel
        return self.resposta


class ManualTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-tg-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        self.store = st.PlanReviewStore()

    def tearDown(self):
        self.store.close()
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _pedido(self, plano=PLANO):
        return protocol.build_request({
            "hook_event_name": "PreToolUse", "tool_name": "ExitPlanMode", "session_id": "s1",
            "prompt_id": "p1", "tool_use_id": "t", "cwd": "/x", "permission_mode": "plan",
            "transcript_path": "/t",
            "tool_input": {"plan": plano, "planFilePath": "/p/plan.md"}})

    def _resolve(self, resposta=None, disponivel=True, panel=False, plano=PLANO):
        pedido = self._pedido(plano)
        ciclo, revisao, _ = self.store.capture(
            session_id=pedido.session_id, prompt_id=pedido.prompt_id, cwd=pedido.cwd,
            plan=pedido.plan, plan_file_path=pedido.plan_file_path)
        canal = CanalFalso(resposta, disponivel)
        decisao = manual.resolve_manual(pedido, ciclo, revisao, store=self.store,
                                        channel=canal, panel_available=panel)
        return decisao, canal, ciclo, revisao


class ExecuteTests(ManualTestCase):
    def test_execute_authorizes_the_plan(self):
        decisao, _canal, ciclo, revisao = self._resolve(tg.Answer(kind=tg.EXECUTE))
        self.assertEqual(decisao.kind, protocol.ALLOW)
        self.assertTrue(self.store.authorizes(ciclo.cycle_id, revisao.revision_hash))
        self.assertEqual(self.store.cycle(ciclo.cycle_id).state, sm.EXECUTION_AUTHORIZED)

    def test_execute_authorizes_only_the_hash_that_was_shown(self):
        # §9.1: "Autorizar somente o hash apresentado ao usuario".
        from plan_review.normalize import revision_hash
        _decisao, _canal, ciclo, _revisao = self._resolve(tg.Answer(kind=tg.EXECUTE))
        outro = revision_hash("# Plano diferente\n")
        self.assertFalse(self.store.authorizes(ciclo.cycle_id, outro))

    def test_execute_records_the_choice_and_who_made_it(self):
        _decisao, _canal, ciclo, _revisao = self._resolve(tg.Answer(kind=tg.EXECUTE))
        escolhas = self.store.choices(ciclo.cycle_id)
        self.assertEqual([e["choice"] for e in escolhas], ["USER_EXECUTE"])
        self.assertEqual(escolhas[0]["actor"], "42")

    def test_the_allow_carries_the_plan_back(self):
        decisao, _canal, _ciclo, _revisao = self._resolve(tg.Answer(kind=tg.EXECUTE))
        self.assertEqual(decisao.plan, PLANO)
        self.assertEqual(decisao.plan_file_path, "/p/plan.md")


class ModifyTests(ManualTestCase):
    def test_modify_denies_and_delivers_the_feedback(self):
        decisao, _canal, ciclo, _revisao = self._resolve(
            tg.Answer(kind=tg.MODIFY, feedback="troque a etapa 2 por outra abordagem"))
        self.assertEqual(decisao.kind, protocol.DENY)
        self.assertIn("etapa 2", decisao.additional_context)
        self.assertEqual(self.store.cycle(ciclo.cycle_id).state, sm.CHANGES_REQUIRED)

    def test_modify_persists_the_feedback(self):
        _decisao, _canal, ciclo, _revisao = self._resolve(
            tg.Answer(kind=tg.MODIFY, feedback="use outra biblioteca"))
        escolhas = self.store.choices(ciclo.cycle_id)
        self.assertEqual(escolhas[0]["choice"], "USER_MODIFY")
        self.assertIn("outra biblioteca", escolhas[0]["feedback"])

    def test_modify_without_text_still_blocks(self):
        # Sem detalhe nao ha correcao a entregar, mas a intencao de modificar ja veio: liberar
        # aqui executaria um plano que voce acabou de dizer que quer mudar.
        decisao, _canal, _ciclo, _revisao = self._resolve(tg.Answer(kind=tg.MODIFY, feedback=""))
        self.assertEqual(decisao.kind, protocol.DENY)
        self.assertTrue(decisao.additional_context)

    def test_modify_never_authorizes(self):
        _decisao, _canal, ciclo, revisao = self._resolve(tg.Answer(kind=tg.MODIFY, feedback="x"))
        self.assertFalse(self.store.authorizes(ciclo.cycle_id, revisao.revision_hash))
        self.assertFalse(self.store.has_approval(ciclo.cycle_id, revisao.revision_hash))


class AutoReviewTests(ManualTestCase):
    def test_auto_review_moves_to_reviewing_and_keeps_blocking(self):
        decisao, _canal, ciclo, _revisao = self._resolve(
            tg.Answer(kind=tg.AUTO_REVIEW), panel=True)
        self.assertEqual(decisao.kind, protocol.PENDING)
        self.assertEqual(self.store.cycle(ciclo.cycle_id).state, sm.REVIEWING)

    def test_pending_reaches_the_hook_as_deny(self):
        # "Ainda nao sei" nao pode virar liberacao.
        decisao, _canal, _ciclo, _revisao = self._resolve(
            tg.Answer(kind=tg.AUTO_REVIEW), panel=True)
        saida = protocol.to_hook_output(decisao)
        self.assertEqual(saida["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_the_panel_button_is_not_offered_when_there_is_no_panel(self):
        # Um botao que responde "ainda nao disponivel" e ruido, e deixaria o ciclo parado em
        # REVIEWING sem revisor nenhum.
        _decisao, canal, _ciclo, _revisao = self._resolve(tg.Answer(kind=tg.EXECUTE),
                                                         panel=False)
        self.assertFalse(canal.offer_panel)

    def test_the_panel_button_is_offered_when_the_panel_exists(self):
        _decisao, canal, _ciclo, _revisao = self._resolve(tg.Answer(kind=tg.EXECUTE), panel=True)
        self.assertTrue(canal.offer_panel)


class FallbackTests(ManualTestCase):
    def test_an_unavailable_channel_defers_to_the_terminal(self):
        # Rede fora do ar nao e motivo para travar o trabalho nem para liberar.
        decisao, _canal, _ciclo, _revisao = self._resolve(disponivel=False)
        self.assertEqual(decisao.kind, protocol.DEFER)

    def test_no_answer_within_the_deadline_defers(self):
        decisao, _canal, ciclo, _revisao = self._resolve(tg.Answer())
        self.assertEqual(decisao.kind, protocol.DEFER)
        self.assertEqual(self.store.cycle(ciclo.cycle_id).state, sm.WAITING_USER,
                         "a pergunta continua de pe")

    def test_silence_never_becomes_an_approval(self):
        _decisao, _canal, ciclo, revisao = self._resolve(tg.Answer())
        self.assertFalse(self.store.has_approval(ciclo.cycle_id, revisao.revision_hash))

    def test_an_unreadable_answer_denies(self):
        decisao, _canal, _ciclo, _revisao = self._resolve(tg.Answer(kind="sei-la"))
        self.assertEqual(decisao.kind, protocol.DENY)

    def test_asking_on_a_cycle_that_cannot_decide_denies(self):
        pedido = self._pedido()
        ciclo, revisao, _ = self.store.capture(
            session_id=pedido.session_id, prompt_id=pedido.prompt_id, cwd=pedido.cwd,
            plan=pedido.plan, plan_file_path=pedido.plan_file_path)
        self.store.set_state(ciclo.cycle_id, sm.WAITING_USER)
        self.store.record_approval(ciclo.cycle_id, revisao.revision_hash, kind="USER_EXECUTE")
        self.store.authorize(ciclo.cycle_id, revisao.revision_hash)
        autorizado = self.store.cycle(ciclo.cycle_id)
        decisao = manual.resolve_manual(pedido, autorizado, revisao, store=self.store,
                                        channel=CanalFalso(tg.Answer(kind=tg.EXECUTE)))
        self.assertEqual(decisao.kind, protocol.DENY)


class PromptTests(unittest.TestCase):
    """Testes estruturais (nao de idioma) -- fixam pt pra nao depender do idioma efetivo da
    maquina que roda a suite (Rodada 4, Fase 2: antes do i18n estes textos eram pt fixo)."""

    def setUp(self):
        from suite_core import i18n
        self._i18n = i18n
        self._original = i18n.language
        i18n.language = lambda **_kw: "pt"

    def tearDown(self):
        self._i18n.language = self._original

    def test_the_prompt_shows_the_plan_and_the_hash(self):
        texto = tg.build_prompt(goal_hint="pedido original", plan=PLANO,
                               revision_hash="a" * 64, round_number=2,
                               plan_file_path="/p/plan.md")
        self.assertIn("Fazer a coisa com acentuação", texto)
        self.assertIn("a" * 12, texto)
        self.assertIn("Rodada 2", texto)
        self.assertIn("pedido original", texto)

    def test_a_long_plan_is_truncated_with_the_path_to_the_rest(self):
        longo = "# Plano\n" + ("linha de plano bem comprida para inflar o texto\n" * 400)
        texto = tg.build_prompt(goal_hint="", plan=longo, revision_hash="b" * 64,
                                round_number=1, plan_file_path="/p/plan.md")
        self.assertLessEqual(len(texto), tg.TELEGRAM_LIMIT)
        self.assertIn("truncado", texto)
        self.assertIn("/p/plan.md", texto)

    def test_an_empty_plan_still_produces_a_prompt(self):
        texto = tg.build_prompt(goal_hint="", plan="", revision_hash="c" * 64,
                                round_number=1, plan_file_path="")
        self.assertIn("c" * 12, texto)


class ChannelTests(unittest.TestCase):
    """O canal real, com transporte falso."""

    def test_an_unavailable_bridge_reports_unavailable(self):
        self.assertFalse(tg.PlanDecisionChannel(PontoFalso(enabled=False)).available())
        self.assertFalse(tg.PlanDecisionChannel(PontoFalso(transporte=None)).available())

    def test_a_configured_bridge_reports_available(self):
        self.assertTrue(tg.PlanDecisionChannel(PontoFalso()).available())

    def test_execute_comes_back_as_execute(self):
        canal = tg.PlanDecisionChannel(PontoFalso(escolha=tg.EXECUTE))
        self.assertEqual(canal.ask_decision("pergunta").kind, tg.EXECUTE)

    def test_the_keyboard_offers_two_buttons_without_a_panel(self):
        ponte = PontoFalso(escolha=tg.EXECUTE)
        tg.PlanDecisionChannel(ponte).ask_decision("pergunta")
        valores = [v for _label, v in ponte.perguntas[0]["options"]]
        self.assertEqual(valores, [tg.EXECUTE, tg.MODIFY])

    def test_the_keyboard_offers_three_buttons_with_a_panel(self):
        ponte = PontoFalso(escolha=tg.EXECUTE)
        tg.PlanDecisionChannel(ponte).ask_decision("pergunta", offer_panel=True)
        valores = [v for _label, v in ponte.perguntas[0]["options"]]
        self.assertEqual(valores, [tg.EXECUTE, tg.MODIFY, tg.AUTO_REVIEW])

    def test_no_choice_comes_back_unanswered(self):
        canal = tg.PlanDecisionChannel(PontoFalso(escolha=None))
        self.assertFalse(canal.ask_decision("pergunta").answered())

    def test_an_unknown_choice_comes_back_unanswered(self):
        canal = tg.PlanDecisionChannel(PontoFalso(escolha="allow"))
        self.assertFalse(canal.ask_decision("pergunta").answered())

    def test_a_transport_that_raises_comes_back_unanswered(self):
        class PonteQueExplode(PontoFalso):
            def ask(self, prompt, options):
                raise OSError("rede caiu")

        canal = tg.PlanDecisionChannel(PonteQueExplode())
        self.assertFalse(canal.ask_decision("pergunta").answered())

    def test_modify_asks_for_the_text_and_carries_it(self):
        chamadas = []

        class Canal(tg.PlanDecisionChannel):
            def ask_text(self, prompt, *, timeout_s=None):
                chamadas.append(prompt)
                return "mude a etapa 3"

        resposta = Canal(PontoFalso(escolha=tg.MODIFY)).ask_decision("pergunta")
        self.assertEqual(resposta.kind, tg.MODIFY)
        self.assertEqual(resposta.feedback, "mude a etapa 3")
        self.assertEqual(len(chamadas), 1)

    def test_modify_without_a_reply_is_still_modify(self):
        class Canal(tg.PlanDecisionChannel):
            def ask_text(self, prompt, *, timeout_s=None):
                return ""

        resposta = Canal(PontoFalso(escolha=tg.MODIFY)).ask_decision("pergunta")
        self.assertEqual(resposta.kind, tg.MODIFY)
        self.assertEqual(resposta.feedback, "")


class TextWaitTests(unittest.TestCase):
    """`ask_text` roda sobre a fila compartilhada do Telegram."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-txt-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _transporte(self, mensagens):
        chamadas = []

        def transporte(metodo, params, timeout):
            chamadas.append((metodo, params))
            if metodo == "sendMessage":
                return {"ok": True, "result": {"message_id": 1}}
            if metodo == "getUpdates":
                return {"ok": True, "result": mensagens.pop(0) if mensagens else []}
            return {"ok": True}

        transporte.chamadas = chamadas
        return transporte

    def _canal(self, transporte, prazo=30.0):
        ponte = PontoFalso(transporte=transporte)
        relogio = {"t": 0.0}

        def clock():
            relogio["t"] += 1.0
            return relogio["t"]

        return tg.PlanDecisionChannel(ponte, timeout_s=prazo, clock=clock,
                                      sleep=lambda _s: None)

    def test_a_text_reply_from_the_owner_is_returned(self):
        transporte = self._transporte([
            [],                                            # offset inicial
            [{"update_id": 7, "message": {"from": {"id": "42"}, "text": "mude a etapa 2"}}],
        ])
        self.assertEqual(self._canal(transporte).ask_text("escreva"), "mude a etapa 2")

    def test_a_message_from_another_chat_is_ignored(self):
        transporte = self._transporte([
            [],
            [{"update_id": 7, "message": {"from": {"id": "999"}, "text": "sou intruso"}}],
        ])
        self.assertEqual(self._canal(transporte, prazo=5.0).ask_text("escreva"), "")

    def test_no_reply_returns_empty(self):
        self.assertEqual(self._canal(self._transporte([[]]), prazo=5.0).ask_text("escreva"), "")

    def test_a_send_that_fails_returns_empty(self):
        def transporte(metodo, params, timeout):
            if metodo == "sendMessage":
                return {"ok": False}
            return {"ok": True, "result": []}

        self.assertEqual(self._canal(transporte).ask_text("escreva"), "")

    def test_the_shared_telegram_lease_is_held_while_waiting(self):
        # Ignorar o lease faria a decisao de plano consumir o callback de uma aprovacao pendente
        # do guardiao — regressao numa funcionalidade existente.
        from suite_core.locks import FileLease
        lease = FileLease("telegram-poll", stale_after=120.0)
        self.assertTrue(lease.acquire())
        try:
            transporte = self._transporte([[]])
            self.assertEqual(self._canal(transporte, prazo=5.0).ask_text("escreva"), "")
            self.assertEqual(transporte.chamadas, [],
                             "sem o lease nada deveria ter sido enviado")
        finally:
            lease.release()


class AskDecisionCardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pr-card-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sem_miniapp_chamada_identica(self):
        ponte = PontoFalso(escolha=tg.EXECUTE)
        canal = tg.PlanDecisionChannel(ponte)
        from unittest import mock
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="chat"):
            r = canal.ask_decision("p", context={"revision_hash": "h", "round": 1})
        self.assertEqual(r.kind, tg.EXECUTE)
        self.assertEqual(list(ponte.perguntas[0].keys()), ["prompt", "options"])

    def test_com_miniapp_posta_card_e_feedback_vem_do_card(self):
        from suite_core.miniapp import decision_inbox as inbox
        from unittest import mock

        class PonteInbox(PontoFalso):
            def ask(self, prompt, options, *, extra_rows=(), inbox_token=""):
                self.perguntas.append({"prompt": prompt, "options": list(options),
                                       "extra_rows": list(extra_rows), "inbox_token": inbox_token})
                inbox.answer(inbox_token, {"value": tg.MODIFY, "feedback": "mude y"}, "42")
                self._last_inbox_answer = inbox.take(inbox_token)
                return tg.MODIFY
        ponte = PonteInbox()
        canal = tg.PlanDecisionChannel(ponte)
        with mock.patch("suite_core.miniapp.flags.surface_for", return_value="miniapp"), \
                mock.patch("suite_core.miniapp.deeplink.web_app_row",
                           return_value=[{"text": "📱", "web_app": {"url": "https://x/"}}]):
            r = canal.ask_decision("p", context={"revision_hash": "h", "round": 1,
                                                 "goal_hint": "", "plan_file_path": ""})
        self.assertEqual((r.kind, r.feedback), (tg.MODIFY, "mude y"))
        self.assertTrue(ponte.perguntas[0]["inbox_token"])
        self.assertEqual(len(ponte.perguntas[0]["extra_rows"]), 1)
        card = inbox.read(ponte.perguntas[0]["inbox_token"])
        self.assertEqual(card["kind"], "plan")
        self.assertEqual(card["options"], [tg.EXECUTE, tg.MODIFY])
        self.assertNotIn("plan", card["payload"], "texto do plano nao vai para o card")


class I18nTests(unittest.TestCase):
    """Rodada 4, Fase 2: `plan_review/telegram.py` era a unica superficie remota sem i18n."""

    def setUp(self):
        from suite_core import i18n
        self._i18n = i18n
        self._original = i18n.language
        i18n.language = lambda **_kw: "en"

    def tearDown(self):
        self._i18n.language = self._original

    def test_build_prompt_usa_ingles_quando_o_idioma_esta_em_ingles(self):
        texto = tg.build_prompt(goal_hint="", plan=PLANO, revision_hash="a" * 64,
                                round_number=1, plan_file_path="")
        self.assertIn("Plan awaiting your decision", texto)
        self.assertIn("Round 1", texto)

    def test_ask_decision_botoes_em_ingles(self):
        ponte = PontoFalso(escolha=tg.EXECUTE)
        tg.PlanDecisionChannel(ponte).ask_decision("pergunta")
        rotulos = [label for label, _v in ponte.perguntas[0]["options"]]
        self.assertEqual(rotulos, ["▶ Run", "✏ Modify"])

    def test_ask_decision_com_painel_botao_em_ingles(self):
        ponte = PontoFalso(escolha=tg.EXECUTE)
        tg.PlanDecisionChannel(ponte).ask_decision("pergunta", offer_panel=True)
        rotulos = [label for label, _v in ponte.perguntas[0]["options"]]
        self.assertEqual(rotulos, ["▶ Run", "✏ Modify", "🔍 Auto review"])

    def test_modify_prompt_em_ingles(self):
        chamadas = []

        class Canal(tg.PlanDecisionChannel):
            def ask_text(self, prompt, *, timeout_s=None):
                chamadas.append(prompt)
                return "x"

        Canal(PontoFalso(escolha=tg.MODIFY)).ask_decision("pergunta")
        self.assertIn("Write what should change in the plan", chamadas[0])


class DeadCodeRemovedTests(unittest.TestCase):
    def test_notify_foi_removido(self):
        # Rodada 4, Fase 5: `PlanDecisionChannel.notify()` nasceu morto no commit que criou a
        # classe (8460b2b, jul/2026) -- confirmado sem nenhum chamador em todo o projeto, 3
        # investigacoes independentes em 1 mes, decisao do dono de remover.
        self.assertFalse(hasattr(tg.PlanDecisionChannel, "notify"))


if __name__ == "__main__":
    unittest.main()
