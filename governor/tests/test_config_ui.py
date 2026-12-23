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
        # O default do PRODUTO virou en (2026-08-20). Estes testes assertam os textos
        # pt da tela; o cenario fixa o idioma — o proprio default tem teste dedicado
        # (test_the_default_screen_is_english, que remove esta variavel).
        if "GATEKEEPER_UI_LANGUAGE" not in self.restaurar:
            self.addCleanup(lambda: os.environ.pop("GATEKEEPER_UI_LANGUAGE", None))
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "pt"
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
    def test_the_menu_opens_with_one_button_per_area(self):
        self.sessao.open()
        self.assertEqual(len(self.enviadas), 1, "abre com UMA mensagem")
        self.assertIn("Configuração", self._texto())
        # Um botao por linha: com dois por linha o Telegram cortava os nomes mais longos.
        teclado = self._ultima()["reply_markup"]["inline_keyboard"]
        for linha in teclado:
            self.assertEqual(len(linha), 1, f"linha com {len(linha)} botoes: {linha}")
        rotulos = [b["text"] for b in self._botoes()]
        self.assertEqual(len([r for r in rotulos if ":" not in r]), len(rotulos))
        # Nomes traduzidos e com icone, nao o identificador cru da categoria.
        self.assertTrue(any("Notificações" in r for r in rotulos), rotulos)
        self.assertFalse(any("notificacoes" in r for r in rotulos), rotulos)

    def test_essentials_is_the_first_button_on_home(self):
        # Plano 2026-08-20: curadoria um toque acima das 7 categorias.
        self.sessao.open()
        primeiro = self._botoes()[0]
        self.assertIn("Essenciais", primeiro["text"])
        self.assertIn(":ess", primeiro["callback_data"])

    def test_essentials_view_lists_only_curated_editable_keys(self):
        self.sessao.open()
        self._clicar(self._botoes()[0]["callback_data"])
        dados = self._dados()
        chaves, visitadas = set(), set()
        while True:
            chaves |= {self.ui.key_at(d.rsplit(":", 1)[-1]) for d in self._dados()
                       if ":key:" in d or ":tog:" in d}
            proxima = next((d for d in self._dados() if ":page:" in d and d not in visitadas), None)
            if proxima is None:
                break
            visitadas.add(proxima)
            self._clicar(proxima)
        esperadas = {s.key for s in self.reg.essentials(remote_only=True)}
        self.assertEqual(chaves, esperadas)
        # Nenhum indice de grupo mudou: o botao veio por verbo proprio, nao por _GROUPS.
        self.assertTrue(all(":grp:" not in d for d in dados))

    def test_essentials_key_detail_goes_back_to_essentials(self):
        self.sessao.open()
        self._clicar(self._botoes()[0]["callback_data"])
        alvo = next(d for d in self._dados() if ":key:" in d)
        self._clicar(alvo)
        self.assertIn("Essenciais", self._texto())  # breadcrumb da curadoria
        voltar = next(d for d in self._dados() if ":ess" in d)
        self._clicar(voltar)
        # De volta a lista essencial, nao a uma categoria.
        self.assertIn("Essenciais", self._texto())

    def test_no_counts_are_shown_on_the_home_screen(self):
        self.sessao.open()
        self.assertNotIn("chaves", self._texto())
        self.assertNotIn("editaveis", self._texto())

    def test_the_recent_and_paths_entries_are_gone(self):
        self.sessao.open()
        rotulos = " ".join(b["text"] for b in self._botoes()).lower()
        self.assertNotIn("recentes", rotulos)
        self.assertNotIn("caminhos", rotulos)
        self.assertNotIn("caminhos", self.reg.categories())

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

    def test_a_long_category_is_navigable_without_a_wall_of_buttons(self):
        """Categoria grande nao pode despejar tudo de uma vez.

        Este teste exigia o indicador de pagina, o que so fazia sentido quando a categoria era uma
        lista plana. `backends` tinha 34 chaves em cinco paginas: dava para paginar e nao dava para
        ENCONTRAR. Agora ela abre em subcategorias, e a exigencia passa a ser a que sempre importou —
        a primeira tela mostra poucos destinos, nao dezenas de chaves.
        """
        maior = max(self.reg.categories(), key=lambda c: len(self.reg.by_category(c)))
        self.assertGreater(len(self.reg.by_category(maior)), self.ui.PAGE_SIZE)
        indice = self.reg.categories().index(maior)
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        dados = self._dados()
        agrupada = any(":grp:" in d for d in dados)
        paginada = any(":page:" in d for d in dados)
        self.assertTrue(agrupada or paginada,
                        "categoria grande sem agrupamento nem paginacao")
        # Botoes de destino, fora o rodape (voltar/fechar): poucos, e nunca a categoria inteira.
        destinos = [d for d in dados if ":grp:" in d or ":key:" in d or ":tog:" in d]
        self.assertLessEqual(len(destinos), self.ui.PAGE_SIZE, destinos)

    def test_every_view_shows_value_default_and_source(self):
        """A lista de chaves mostra valor e padrao. Numa categoria subdividida ela vive dentro de um
        grupo, entao o teste navega ate a folha em vez de esperar chaves no topo."""
        self.sessao.open()
        indice = self.reg.categories().index("guardiao")
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        grupo = next((d for d in self._dados() if ":grp:" in d), None)
        if grupo:
            self._clicar(grupo)
        texto = self._texto()
        self.assertIn("padrão", texto.lower(), texto[:200])
        self.assertTrue(any(":key:" in d or ":tog:" in d for d in self._dados()),
                        "a folha tem de oferecer chaves")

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
        for escolha in ("balanced", "open"):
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
        self.assertEqual(self.reg.effective("GATEKEEPER_AUTO_FLOOR")[0], "balanced")
        self._clicar(f"c:{self.sessao.nonce}:yes:{idx}:open")
        self.assertEqual(self.reg.effective("GATEKEEPER_AUTO_FLOOR")[0], "open")

    def test_a_read_only_key_offers_no_value_buttons(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_REMOTE_CHAT_ID')}")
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
        SecretStore().write({"GATEKEEPER_REMOTE_TOKEN": "0000000000:AAGJsegredointeiro"})
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_REMOTE_TOKEN')}")
        texto = self._texto()
        self.assertNotIn("AAGJsegredointeiro", texto)
        self.assertNotIn("segredointeiro", texto)
        self.assertIn("…", texto)


class BreadcrumbTests(ConfigUITestCase):
    """O breadcrumb tem de nomear a categoria DA CHAVE, não a da tela anterior.

    Os índices de `callback_data` são globais no registry, de propósito — é o que impede um
    callback antigo de acertar outra configuração. Mas `_render_key` tirava o título de
    `_current_items()`, que reflete `self.category`, então abrir uma chave por índice sem
    passar pela categoria mostrava a área errada. E o "Voltar" herdava o mesmo erro,
    devolvendo para uma lista que não continha a chave visitada.
    """

    def test_opening_a_key_by_index_names_its_own_category(self):
        self.sessao.open()
        # Chega numa chave do Guardião sem ter passado pela categoria dele.
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_SMART_REVIEW_MAX_FILES')}")
        self.assertIn("Guardião", self._texto())
        self.assertNotIn("Interface", self._texto())

    def test_back_from_such_a_key_lands_on_the_list_that_contains_it(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_SMART_REVIEW_MAX_FILES')}")
        voltar = next(b for b in self._botoes() if "Voltar" in b["text"])
        self._clicar(voltar["callback_data"])
        self.assertIn("Guardião", self._texto())
        self.assertIn("Smart Review Max Files",
                      " ".join(b["text"] for b in self._botoes()))

    def test_navigating_normally_still_shows_the_category_it_came_from(self):
        self.sessao.open()
        indice = self.reg.categories().index("notificacoes")
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_NOTIFY_PAUSE')}")
        self.assertIn("Notificações", self._texto())

    def test_a_search_result_keeps_the_search_breadcrumb(self):
        # Vindo da busca, a categoria da chave nao e onde o usuario esta: ele esta na busca.
        self.sessao.open(query="heartbeat")
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_NOTIFY_HEARTBEAT')}")
        self.assertIn("heartbeat", self._texto().lower())

    def test_back_from_a_detail_actually_returns_to_the_list(self):
        """O rodapé despachava `cat` sem índice; `argumentos[0]` levantava IndexError, o
        `except` genérico engolia, e o botão Voltar do detalhe não fazia nada."""
        self.sessao.open()
        for indice, categoria in enumerate(self.reg.categories()):
            self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
            # Categoria subdividida abre em grupos: desce ate a folha antes de procurar chave.
            # Sem isto o `next` levantava `StopIteration` — a tela tinha botao de grupo, nao de
            # chave, e o teste concluia que o Voltar estava quebrado.
            for _ in range(4):
                grupo = next((b for b in self._botoes()
                              if ":grp:" in b["callback_data"]
                              and not b["callback_data"].endswith(":grp:")), None)
                if grupo is None:
                    break
                self._clicar(grupo["callback_data"])
            primeira = next(b for b in self._botoes()
                            if ":key:" in b["callback_data"] or ":tog:" in b["callback_data"])
            if ":tog:" in primeira["callback_data"]:
                continue                      # boolean alterna, nao abre detalhe
            self._clicar(primeira["callback_data"])
            voltar = next(b for b in self._botoes() if "Voltar" in b["text"])
            self._clicar(voltar["callback_data"])
            dados = self._dados()
            self.assertTrue(any(":key:" in d or ":tog:" in d for d in dados),
                            f"{categoria}: Voltar nao devolveu para a lista")

    def test_back_returns_to_the_page_the_key_was_on(self):
        # Voltar para a pagina 1 quando a chave estava na quarta desorienta tanto quanto
        # voltar para a categoria errada.
        self.sessao.open()
        alvo = self.reg.by_category("backends")[-1]
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx(alvo.key)}")
        voltar = next(b for b in self._botoes() if "Voltar" in b["text"])
        self._clicar(voltar["callback_data"])
        rotulos = " ".join(b["text"] for b in self._botoes())
        self.assertIn(self.ui._short(alvo.key), rotulos)

    def test_the_confirmation_screen_names_the_key_category_too(self):
        self.sessao.open()
        idx = self._idx("GATEKEEPER_AUTO_FLOOR")
        self._clicar(f"c:{self.sessao.nonce}:set:{idx}:open")
        self.assertIn("Auto Floor", self._texto())


class LanguageTests(ConfigUITestCase):
    def test_the_screen_starts_in_portuguese(self):
        # pt aqui vem do cenario (base fixa o idioma); o DEFAULT do produto e en.
        self.sessao.open()
        self.assertIn("Escolha", self._texto())

    def test_the_default_screen_is_english(self):
        # Sem idioma configurado em lugar nenhum, o produto fala ingles (2026-08-20).
        os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)
        self.sessao.open()
        self.assertIn("Pick an area", self._texto())
        rotulos = [b["text"] for b in self._botoes()]
        self.assertTrue(any("Essentials" in r for r in rotulos), rotulos)

    def test_switching_to_english_redraws_the_screen_in_english(self):
        # O sujeito e a troca GRAVADA pela UI; a env pt do setUp sombrearia o
        # valor gravado (env vence settings), entao sai de cena aqui.
        os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)
        self.sessao.open()
        idx = self._idx("GATEKEEPER_UI_LANGUAGE")
        self._clicar(f"c:{self.sessao.nonce}:set:{idx}:en")
        self._clicar(f"c:{self.sessao.nonce}:home")
        texto = self._texto()
        self.assertIn("Pick an area", texto)
        self.assertNotIn("Escolha", texto)
        # A tela inicial e o topo: tem "Close", nao "Back". O "Back" aparece um nivel abaixo.
        self.assertIn("Close", " ".join(b["text"] for b in self._botoes()))
        self._clicar(f"c:{self.sessao.nonce}:cat:1")
        self.assertIn("Back", " ".join(b["text"] for b in self._botoes()))
        self.assertIn("Notifications", self._texto())

    def test_both_languages_cover_the_same_keys(self):
        self.assertEqual(set(self.ui._T["pt"]), set(self.ui._T["en"]),
                         "uma chave sem traducao apareceria em portugues no meio do ingles")


