"""Idioma: `GATEKEEPER_UI_LANGUAGE` passa a governar tudo que você lê, não só a tela de config.

O sintoma era uma conversa bilíngue: a tela de configuração respeitava o idioma e o pedido de
permissão — a mensagem que mais chega — estava fixa em português. Trocar para inglês produzia uma
tela em inglês e um `🛡 Guardian pede confirmacao` logo abaixo.

O contrato que estes testes prendem, e que importa mais que a tradução em si:

  * **`pt` é idêntico ao texto anterior, caractere por caractere.** Há testes nesta base que comparam
    mensagem literal, e a suíte já quebrou por isso antes. Tradução não pode ser desculpa para mudar
    o texto padrão;
  * tradução ausente cai no `pt`, nunca em vazio nem em `KeyError` — mensagem faltando é pior que
    mensagem no idioma errado, porque uma decisão sem texto não é decisão;
  * o idioma é resolvido **em tempo de chamada**, não no import: o hook carrega uma vez por chamada
    de ferramenta, mas o daemon vive horas, e resolver no import congelaria o idioma dele.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import i18n  # noqa: E402

# Os literais de antes desta fase. Se algum destes mudar, é regressão visível no seu celular.
LITERAIS_PT = {
    "ask_header": "🛡 Guardian pede confirmação",
    "ask_tool": "Ferramenta",
    "ask_risk": "Risco",
    "ask_reason": "Motivo",
    "btn_allow": "✅ Allow",
    "btn_deny": "❌ Deny",
    "btn_local": "🤔 Local",
    "btn_terminal": "⌨️ Terminal",
    "btn_confirm": "✔ Confirmar",
    "btn_terminal_short": "✖ Terminal",
    "btn_accept": "✔ Aceitar",
    "btn_decline": "✖ Recusar",
    "outcome_allow": "✅ Aprovado por você",
    "outcome_deny": "❌ Negado por você",
    "outcome_local": "🤔 Você pediu decisão local",
    # P06: outcome_auto/outcome_floor saíram do catálogo — clique de estado não encerra
    # a mensagem; o snapshot acompanha a remoção deliberada, não uma regressão.
    "answered_terminal": "⌨️ Respondido no terminal",
    "expired_terminal": "⏳ Expirada — responda no terminal",
}


class TestCompatibilidade(unittest.TestCase):
    def test_pt_e_identico_ao_texto_anterior(self):
        for chave, esperado in LITERAIS_PT.items():
            self.assertEqual(i18n.translate(i18n.GATEKEEPER, chave, lang="pt"), esperado, chave)

    def test_todas_as_chaves_tem_ingles(self):
        faltando = [k for k, v in i18n.GATEKEEPER.items() if not v.get("en")]
        self.assertEqual(faltando, [], f"sem traducao em ingles: {faltando}")

    def test_ingles_difere_onde_deve(self):
        # Botao com rotulo ja em ingles (`Allow`) pode coincidir; cabecalho e desfecho, nao.
        for chave in ("ask_header", "ask_tool", "outcome_allow", "elicit_header"):
            self.assertNotEqual(i18n.translate(i18n.GATEKEEPER, chave, lang="en"),
                                i18n.translate(i18n.GATEKEEPER, chave, lang="pt"), chave)


class TestFallback(unittest.TestCase):
    def test_idioma_desconhecido_cai_no_pt(self):
        self.assertEqual(i18n.translate(i18n.GATEKEEPER, "ask_tool", lang="xx"), "Ferramenta")

    def test_chave_inexistente_devolve_a_chave(self):
        # Excecao aqui alcancaria o caminho de decisao do guardiao.
        self.assertEqual(i18n.translate(i18n.GATEKEEPER, "nao_existe", lang="pt"), "nao_existe")

    def test_catalogo_com_entrada_invalida(self):
        self.assertEqual(i18n.translate({"x": "texto solto"}, "x"), "x")

    def test_traducao_parcial_usa_pt(self):
        catalogo = {"k": {"pt": "portugues"}}
        self.assertEqual(i18n.translate(catalogo, "k", lang="en"), "portugues")

    def test_placeholder_faltando_nao_apaga_o_texto(self):
        catalogo = {"k": {"pt": "valor {ausente}"}}
        self.assertEqual(i18n.translate(catalogo, "k", lang="pt"), "valor {ausente}")

    def test_formatacao_funciona(self):
        catalogo = {"k": {"pt": "risco {tier}"}}
        self.assertEqual(i18n.translate(catalogo, "k", lang="pt", tier="alto"), "risco alto")


class TestResolucao(unittest.TestCase):
    def setUp(self):
        self.anterior = os.environ.get("GATEKEEPER_UI_LANGUAGE")

    def tearDown(self):
        if self.anterior is None:
            os.environ.pop("GATEKEEPER_UI_LANGUAGE", None)
        else:
            os.environ["GATEKEEPER_UI_LANGUAGE"] = self.anterior

    def test_override_explicito_vence(self):
        self.assertEqual(i18n.language(override="en"), "en")

    def test_override_invalido_e_ignorado(self):
        self.assertIn(i18n.language(override="klingon"), i18n.SUPPORTED)

    def test_ambiente_e_considerado(self):
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "en"
        self.assertIn(i18n.language(), i18n.SUPPORTED)

    def test_sempre_devolve_idioma_suportado(self):
        os.environ["GATEKEEPER_UI_LANGUAGE"] = "zz"
        self.assertIn(i18n.language(), i18n.SUPPORTED)

    def test_translator_resolve_uma_vez(self):
        t = i18n.translator(i18n.GATEKEEPER, lang="en")
        self.assertEqual(t.lang, "en")
        self.assertEqual(t("ask_tool"), "Tool")


class TestGuardiao(unittest.TestCase):
    """As mensagens do guardião, carregando o módulo em cada idioma."""

    def carregar(self, lang):
        """Carrega o guardião com o idioma forçado no resolvedor.

        Forçar `i18n.language` em vez da variável de ambiente é deliberado: `effective()` consulta o
        `settings.json` e **vence** o ambiente, e isso é a precedência correta da suíte — o ambiente
        do hook é justamente como o valor do `settings.json` chega ao processo. Um teste que
        exportasse a variável estaria disputando precedência com o registro em vez de verificar a
        fiação, e passaria ou falharia conforme o `settings.json` da máquina que roda a suíte.
        """
        original = i18n.language
        i18n.language = lambda **_kw: lang
        try:
            nome = f"qg_i18n_{lang}"
            spec = importlib.util.spec_from_file_location(
                nome, str(RAIZ / "gatekeeper" / "gatekeeper.py"))
            modulo = importlib.util.module_from_spec(spec)
            sys.modules[nome] = modulo
            spec.loader.exec_module(modulo)
            modulo._t("ask_tool")  # resolve e fixa `_UI_LANG` enquanto o dublê está no lugar
            return modulo
        finally:
            i18n.language = original

    def test_pt_preserva_o_texto_do_pedido(self):
        m = self.carregar("pt")
        self.assertEqual(m._t("ask_header"), "🛡 Guardian pede confirmação")
        self.assertEqual(m._t("ask_tool"), "Ferramenta")

    def test_en_traduz_o_pedido(self):
        m = self.carregar("en")
        self.assertEqual(m._t("ask_header"), "🛡 Guardian needs confirmation")
        self.assertEqual(m._t("ask_tool"), "Tool")

    def test_desfecho_continua_indexavel_como_dicionario(self):
        # Mudar essa interface alcancaria o caminho do callback, que e onde a decisao acontece.
        m = self.carregar("pt")
        self.assertEqual(m._REMOTE_OUTCOME["a"], "✅ Aprovado por você")
        self.assertEqual(m._REMOTE_OUTCOME.get("d"), "❌ Negado por você")
        self.assertEqual(m._REMOTE_OUTCOME.get("zzz", "Resolvido"), "Resolvido")

    def test_desfecho_traduz(self):
        self.assertEqual(self.carregar("en")._REMOTE_OUTCOME["a"], "✅ Approved by you")

    def test_teclado_de_permissao_usa_o_catalogo(self):
        m = self.carregar("pt")
        rotulos = [b["text"] for b in m._permission_keyboard("n1")["inline_keyboard"][0]]
        self.assertEqual(rotulos, ["✅ Allow", "❌ Deny", "🤔 Local"])

    def test_cobertura_en_das_superficies_migradas(self):
        # Revisão i18n 2026-08-20: acks, formulário, gk chat e motivos fixos.
        m = self.carregar("en")
        self.assertEqual(m._t("ack_received"), "Received by the Guardian")
        self.assertEqual(m._t("question_title"), "Claude needs a decision")
        self.assertIn("Mode: x", m._t("gk_auto_status", estado="x", sid="y", floor="z"))
        self.assertEqual(m._t("mode_total"), "Full autonomous")
        self.assertIn("approved remotely", m._t("reason_remote_allow"))
        self.assertIn("chain exhausted", m._t("reason_chain_exhausted"))

    def test_nota_de_idioma_nos_prompts_segue_a_config(self):
        # O texto livre do LLM (reason/summary) é exibido ao dono: o system prompt
        # informa a língua configurada.
        pt = self.carregar("pt")
        self.assertIn("portugues do Brasil", pt.build_system_prompt("n1"))
        en = self.carregar("en")
        self.assertIn("in English", en.build_system_prompt("n1"))

    def test_config_writer_catalogo_traduz(self):
        from suite_core.settings_writer import _cw
        original = i18n.language
        i18n.language = lambda **_kw: "en"
        try:
            self.assertEqual(_cw("cw_busy"), "another change in progress; try again")
        finally:
            i18n.language = original
        self.assertEqual(
            i18n.translate(i18n.CONFIG_WRITER, "cw_applied", lang="pt", de="a", para="b"),
            "aplicado: a → b")

    def test_plan_review_catalogo_pt_e_identico_ao_texto_anterior(self):
        # Rodada 4, Fase 2: literais de `plan_review/telegram.py` antes deste catalogo existir.
        literais = {
            "pr_header": "📋 Plano aguardando sua decisão",
            "pr_btn_execute": "▶ Executar",
            "pr_btn_modify": "✏ Modificar",
            "pr_btn_auto_review": "🔍 Auto revisar",
            "pr_modify_prompt": ("✏ Escreva o que deve mudar no plano. A execução continua "
                                 "bloqueada até você responder."),
        }
        for chave, esperado in literais.items():
            self.assertEqual(i18n.translate(i18n.PLAN_REVIEW, chave, lang="pt"), esperado, chave)
        self.assertEqual(
            i18n.translate(i18n.PLAN_REVIEW, "pr_round_info", lang="pt",
                           round=2, hash="abc", chars=10),
            "Rodada 2 · hash abc · 10 caracteres")
        self.assertEqual(
            i18n.translate(i18n.PLAN_REVIEW, "pr_truncated", lang="pt"),
            "\n\n… plano truncado aqui.")
        self.assertEqual(
            i18n.translate(i18n.PLAN_REVIEW, "pr_complete_at", lang="pt", path="/p/plan.md"),
            "\nCompleto em: /p/plan.md")

    def test_plan_review_catalogo_todas_as_chaves_tem_ingles(self):
        faltando = [k for k, v in i18n.PLAN_REVIEW.items() if not v.get("en")]
        self.assertEqual(faltando, [], f"sem traducao em ingles: {faltando}")

    def test_t_nunca_levanta(self):
        m = self.carregar("pt")
        self.assertIsInstance(m._t("chave_que_nao_existe"), str)

    def test_fallback_local_cobre_o_catalogo_inteiro(self):
        """O guardiao roda como arquivo unico e `suite_core` pode nao estar importavel.

        A primeira versao do fallback caia num segundo `from suite_core...`, que falha pelo mesmo
        motivo do primeiro — e ai `_t` devolvia a chave crua: a mensagem no Telegram virava
        "outcome_allow" em vez de "Aprovado por voce". O harness pegou, porque ele roda com
        `sys.path[0]` em `gatekeeper/` e nao na raiz.
        """
        m = self.carregar("pt")
        self.assertEqual(set(m._FALLBACK_PT), set(i18n.GATEKEEPER),
                         "o espelho local divergiu do catalogo")
        for chave, texto in m._FALLBACK_PT.items():
            self.assertEqual(texto, i18n.GATEKEEPER[chave]["pt"], chave)

    def test_fallback_e_usado_quando_o_import_falha(self):
        m = self.carregar("pt")
        original = i18n.language

        def explode(**_kw):
            raise ImportError("suite_core fora do sys.path")

        i18n.language = explode
        try:
            m._UI_LANG = None
            self.assertEqual(m._t("outcome_allow"), "✅ Aprovado por você")
            self.assertEqual(m._t("ask_tool"), "Ferramenta")
        finally:
            i18n.language = original
            m._UI_LANG = None

    def test_o_fallback_tambem_formata(self):
        """Rótulo com parâmetro tem de ser substituído também sem `suite_core`.

        Enquanto nenhuma chave tinha parâmetro, o fallback podia devolver o texto direto do
        dicionário e ninguém notava. O primeiro rótulo parametrizado — os botões de piso — saiu
        como `{icon}  Allow + piso {floor}` literal, e justamente por este caminho, que é o do
        guardião instalado como arquivo único. O harness pegou; este teste é para não depender
        de ele estar olhando na próxima vez.
        """
        m = self.carregar("pt")
        original = i18n.language

        def explode(**_kw):
            raise ImportError("suite_core fora do sys.path")

        i18n.language = explode
        try:
            m._UI_LANG = None
            rotulo = m._t("ack_mode_now", icon="⚠", mode="Autônomo total", sid="abc")
            self.assertEqual(rotulo, "⚠ Modo agora: Autônomo total (só nesta sessão abc). "
                                     "Decida: Allow/Deny/Local.")
            self.assertNotIn("{", rotulo, "o template vazou para o botão")
        finally:
            i18n.language = original
            m._UI_LANG = None

    def test_parametro_faltando_nao_derruba_o_teclado(self):
        """Chave sem o parâmetro esperado devolve o texto cru em vez de levantar: rótulo feio
        ainda deixa o dono decidir, exceção derrubaria o teclado inteiro."""
        m = self.carregar("pt")
        original = i18n.language
        i18n.language = lambda **_kw: (_ for _ in ()).throw(ImportError("sem suite_core"))
        try:
            m._UI_LANG = None
            self.assertIsInstance(m._t("ack_mode_now", icon="⚠"), str)
        finally:
            i18n.language = original
            m._UI_LANG = None


class TestStatusUsaOIdiomaDaConfiguracao(unittest.TestCase):
    def test_config_trigger_resolve_pelo_registro(self):
        """O idioma escolhido no `/config` e gravado no `settings.json`, nao exportado no ambiente do
        daemon. Lendo so `os.getenv`, mudar o idioma pela tela nao afetava o `/status`."""
        fonte = (RAIZ / "governor" / "config_trigger.py").read_text(encoding="utf-8")
        self.assertIn("from suite_core.i18n import language", fonte)
        self.assertNotIn('os.getenv("GATEKEEPER_UI_LANGUAGE"', fonte)


if __name__ == "__main__":
    unittest.main(verbosity=2)
