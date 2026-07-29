"""Interface de configuração no Telegram: navegação, edição e anti-replay.

Uma única mensagem editada no lugar. Valores são escolhidos por botão, nunca digitados — isso
atende ao pedido de interface simples e tem consequência de segurança: nenhum valor chega por
texto livre, então não existe parsing de entrada do usuário neste caminho.

Os índices em `callback_data` são **globais no registry**, não relativos à tela. Um callback
antigo de outra tela apontaria para uma configuração diferente se fossem relativos.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from governor.tests.base import GovernorTestCase

ORIGINAL = {
    "env": {"GATEKEEPER_TIMEOUT": "180"},
    "hooks": {"PreToolUse": []},
    "permissions": {"allow": []},
}


class ConfigUITestCase(GovernorTestCase):
    def setUp(self):
        super().setUp()
        from suite_core import config_registry as reg
        self.reg = reg
        self.cfgdir = Path(os.environ["CLAUDE_CONFIG_DIR"])
        self.cfgdir.mkdir(parents=True, exist_ok=True)
        (self.cfgdir / "settings.json").write_text(json.dumps(ORIGINAL), encoding="utf-8")
        # O `env` do settings.json real e injetado no processo pelo Claude Code, entao chaves
        # como GATEKEEPER_BACKEND_CHAIN chegam aqui exportadas. Sem limpar, a UI corretamente
        # informaria "fixado por variavel de ambiente" e os casos leriam a maquina do
        # desenvolvedor em vez do cenario montado.
        self.restaurar = {chave: os.environ.pop(chave)
                          for chave in list(os.environ)
                          if chave in self.reg.SETTINGS}
        self.enviadas = []
        self.editadas = []
        self.respostas = []

        def transporte(metodo, params, timeout=20.0):
            if metodo == "sendMessage":
                self.enviadas.append(params)
                return {"ok": True, "result": {"message_id": 900 + len(self.enviadas)}}
            if metodo == "editMessageText":
                self.editadas.append(params)
                return {"ok": True}
            if metodo == "answerCallbackQuery":
                self.respostas.append(params)
                return {"ok": True}
            return {"ok": True}

        self.transporte = transporte
        from governor import config_ui
        self.ui = config_ui
        self.sessao = config_ui.ConfigSession(chat_id="42", transport=transporte)

    def tearDown(self):
        os.environ.update(self.restaurar)
        super().tearDown()

    # ── helpers ──────────────────────────────────────────────────────────────
    def _ultima(self):
        return self.editadas[-1] if self.editadas else self.enviadas[-1]

    def _botoes(self):
        kb = self._ultima().get("reply_markup", {}).get("inline_keyboard", [])
        return [b for linha in kb for b in linha]

    def _dados(self):
        return [b["callback_data"] for b in self._botoes()]

    def _texto(self):
        return self._ultima().get("text", "")

    def _clicar(self, dado, chat="42"):
        return self.sessao.handle_callback(
            {"id": "cq", "from": {"id": chat}, "data": dado,
             "message": {"message_id": 901, "text": "x"}})

    def _idx(self, key):
        return self.ui.index_of(key)


class NavigationTests(ConfigUITestCase):
    def test_the_menu_opens_with_the_categories(self):
        self.sessao.open()
        self.assertEqual(len(self.enviadas), 1, "abre com UMA mensagem")
        texto = self._texto()
        self.assertIn("Configuração", texto)
        for categoria in self.reg.categories():
            self.assertIn(categoria, texto.lower() + " ".join(b["text"].lower()
                                                              for b in self._botoes()))

    def test_navigating_edits_the_same_message_instead_of_sending_another(self):
        self.sessao.open()
        self._clicar(self._dados()[0])
        self.assertEqual(len(self.enviadas), 1, "nenhuma mensagem nova")
        self.assertGreaterEqual(len(self.editadas), 1, "a original foi reescrita")

    def test_a_category_view_shows_a_breadcrumb_and_a_way_back(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:cat:0")
        self.assertIn("›", self._texto(), "breadcrumb")
        self.assertTrue(any(d.endswith(":home") for d in self._dados()), "botao de voltar")
        self.assertTrue(any(d.endswith(":close") for d in self._dados()), "botao de fechar")

    def test_a_long_category_is_paginated(self):
        maior = max(self.reg.categories(), key=lambda c: len(self.reg.by_category(c)))
        self.assertGreater(len(self.reg.by_category(maior)), self.ui.PAGE_SIZE)
        indice = self.reg.categories().index(maior)
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}") if self.sessao.nonce else None
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        self.assertIn("(1/", self._texto(), "indicador de pagina")
        self.assertTrue(any(":page:" in d for d in self._dados()))

    def test_every_view_shows_value_default_and_source(self):
        self.sessao.open()
        indice = self.reg.categories().index("guardiao")
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        texto = self._texto()
        self.assertIn("180", texto, "valor atual")
        self.assertIn("padrão", texto.lower())

    def test_search_narrows_the_list(self):
        self.sessao.open(query="heartbeat")
        texto = self._texto()
        self.assertIn("heartbeat", texto.lower())
        self.assertNotIn("GATEKEEPER_BACKEND_CHAIN", texto)


class EditTests(ConfigUITestCase):
    def test_a_boolean_toggles_in_one_tap(self):
        from suite_core.notifications import NotificationPreferenceStore
        self.sessao.open()
        antes = NotificationPreferenceStore().load().heartbeat
        self._clicar(f"c:{self.sessao.nonce}:tog:{self._idx('GATEKEEPER_NOTIFY_HEARTBEAT')}")
        self.assertNotEqual(NotificationPreferenceStore().load().heartbeat, antes)
        self.assertIn("aplicado", self._texto().lower())

    def test_an_enum_offers_its_choices_as_buttons_with_the_current_one_marked(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_AUTO_FLOOR')}")
        rotulos = [b["text"] for b in self._botoes()]
        for escolha in ("strict", "balanced", "open"):
            self.assertTrue(any(escolha in r for r in rotulos), escolha)
        self.assertTrue(any("●" in r for r in rotulos), "o valor atual precisa estar marcado")

    def test_a_duration_offers_a_ladder_so_nothing_is_typed(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_TIMEOUT')}")
        rotulos = " ".join(b["text"] for b in self._botoes())
        for valor in self.reg.SETTINGS["GATEKEEPER_TIMEOUT"].ladder:
            self.assertIn(valor, rotulos, valor)

    def test_choosing_a_value_persists_it(self):
        self.sessao.open()
        idx = self._idx("GATEKEEPER_TIMEOUT")
        self._clicar(f"c:{self.sessao.nonce}:key:{idx}")
        self._clicar(f"c:{self.sessao.nonce}:set:{idx}:240")
        lido = json.loads((self.cfgdir / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(lido["env"]["GATEKEEPER_TIMEOUT"], "240")
        self.assertIn("aplicado", self._texto().lower())

    def test_a_critical_change_needs_a_second_tap(self):
        self.sessao.open()
        idx = self._idx("GATEKEEPER_AUTO_FLOOR")
        self._clicar(f"c:{self.sessao.nonce}:set:{idx}:open")
        # Nada gravado ainda: a primeira toque so pede confirmacao.
        self.assertIn("confirm", self._texto().lower())
        self.assertTrue(any(":yes:" in d for d in self._dados()))
        self.assertEqual(self.reg.effective("GATEKEEPER_AUTO_FLOOR")[0], "strict")
        self._clicar(f"c:{self.sessao.nonce}:yes:{idx}:open")
        self.assertEqual(self.reg.effective("GATEKEEPER_AUTO_FLOOR")[0], "open")

    def test_a_read_only_key_offers_no_value_buttons(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_BACKEND_CHAIN')}")
        self.assertFalse(any(":set:" in d for d in self._dados()),
                         "somente leitura nao pode oferecer botao de valor")
        self.assertIn("somente leitura", self._texto().lower())

    def test_a_forged_callback_for_a_read_only_key_is_refused(self):
        self.sessao.open()
        antes = (self.cfgdir / "settings.json").read_bytes()
        self._clicar(f"c:{self.sessao.nonce}:set:{self._idx('GATEKEEPER_REMOTE_TOKEN')}:x")
        self.assertEqual((self.cfgdir / "settings.json").read_bytes(), antes)
        self.assertIn("nao e editavel", " ".join(str(r) for r in self.respostas).lower()
                      + self._texto().lower())

    def test_an_out_of_range_value_produces_an_actionable_error(self):
        self.sessao.open()
        idx = self._idx("GATEKEEPER_TIMEOUT")
        self._clicar(f"c:{self.sessao.nonce}:set:{idx}:5")
        texto = self._texto()
        self.assertIn("30", texto, "o erro precisa citar a faixa")
        self.assertEqual(self.reg.effective("GATEKEEPER_TIMEOUT")[0], "180")

    def test_a_restart_needing_key_says_so_and_offers_the_button(self):
        self.sessao.open()
        idx = self._idx("GOVERNOR_MONITORING_INTERVAL_MS")
        self._clicar(f"c:{self.sessao.nonce}:set:{idx}:60000")
        self.assertIn("reinici", self._texto().lower())
        self.assertTrue(any(":restart" in d for d in self._dados()))

    def test_a_shadowed_key_warns_and_offers_no_button(self):
        os.environ["GATEKEEPER_TIMEOUT"] = "999"
        try:
            self.sessao.open()
            self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_TIMEOUT')}")
            self.assertIn("ambiente", self._texto().lower())
            self.assertFalse(any(":set:" in d for d in self._dados()),
                             "nao oferecer botao que nao muda nada")
        finally:
            os.environ.pop("GATEKEEPER_TIMEOUT", None)

    def test_a_secret_is_shown_masked_and_never_whole(self):
        from suite_core.secrets import SecretStore
        SecretStore().write({"GATEKEEPER_REMOTE_TOKEN": "8878757267:AAGJsegredointeiro"})
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_REMOTE_TOKEN')}")
        texto = self._texto()
        self.assertNotIn("AAGJsegredointeiro", texto)
        self.assertNotIn("segredointeiro", texto)
        self.assertIn("…", texto)


class HistoryTests(ConfigUITestCase):
    def test_recent_changes_are_listed_and_can_be_undone(self):
        self.sessao.open()
        idx = self._idx("GATEKEEPER_TIMEOUT")
        self._clicar(f"c:{self.sessao.nonce}:set:{idx}:240")
        self._clicar(f"c:{self.sessao.nonce}:recent")
        self.assertIn("GATEKEEPER_TIMEOUT", self._texto())
        self.assertTrue(any(":undo:" in d for d in self._dados()))
        self._clicar(f"c:{self.sessao.nonce}:undo:0")
        self.assertEqual(self.reg.effective("GATEKEEPER_TIMEOUT")[0], "180")


class SecurityTests(ConfigUITestCase):
    def test_an_unauthorized_chat_gets_nothing(self):
        self.sessao.open()
        antes = len(self.editadas)
        self._clicar(f"c:{self.sessao.nonce}:cat:0", chat="999")
        self.assertEqual(len(self.editadas), antes, "nao pode nem redesenhar a tela")

    def test_a_callback_with_a_stale_nonce_is_refused(self):
        self.sessao.open()
        antes = len(self.editadas)
        self._clicar("c:deadbeef:cat:0")
        self.assertEqual(len(self.editadas), antes)
        self.assertTrue(any("expir" in str(r.get("text", "")).lower() for r in self.respostas))

    def test_a_callback_after_close_is_refused(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:close")
        antes = len(self.editadas)
        self._clicar(f"c:{self.sessao.nonce}:cat:0")
        self.assertEqual(len(self.editadas), antes)

    def test_every_callback_is_answered_so_the_button_stops_spinning(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:cat:0")
        self.assertTrue(self.respostas, "answerCallbackQuery e obrigatorio")

    def test_callback_data_fits_the_64_byte_budget(self):
        self.sessao.open()
        for categoria in range(len(self.reg.categories())):
            self._clicar(f"c:{self.sessao.nonce}:cat:{categoria}")
            for dado in self._dados():
                self.assertLessEqual(len(dado.encode("utf-8")), 64, dado)

    def test_an_index_outside_the_registry_is_refused(self):
        self.sessao.open()
        antes = (self.cfgdir / "settings.json").read_bytes()
        self._clicar(f"c:{self.sessao.nonce}:set:99999:1")
        self.assertEqual((self.cfgdir / "settings.json").read_bytes(), antes)


if __name__ == "__main__":
    unittest.main()