class NumericStepTests(ConfigUITestCase):
    def test_a_numeric_setting_offers_minus_and_plus_buttons(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_TIMEOUT')}")
        rotulos = [b["text"] for b in self._botoes()]
        self.assertTrue(any(r.startswith("−") for r in rotulos), rotulos)
        self.assertTrue(any(r.startswith("+") for r in rotulos), rotulos)

    def test_the_steps_run_from_negative_to_positive_like_a_ruler(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GATEKEEPER_TIMEOUT')}")
        linha = next(l for l in self._ultima()["reply_markup"]["inline_keyboard"]
                     if any(b["text"].startswith(("−", "+")) for b in l))
        rotulos = [b["text"] for b in linha]
        negativos = [r for r in rotulos if r.startswith("−")]
        self.assertEqual(rotulos[:len(negativos)], negativos, "negativos primeiro")
        # −60 −30 −10 +10 +30 +60: o maior decremento na ponta esquerda.
        self.assertEqual(negativos[0], "−60", rotulos)

    def test_a_step_applies_relative_to_the_current_value(self):
        self.sessao.open()
        idx = self._idx("GATEKEEPER_TIMEOUT")
        self._clicar(f"c:{self.sessao.nonce}:key:{idx}")
        alvo = next(b for b in self._botoes() if b["text"] == "+30")
        self._clicar(alvo["callback_data"])
        self.assertEqual(self.reg.effective("GATEKEEPER_TIMEOUT")[0], "210")

    def test_a_step_past_the_range_is_refused_with_the_range(self):
        self.sessao.open()
        idx = self._idx("GATEKEEPER_TIMEOUT")
        self.ui.writer.set_key("GATEKEEPER_TIMEOUT", "390", chat_id="42",
                               authorized_chat_id="42")
        self._clicar(f"c:{self.sessao.nonce}:key:{idx}")
        alvo = next(b for b in self._botoes() if b["text"] == "+60")
        self._clicar(alvo["callback_data"])
        self.assertIn("400", self._texto(), "o erro precisa citar o teto")
        self.assertEqual(self.reg.effective("GATEKEEPER_TIMEOUT")[0], "390")

    def test_big_millisecond_steps_are_labelled_compactly(self):
        self.sessao.open()
        self._clicar(f"c:{self.sessao.nonce}:key:{self._idx('GOVERNOR_MONITORING_INTERVAL_MS')}")
        rotulos = " ".join(b["text"] for b in self._botoes())
        self.assertIn("+15s", rotulos, "15000 num botao tem de virar 15s")
        self.assertNotIn("+15000", rotulos)


class ReadabilityTests(ConfigUITestCase):
    def test_entries_are_separated_so_one_does_not_run_into_the_next(self):
        self.sessao.open()
        indice = self.reg.categories().index("notificacoes")
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        self.assertGreaterEqual(self._texto().count(self.ui.SEP), 4)

    def test_button_labels_stay_short_enough_to_be_read_whole(self):
        self.sessao.open()
        for categoria in range(len(self.reg.categories())):
            self._clicar(f"c:{self.sessao.nonce}:cat:{categoria}")
            for botao in self._botoes():
                self.assertLessEqual(len(botao["text"]), 28,
                                     f"rotulo cortado pelo Telegram: {botao['text']!r}")

    def test_a_toggle_button_carries_the_colour_of_its_current_state(self):
        self.sessao.open()
        indice = self.reg.categories().index("notificacoes")
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        alvo = next(b for b in self._botoes() if "Notify Heartbeat" in b["text"])
        self.assertTrue(alvo["text"].startswith("🟢"), alvo["text"])
        self._clicar(alvo["callback_data"])
        self._clicar(f"c:{self.sessao.nonce}:cat:{indice}")
        alvo = next(b for b in self._botoes() if "Notify Heartbeat" in b["text"])
        self.assertTrue(alvo["text"].startswith("🔴"), "a cor tem de virar ao alternar")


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
