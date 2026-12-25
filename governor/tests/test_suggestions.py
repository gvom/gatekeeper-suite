"""Sugestões fora do escopo: você decide, o verificador não.

Duas regras dão forma ao arquivo:

  * nada é executado sem autorização explícita. Aprovar é o único caminho que marca
    `authorised`, e uma tentativa de agir sobre item não aprovado é recusada;
  * uma negativa sua é definitiva. Recusar e depois a mesma sugestão reaparecer seria ignorar a
    decisão — o manifesto já guarda isso, e a tela não tem como contornar.

O transporte é falso em todos os testes. Nenhum toca rede.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from governor import suggestion_ui as su  # noqa: E402
from suite_core import run_manifest as rm  # noqa: E402

CHAT = "42"


class Telegram:
    """Transporte falso: guarda as chamadas e devolve o que o Telegram devolveria."""

    def __init__(self):
        self.chamadas = []
        self.proximo_id = 500

    def __call__(self, metodo, params, timeout):
        self.chamadas.append((metodo, params))
        if metodo == "sendMessage":
            self.proximo_id += 1
            return {"ok": True, "result": {"message_id": self.proximo_id}}
        return {"ok": True, "result": True}

    def ultimo(self, metodo):
        return next((p for m, p in reversed(self.chamadas) if m == metodo), None)

    def textos(self):
        return [p.get("text", "") for m, p in self.chamadas if m in ("sendMessage", "editMessageText")]

    def botoes(self):
        params = next((p for m, p in reversed(self.chamadas)
                       if m in ("sendMessage", "editMessageText")), {})
        teclado = (params.get("reply_markup") or {}).get("inline_keyboard") or []
        return [b for linha in teclado for b in linha]

    def dado(self, trecho):
        """`callback_data` do primeiro botão cujo rótulo contém o trecho."""
        return next((b["callback_data"] for b in self.botoes() if trecho in b.get("text", "")),
                    None)


class SuggestionTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sug-"))
        self.anterior = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)
        # Default do produto virou en (2026-08-20); os asserts sao literais pt.
        self._lang_anterior = os.environ.get("GATEKEEPER_UI_LANGUAGE")
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"
        self.addCleanup(lambda: (os.environ.update(
            {"GATEKEEPER_UI_LANGUAGE": self._lang_anterior})
            if self._lang_anterior else
            os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)))
        # Executar entrega a sugestão à sessão: aqui ela está aberta e o inbox só anota.
        self.entregas = []
        for alvo, nome, falso in (
                ("suite_core.session_registry", "find", lambda sid: mock.Mock(status="idle")),
                ("suite_core.session_inbox", "post", lambda *a: self.entregas.append(a))):
            troca = mock.patch(f"{alvo}.{nome}", side_effect=falso)
            troca.start()
            self.addCleanup(troca.stop)
        self.tg = Telegram()
        self.store = rm.ManifestStore()
        self.store.open_run(session_id="s1", goal="entregar a coisa", plan_path="/p/plan.md",
                            phases=[{"id": "f1", "title": "fase 1"}], planned_tests=[],
                            acceptance=[])
        self.store.record_phase("s1", "f1", "done")

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.anterior
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _sugere(self, *titulos, group="limpeza"):
        for titulo in titulos:
            self.store.add_suggestion("s1", title=titulo, why=f"porque {titulo}",
                                      impact="baixo", risk="nenhum", priority="media",
                                      effort="15min", group=group)

    def _sessao(self):
        return su.SuggestionSession(chat_id=CHAT, transport=self.tg)

    def _publica(self):
        sessao = self._sessao()
        sessao.publish(self.store.load("s1"))
        return sessao

    def _clique(self, dado, sessao=None, remetente=CHAT):
        (sessao or self._sessao()).handle_callback(
            {"id": "cb1", "from": {"id": remetente}, "data": dado})

    def _sug(self, indice=0):
        return self.store.load("s1").suggestions[indice]


class PublishTests(SuggestionTestCase):
    def test_a_run_with_no_suggestion_publishes_nothing(self):
        self.assertFalse(self._sessao().publish(self.store.load("s1")))
        self.assertEqual(self.tg.chamadas, [])

    def test_the_message_explains_each_suggestion(self):
        self._sugere("trocar X")
        self._publica()
        texto = self.tg.textos()[0]
        for esperado in ("trocar X", "porque trocar X", "baixo", "15min"):
            self.assertIn(esperado, texto)

    def test_related_suggestions_are_grouped(self):
        self._sugere("trocar X", "trocar Y", group="limpeza")
        self._sugere("medir Z", group="observabilidade")
        texto = self.tg.textos()[0] if self._publica() else ""
        self.assertIn("limpeza", texto)
        self.assertIn("observabilidade", texto)

    def test_the_message_ties_itself_to_the_run_that_found_them(self):
        self._sugere("trocar X")
        self._publica()
        self.assertIn("entregar a coisa", self.tg.textos()[0])

    def test_every_action_the_owner_needs_is_offered(self):
        self._sugere("trocar X")
        self._publica()
        rotulos = " ".join(b.get("text", "") for b in self.tg.botoes())
        for acao in ("Executar", "Adiar", "Rejeitar", "Detalhar", "Encerrar"):
            self.assertIn(acao, rotulos)

    def test_an_already_decided_suggestion_is_not_offered_again(self):
        self._sugere("trocar X", "trocar Y")
        identificador = self._sug(0).id
        self.store.decide_suggestion("s1", identificador, "rejected", chat_id=CHAT)
        self._publica()
        texto = self.tg.textos()[0]
        self.assertIn("trocar Y", texto)
        self.assertNotIn("trocar X", texto, "reoferecer o que voce recusou ignoraria a negativa")

    def test_the_same_pending_set_is_not_republished(self):
        self._sugere("trocar X")
        self._publica()
        enviadas = len([m for m, _ in self.tg.chamadas if m == "sendMessage"])
        self._publica()
        self.assertEqual(len([m for m, _ in self.tg.chamadas if m == "sendMessage"]), enviadas,
                         "o Stop dispara a cada turno; republicar seria spam")

    def test_a_new_suggestion_publishes_again(self):
        self._sugere("trocar X")
        self._publica()
        self._sugere("descobri outra coisa")
        self._publica()
        self.assertEqual(len([m for m, _ in self.tg.chamadas if m == "sendMessage"]), 2)


class DecisionTests(SuggestionTestCase):
    def test_approving_authorises_exactly_one_suggestion(self):
        self._sugere("trocar X", "trocar Y")
        sessao = self._publica()
        self._clique(self.tg.dado("Executar"), sessao)
        estados = {s.title: (s.status, s.authorised) for s in self.store.load("s1").suggestions}
        self.assertEqual(estados["trocar X"], ("approved", True))
        self.assertEqual(estados["trocar Y"], ("pending", False))

    def test_the_decision_records_who_made_it(self):
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(self.tg.dado("Executar"), sessao)
        self.assertEqual(self._sug().decided_by, CHAT)

    def test_rejecting_is_remembered_and_never_authorises(self):
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(self.tg.dado("Rejeitar"), sessao)
        self.assertEqual(self._sug().status, "rejected")
        self.assertFalse(self._sug().authorised)

    def test_deferring_keeps_it_undecided_without_authorising(self):
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(self.tg.dado("Adiar"), sessao)
        self.assertEqual(self._sug().status, "deferred")
        self.assertFalse(self._sug().authorised)

    def test_selecting_and_running_the_batch_approves_only_what_was_ticked(self):
        self._sugere("trocar X", "trocar Y", "trocar Z")
        sessao = self._publica()
        self._clique(f"s:{sessao.nonce}:pick:{self._sug(0).id}", sessao)
        self._clique(f"s:{sessao.nonce}:pick:{self._sug(2).id}", sessao)
        self._clique(f"s:{sessao.nonce}:okall", sessao)
        aprovados = {s.title for s in self.store.load("s1").suggestions
                     if s.status == "approved"}
        self.assertEqual(aprovados, {"trocar X", "trocar Z"})

    def test_a_ticked_item_shows_it_is_ticked(self):
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(f"s:{sessao.nonce}:pick:{self._sug(0).id}", sessao)
        self.assertTrue(any("☑" in b.get("text", "") for b in self.tg.botoes()))

    def test_closing_decides_nothing(self):
        # Encerrar a tela nao e recusar: a sugestao continua aguardando a sua decisao.
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(f"s:{sessao.nonce}:close", sessao)
        self.assertEqual(self._sug().status, "pending")

    def test_the_detail_view_shows_the_reasoning(self):
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(self.tg.dado("Detalhar"), sessao)
        texto = self.tg.textos()[-1]
        self.assertIn("porque trocar X", texto)
        self.assertIn("nenhum", texto)


class AuthorisationTests(SuggestionTestCase):
    def test_a_callback_from_another_chat_gets_no_answer_at_all(self):
        self._sugere("trocar X")
        sessao = self._publica()
        antes = len(self.tg.chamadas)
        self._clique(self.tg.dado("Executar"), sessao, remetente="999")
        self.assertEqual(len(self.tg.chamadas), antes,
                         "um remetente nao autorizado nao recebe sinal de que a tela existe")
        self.assertEqual(self._sug().status, "pending")

    def test_a_callback_from_an_earlier_screen_is_refused(self):
        # Cenario 24: clique tardio numa mensagem de outra execucao.
        self._sugere("trocar X")
        sessao = self._publica()
        antigo = f"s:{sessao.nonce}:ok:{self._sug(0).id}"
        self._sugere("descobri outra coisa")
        self._publica()                       # nonce novo invalida a tela anterior
        self._clique(antigo)
        self.assertEqual(self._sug().status, "pending")
        self.assertIn("expirada", str(self.tg.ultimo("answerCallbackQuery")))

    def test_two_runs_keep_their_own_buttons(self):
        self._sugere("trocar X")
        primeira = self._publica()
        clique = f"s:{primeira.nonce}:ok:{self._sug(0).id}"
        self.store.open_run(session_id="s2", goal="outra", plan_path="/o.md",
                            phases=[{"id": "g1", "title": "g1"}], planned_tests=[], acceptance=[])
        self.store.add_suggestion("s2", title="sugestao alheia", why="w")
        primeira.publish(self.store.load("s2"))
        self._clique(clique)
        self.assertEqual(self._sug().status, "approved")
        self.assertEqual(self.store.load("s2").suggestions[0].status, "pending")

    def test_acting_on_an_index_that_does_not_exist_is_refused(self):
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(f"s:{sessao.nonce}:ok:99", sessao)
        self.assertEqual(self._sug().status, "pending")

    def test_the_screen_cannot_authorise_a_suggestion_of_another_run(self):
        # Cenario 25: o dado do callback nao carrega a execucao, e a tela age apenas sobre a
        # execucao que ela publicou. Um manifesto diferente nao e alcancavel por este teclado.
        self._sugere("trocar X")
        sessao = self._publica()
        self.store.open_run(session_id="s2", goal="outra execucao", plan_path="/o.md",
                            phases=[{"id": "g1", "title": "g1"}], planned_tests=[],
                            acceptance=[])
        self.store.add_suggestion("s2", title="sugestao alheia", why="w")
        self._clique(self.tg.dado("Executar"), sessao)
        self.assertEqual(self.store.load("s2").suggestions[0].status, "pending")
        self.assertEqual(self.store.load("s1").suggestions[0].status, "approved")

    def test_every_callback_is_answered_so_the_button_stops_spinning(self):
        self._sugere("trocar X")
        sessao = self._publica()
        self._clique(self.tg.dado("Executar"), sessao)
        self.assertIsNotNone(self.tg.ultimo("answerCallbackQuery"))


class SurvivalTests(SuggestionTestCase):
    def test_the_screen_survives_a_daemon_restart(self):
        self._sugere("trocar X")
        sessao = self._publica()
        dado = self.tg.dado("Executar")
        self._clique(dado, su.SuggestionSession(chat_id=CHAT, transport=self.tg))
        self.assertEqual(self._sug().status, "approved")

    def test_an_expired_screen_refuses_instead_of_acting(self):
        self._sugere("trocar X")
        sessao = self._publica()
        dado = self.tg.dado("Executar")
        futuro = time.time() + su.SESSION_TTL + 60
        velha = su.SuggestionSession(chat_id=CHAT, transport=self.tg, clock=lambda: futuro)
        velha.handle_callback({"id": "c", "from": {"id": CHAT}, "data": dado})
        self.assertEqual(self._sug().status, "pending")

    def test_a_transport_failure_on_publish_does_not_claim_the_notice(self):
        # Sem isso um envio perdido calaria as sugestoes para sempre.
        self._sugere("trocar X")

        def morre(*_a, **_k):
            raise OSError("rede caiu")

        su.SuggestionSession(chat_id=CHAT, transport=morre).publish(self.store.load("s1"))
        self._publica()
        self.assertEqual(len([m for m, _ in self.tg.chamadas if m == "sendMessage"]), 1)

    def test_the_message_stays_within_the_telegram_limit(self):
        self._sugere(*[f"sugestao numero {i} com um titulo bem longo para inflar" * 3
                       for i in range(60)])
        self._publica()
        self.assertLessEqual(len(self.tg.textos()[0]), 4096)

    def test_the_keyboard_stays_within_the_callback_data_budget(self):
        self._sugere(*[f"sugestao {i}" for i in range(40)])
        self._publica()
        for botao in self.tg.botoes():
            self.assertLessEqual(len(botao["callback_data"].encode("utf-8")), 64)


class IntegrationTests(SuggestionTestCase):
    """O verificador publica, e o polling do daemon entrega o clique."""

    def test_the_verifier_publishes_when_it_closes_with_pending_suggestions(self):
        import stop_verifier as sv
        from suite_core import completion_check as cc
        self._sugere("trocar X")
        publicados = []
        resultado = sv.run({"session_id": "s1", "cwd": str(self.tmp)},
                           collector=lambda **_: cc.Evidence(),
                           notifier=lambda *a, **k: True,
                           publisher=lambda m: publicados.append(m) or True)
        self.assertEqual(resultado.verdict.state, cc.COMPLETED_PENDING_SUGGESTIONS)
        self.assertEqual(len(publicados), 1)

    def test_a_run_without_suggestions_publishes_nothing(self):
        import stop_verifier as sv
        from suite_core import completion_check as cc
        publicados = []
        sv.run({"session_id": "s1", "cwd": str(self.tmp)},
               collector=lambda **_: cc.Evidence(), notifier=lambda *a, **k: True,
               publisher=lambda m: publicados.append(m) or True)
        self.assertEqual(publicados, [])

    def test_a_publisher_that_raises_does_not_break_the_turn(self):
        import stop_verifier as sv
        from suite_core import completion_check as cc

        def explode(_m):
            raise RuntimeError("telegram caiu")

        self._sugere("trocar X")
        resultado = sv.run({"session_id": "s1", "cwd": str(self.tmp)},
                           collector=lambda **_: cc.Evidence(),
                           notifier=lambda *a, **k: True, publisher=explode)
        self.assertEqual(resultado.verdict.state, cc.COMPLETED_PENDING_SUGGESTIONS)

    def test_the_poll_loop_routes_a_suggestion_callback(self):
        from governor import config_trigger
        self._sugere("trocar X")
        sessao = self._publica()
        dado = self.tg.dado("Executar")
        os.environ["GATEKEEPER_REMOTE"] = "telegram"
        os.environ["GATEKEEPER_REMOTE_CHAT_ID"] = CHAT
        try:
            atendeu = config_trigger._handle(
                {"callback_query": {"id": "c", "from": {"id": CHAT}, "data": dado}}, self.tg)
        finally:
            os.environ.pop("GATEKEEPER_REMOTE", None)
            os.environ.pop("GATEKEEPER_REMOTE_CHAT_ID", None)
        self.assertTrue(atendeu)
        self.assertEqual(self._sug().status, "approved")

    def test_a_config_callback_is_not_routed_to_the_suggestion_screen(self):
        from governor import config_trigger
        self._sugere("trocar X")
        self._publica()
        os.environ["GATEKEEPER_REMOTE_CHAT_ID"] = CHAT
        try:
            config_trigger._handle(
                {"callback_query": {"id": "c", "from": {"id": CHAT}, "data": "c:abcd:home"}},
                self.tg)
        finally:
            os.environ.pop("GATEKEEPER_REMOTE_CHAT_ID", None)
        self.assertEqual(self._sug().status, "pending")


if __name__ == "__main__":
    unittest.main()
