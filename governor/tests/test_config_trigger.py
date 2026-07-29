"""Gatilho `/config` no daemon: só o dono, só dois comandos, sem long-poll.

Hoje o bot processa apenas `callback_query`; `allowed_updates` está restrito a isso em todos os
pontos. Ler `message` é superfície nova, e as três defesas são: autorização por `from.id`,
reconhecimento de apenas dois comandos, e silêncio para qualquer outra coisa — para o bot não
virar um alvo conversável.

O lease `telegram-poll` é único e compartilhado com o pedido de permissão. Um long-poll aqui
roubaria a vez de uma aprovação que você está esperando, então este caminho usa `timeout=0` e
solta o lease imediatamente.
"""
from __future__ import annotations

import os

from governor.tests.base import GovernorTestCase


class TriggerTestCase(GovernorTestCase):
    def setUp(self):
        super().setUp()
        os.environ["GATEKEEPER_REMOTE"] = "telegram"
        os.environ["GATEKEEPER_REMOTE_CHAT_ID"] = "42"
        os.environ["GATEKEEPER_REMOTE_TOKEN"] = "fake"
        self.chamadas = []
        self.updates = []

        def transporte(metodo, params, timeout=20.0):
            self.chamadas.append((metodo, dict(params), timeout))
            if metodo == "getUpdates":
                lote, self.updates = self.updates, []
                return {"ok": True, "result": lote}
            if metodo == "sendMessage":
                return {"ok": True, "result": {"message_id": 700}}
            return {"ok": True}

        self.transporte = transporte
        from governor import config_trigger
        self.gatilho = config_trigger

    def tearDown(self):
        for chave in ("GATEKEEPER_REMOTE", "GATEKEEPER_REMOTE_CHAT_ID",
                      "GATEKEEPER_REMOTE_TOKEN"):
            os.environ.pop(chave, None)
        super().tearDown()

    def _mensagem(self, texto, chat="42", update_id=10):
        return {"update_id": update_id,
                "message": {"message_id": 5, "from": {"id": chat}, "text": texto}}

    def _metodos(self):
        return [m for m, _p, _t in self.chamadas]


class PollingTests(TriggerTestCase):
    def test_the_poll_never_blocks_so_it_cannot_starve_a_permission_request(self):
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        chamada = next(c for c in self.chamadas if c[0] == "getUpdates")
        self.assertEqual(chamada[1].get("timeout"), 0,
                         "long-poll aqui roubaria a vez de uma aprovacao")
        self.assertIn("message", chamada[1].get("allowed_updates", []))

    def test_a_busy_poll_lease_makes_it_skip_the_cycle_entirely(self):
        from suite_core.locks import FileLease
        from suite_core.paths import suite_dir
        lease = FileLease("telegram-poll", directory=suite_dir(), stale_after=30.0)
        self.assertTrue(lease.acquire())
        try:
            self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
            self.assertEqual(self.chamadas, [], "nem tentar falar com a API")
        finally:
            lease.release()

    def test_the_lease_is_released_so_the_next_permission_can_poll(self):
        from suite_core.locks import FileLease
        from suite_core.paths import suite_dir
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        lease = FileLease("telegram-poll", directory=suite_dir(), stale_after=30.0)
        self.assertTrue(lease.acquire(), "o lease ficou preso")
        lease.release()

    def test_it_does_nothing_when_remote_is_disabled(self):
        os.environ["GATEKEEPER_REMOTE"] = ""
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        self.assertEqual(self.chamadas, [])


class AuthorizationTests(TriggerTestCase):
    def test_config_from_the_owner_opens_the_screen(self):
        self.updates = [self._mensagem("/config")]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        self.assertIn("sendMessage", self._metodos())

    def test_config_from_anyone_else_is_ignored_without_a_reply(self):
        self.updates = [self._mensagem("/config", chat="999")]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        self.assertNotIn("sendMessage", self._metodos(),
                         "responder confirmaria a existencia do bot ao remetente")

    def test_any_other_text_is_ignored_silently(self):
        for texto in ("oi", "/start", "/help", "config", "/configx", ""):
            self.chamadas.clear()
            self.updates = [self._mensagem(texto)]
            self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
            self.assertNotIn("sendMessage", self._metodos(),
                             f"{texto!r} nao pode abrir nada")

    def test_config_with_a_search_term_is_accepted(self):
        self.updates = [self._mensagem("/config heartbeat")]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        enviada = next(p for m, p, _t in self.chamadas if m == "sendMessage")
        self.assertIn("heartbeat", enviada["text"].lower())


class WatermarkTests(TriggerTestCase):
    def test_the_same_update_is_never_processed_twice(self):
        self.updates = [self._mensagem("/config", update_id=77)]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        primeiro = self._metodos().count("sendMessage")
        self.chamadas.clear()
        self.updates = [self._mensagem("/config", update_id=77)]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        self.assertEqual(primeiro, 1)
        self.assertNotIn("sendMessage", self._metodos(),
                         "um /config reprocessado abriria duas telas")

    def test_the_offset_advances_so_the_queue_is_consumed(self):
        self.updates = [self._mensagem("/config", update_id=77)]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        self.chamadas.clear()
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        chamada = next(c for c in self.chamadas if c[0] == "getUpdates")
        self.assertEqual(chamada[1].get("offset"), 78)

    def test_a_callback_update_is_routed_to_the_open_screen(self):
        self.updates = [self._mensagem("/config", update_id=80)]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        self.chamadas.clear()
        from governor import config_ui
        sessao = config_ui.ConfigSession(chat_id="42", transport=self.transporte)
        self.updates = [{"update_id": 81, "callback_query": {
            "id": "cq", "from": {"id": "42"},
            "data": f"c:{sessao.nonce}:recent",
            "message": {"message_id": 700, "text": "x"}}}]
        self.gatilho.poll_once(config=self.cfg, transport=self.transporte)
        self.assertIn("answerCallbackQuery", self._metodos())
        self.assertIn("editMessageText", self._metodos())


if __name__ == "__main__":
    unittest.main()
