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
import unittest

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


class StatusPayloadTests(TriggerTestCase):
    """D13 (medido 2026-08-13): o `/status` reportou uma sessao FECHADA porque o manifesto dela,
    com fases `waiting_user`, era o mais recente — enquanto a sessao viva rodava ao lado. O sinal
    de vida que o daemon alcanca e o transcript: entre execucoes abertas, vence o mais fresco."""

    def _abre_execucao(self, sessao, objetivo):
        from suite_core.run_manifest import ManifestStore
        ManifestStore().open_run(
            session_id=sessao, goal=objetivo, plan_path="p",
            phases=[{"id": "f1", "title": "t"}], planned_tests=(), acceptance=())

    def _transcript(self, sessao, mtime=None):
        from suite_core.paths import config_base_dir
        pasta = config_base_dir() / "projects" / "proj"
        pasta.mkdir(parents=True, exist_ok=True)
        caminho = pasta / f"{sessao}.jsonl"
        caminho.write_text("{}", encoding="utf-8")
        if mtime is not None:
            os.utime(caminho, (mtime, mtime))
        return caminho

    def test_prefers_the_open_run_whose_transcript_moved_last(self):
        import time as _time
        from suite_core.run_manifest import manifest_path
        agora = _time.time()
        self._abre_execucao("morta-1111", "antiga")
        self._abre_execucao("viva-2222", "atual")
        # O cenario do defeito: o manifesto da sessao MORTA e o mais recente (fases atualizadas
        # antes de fechar), entao `open_runs()[0]` a devolve — e so o transcript desmente.
        os.utime(manifest_path("morta-1111"), (agora + 30, agora + 30))
        self._transcript("morta-1111", mtime=agora - 3600)
        vivo = self._transcript("viva-2222")

        payload = self.gatilho._status_payload()
        self.assertEqual(payload.get("session_id"), "viva-2222",
                         "sessao com transcript fresco deve vencer manifesto mais recente")
        self.assertEqual(payload.get("transcript_path"), str(vivo),
                         "sem o caminho o relatorio nao data a atividade e sai 'indeterminado'")

    def test_without_any_transcript_the_old_order_still_answers(self):
        import time as _time
        from suite_core.run_manifest import manifest_path
        self._abre_execucao("so-manifesto", "unica")
        os.utime(manifest_path("so-manifesto"), None)
        payload = self.gatilho._status_payload()
        self.assertEqual(payload.get("session_id"), "so-manifesto")
        self.assertNotIn("transcript_path", payload)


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


class BotMenuTests(TriggerTestCase):
    """`setMyCommands`, verificado contra a API real.

    A referencia recebida trazia dois erros, confirmados ao vivo: a URL era
    `https://telegram.org<TOKEN>/setMyCommands` — sem `api.` e sem o prefixo `bot` antes do
    token, e nao responde JSON — e a descricao NAO exige minimo de 3 caracteres: uma de 2
    caracteres foi aceita com `ok: true`. O nome do comando, sim, e restrito: `Config` e
    `con-fig` foram recusados com `BOT_COMMAND_INVALID`, e 33 caracteres com
    `command length must not exceed 32`.
    """

    def test_only_commands_the_suite_answers_are_published(self):
        """A regra e "nada publicado sem despachante", nao uma lista literal.

        Antes este teste fixava `["config"]`, e por isso quebrou quando `/status` entrou — sem que
        nada estivesse errado. A lista de comandos cresce; o que nao pode crescer e a distancia
        entre o que o menu anuncia e o que o bot responde. Anunciar `/start` ou `/ajuda` publicaria
        comando morto, e e isso que a verificacao abaixo pega.
        """
        nomes = [n for n, _d in self.gatilho.BOT_COMMANDS]
        self.assertTrue(nomes, "o menu nao pode ficar vazio")
        self.assertEqual(len(nomes), len(set(nomes)), "comando duplicado no menu")
        despachantes = {
            "config": lambda: self.gatilho._parse_command("/config") is not None,
            "status": lambda: self.gatilho._is_status_command("/status"),
            **{nome[1:]: (lambda nome=nome: self.gatilho._is_command(nome, nome))
               for nome in self.gatilho.SESSION_COMMANDS},
        }
        for nome in nomes:
            reconhece = despachantes.get(nome)
            self.assertIsNotNone(reconhece, f"/{nome} e anunciado e nao tem despachante")
            self.assertTrue(reconhece(), f"/{nome} tem despachante que nao o reconhece")

    def test_the_payload_matches_the_documented_shape(self):
        payload = self.gatilho.command_payload("pt")
        self.assertEqual(list(payload), ["commands"])
        for entrada in payload["commands"]:
            self.assertEqual(sorted(entrada), ["command", "description"])

    def test_every_name_obeys_the_syntax_the_api_enforces(self):
        for entrada in self.gatilho.command_payload("pt")["commands"]:
            nome = entrada["command"]
            self.assertTrue(nome.islower(), nome)
            self.assertTrue(all(c.isalnum() or c == "_" for c in nome), nome)
            self.assertLessEqual(len(nome), 32, nome)
            self.assertTrue(1 <= len(entrada["description"]) <= 256, entrada)

    def test_an_invalid_name_raises_instead_of_reaching_the_api(self):
        original = self.gatilho.BOT_COMMANDS
        self.gatilho.BOT_COMMANDS = (("Config", {"pt": "maiuscula"}),)
        try:
            with self.assertRaises(ValueError):
                self.gatilho.command_payload("pt")
        finally:
            self.gatilho.BOT_COMMANDS = original

    def test_the_description_follows_the_interface_language(self):
        self.assertIn("configuracoes", self.gatilho.command_payload("pt")["commands"][0]["description"])
        self.assertIn("settings", self.gatilho.command_payload("en")["commands"][0]["description"])

    def test_registering_calls_set_my_commands(self):
        self.assertTrue(self.gatilho.register_commands(self.transporte))
        metodo, params, _t = next(c for c in self.chamadas if c[0] == "setMyCommands")
        self.assertEqual(params["commands"][0]["command"], "config")

    def test_registering_covers_every_scope_that_decides_a_private_menu(self):
        # Medido 2026-08-20: um `all_private_chats` fantasma (uso antigo do token)
        # VENCIA o default e o /config sumia do menu do dono. A suite publica nos
        # tres escopos que a Bot API resolve para um chat privado.
        self.assertTrue(self.gatilho.register_commands(self.transporte))
        escopos = [c[1].get("scope") for c in self.chamadas if c[0] == "setMyCommands"]
        tipos = {e.get("type") for e in escopos if isinstance(e, dict)}
        self.assertEqual(tipos, {"default", "all_private_chats", "chat"})
        chat = next(e for e in escopos if isinstance(e, dict) and e.get("type") == "chat")
        self.assertEqual(str(chat.get("chat_id")),
                         os.environ["GATEKEEPER_REMOTE_CHAT_ID"])
        # Toda publicacao leva o MESMO menu (config primeiro).
        for _m, params, _t in (c for c in self.chamadas if c[0] == "setMyCommands"):
            self.assertEqual(params["commands"][0]["command"], "config")

    def test_registering_does_nothing_when_remote_is_disabled(self):
        os.environ["GATEKEEPER_REMOTE"] = ""
        self.assertFalse(self.gatilho.register_commands(self.transporte))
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
