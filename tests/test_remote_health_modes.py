"""Doctor, health e endurecimento sob os dois modos.

Três invariantes, cada um por um defeito concreto:

  * **o doctor não pesca o Telegram no híbrido.** `make_transport` era o terceiro caminho direto à
    Bot API cego ao modo — depois de `gatekeeper._tg_api` e `governor._builtin_transport`, já
    migrados. Com o broker em long-poll, um `getUpdates` daqui receberia `409` **dele**, e o
    diagnóstico culparia "outras sessões abertas" quando a causa seria a própria verificação. Pior:
    interromperia o long-poll do broker, que é exatamente o defeito que o diagnóstico existe para
    detectar;
  * **o relatório diz em que modo está.** Sem isso uma instalação em híbrido e uma em legado ficam
    indistinguíveis, e a primeira pergunta de qualquer diagnóstico remoto passa a ser "em que modo
    isto está?";
  * **o endurecimento recusa um `gatekeeper.py` que perdeu a separação.** Ele roda na instalação,
    depois de copiar o arquivo — é o último ponto em que uma regressão estrutural pode ser barrada
    antes de a cópia instalada passar a decidir permissões.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import remote_health as rh  # noqa: E402
from suite_core.remote import mode as rm  # noqa: E402
from test_remote_mode import TOKEN_FALSO  # noqa: E402

AMBIENTE = {
    "GATEKEEPER_REMOTE": "telegram",
    "GATEKEEPER_REMOTE_TOKEN": TOKEN_FALSO,
    "GATEKEEPER_REMOTE_CHAT_ID": "42",
}


def _no_modo(modo: str):
    rm.reset_active_mode()
    return mock.patch.dict("os.environ", {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": modo},
                           clear=False)


class TestDoctorNaoPescaNoHibrido(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def _sondar(self, modo):
        """Roda `probe_remote` com um transporte que registra os métodos chamados."""
        chamados = []

        def transporte(method, params, timeout=5.0):
            chamados.append(method)
            if method == "getMe":
                return {"ok": True, "result": {"username": "bot"}}
            return {"ok": True, "result": {"message_id": 1}}

        with _no_modo(modo):
            rm.reset_active_mode()
            probe = rh.probe_remote({**AMBIENTE, "GATEKEEPER_REMOTE_MODE": modo},
                                    transport=transporte)
        return probe, chamados

    def test_o_legado_chama_get_updates(self):
        _probe, chamados = self._sondar("legacy")
        self.assertIn("getUpdates", chamados)

    def test_o_hibrido_nao_chama_nada(self):
        """É a garantia central: no híbrido quem fala com o Telegram é o broker.

        Nem `getUpdates` nem `getMe`. Sem broker o transporte compartilhado recusa toda chamada, e
        deixar o probe rodar produziria "token nao autenticou" — mandando o dono gerar outro token
        por um problema que não é do token."""
        _probe, chamados = self._sondar("hybrid")
        self.assertEqual(chamados, [])

    def test_a_recusa_no_hibrido_vale_mesmo_com_transporte_injetado(self):
        """O que decide se a perna do poll é verificável é o MODO. Um transporte injetado não faz o
        broker existir — e a primeira versão desta guarda checava `transport is None`, então um
        chamador que injetasse transporte rodava o laço completo no híbrido, com lease inerte e sem
        exclusão mútua."""
        probe, chamados = self._sondar("hybrid")
        self.assertEqual(chamados, [])
        self.assertFalse(probe.delivered)
        self.assertIn("híbrido", probe.detail)
        self.assertIn("broker", probe.detail)
        # O motivo tem de dizer o que fazer, e sem sugerir export de shell.
        self.assertIn("settings.json", probe.remediation)
        self.assertIn("sessão nova", probe.remediation)

    def test_confirm_receipt_recusa_no_hibrido_sem_tocar_a_rede(self):
        import urllib.request

        def _nao(*_a, **_k):
            raise BaseException("o doctor nao pode pescar no hibrido")

        with _no_modo("hybrid"):
            rm.reset_active_mode()
            with mock.patch.object(urllib.request, "urlopen", _nao):
                r = rh.confirm_receipt({**AMBIENTE, "GATEKEEPER_REMOTE_MODE": "hybrid"})
        self.assertFalse(r.confirmed)
        self.assertIn("híbrido", r.detail)
        self.assertIn("broker", r.detail)
        # O motivo tem de dizer o que fazer, não só que não deu.
        self.assertIn("legacy", r.detail)

    def test_o_transporte_do_doctor_passa_pelo_compartilhado(self):
        """Prova por comportamento: o dublê vai no destino final, que vale nos dois modos."""
        vistos = []
        with _no_modo("legacy"):
            rm.reset_active_mode()
            with mock.patch("suite_core.remote.telegram_transport.direct_telegram_api",
                            lambda *a, **k: vistos.append(k.get("token")) or {"ok": True}):
                rh.make_transport(TOKEN_FALSO)("getMe", {}, 5)
        self.assertEqual(vistos, [TOKEN_FALSO])

    def test_o_fallback_inline_recusa_token_malformado(self):
        """O compartilhado valida a forma antes de montar a URL; o fallback tem de recusar igual,
        senão `http.client` levanta `InvalidURL` com a URL inteira — token incluído — na mensagem."""
        import builtins
        import urllib.request
        real = builtins.__import__

        def _sem_remote(nome, *a, **k):
            if nome.startswith("suite_core.remote"):
                raise ImportError("bloqueado pelo teste")
            return real(nome, *a, **k)

        def _nao(*_a, **_k):
            raise AssertionError("nao deveria ter chegado a rede")

        with mock.patch.object(builtins, "__import__", _sem_remote):
            with mock.patch.object(urllib.request, "urlopen", _nao):
                r = rh.make_transport("111:SEG REDO")("getMe", {}, 5)
        self.assertFalse(r.get("ok"))
        self.assertNotIn("SEG", str(r))


class TestOModoVemDoEnvDoDoctor(unittest.TestCase):
    """O caso que separa `polls_directly(env=env)` de `polls_directly()`.

    `suite_cli.command_remote` monta o `env` a partir do `settings.json` e do cofre, e num terminal
    comum o bloco `env` do settings.json **não** está exportado. Uma versão anterior lia
    `os.environ`: numa instalação híbrida o doctor concluía "legado", tomava o `telegram-poll` real
    e entrava no laço — e o `offset=` de `confirm_receipt` confirma no servidor os updates pendentes,
    drenando os `callback_query` de aprovação que o broker ainda não entregou.

    Os outros testes deste arquivo passam `env` **e** aplicam o mesmo modo a `os.environ`, então as
    duas fontes concordam e a regressão fica invisível. Aqui elas discordam de propósito.
    """

    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)
        # `os.environ` SEM a chave do modo — o terminal comum. `clear=True` nao serve: levaria
        # junto `USERPROFILE`/`HOME`, e `suite_dir()` deixa de resolver.
        import os
        ctx = mock.patch.dict("os.environ", AMBIENTE, clear=False)
        ctx.start()
        self.addCleanup(ctx.stop)
        os.environ.pop("GATEKEEPER_REMOTE_MODE", None)
        rm.reset_active_mode()
        self.env = {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": "hybrid"}

    def test_o_ambiente_do_processo_diz_legado_e_o_env_diz_hibrido(self):
        """Sanidade: sem esta divergência o resto da classe não prova nada."""
        import os
        self.assertNotIn("GATEKEEPER_REMOTE_MODE", os.environ)
        self.assertTrue(rm.polls_directly())
        self.assertFalse(rm.polls_directly(env=self.env))

    def test_probe_remote_nao_pesca(self):
        chamados = []
        probe = rh.probe_remote(
            self.env, transport=lambda m, p, t=5.0: chamados.append(m) or {"ok": True})
        self.assertEqual(chamados, [])
        self.assertFalse(probe.delivered)

    def test_confirm_receipt_nao_toca_a_rede_nem_toma_o_lease(self):
        import urllib.request
        tomados = []

        def _nao(*_a, **_k):
            raise BaseException("o doctor nao pode pescar no hibrido")

        with mock.patch.object(urllib.request, "urlopen", _nao):
            with mock.patch.object(rh, "FileLease",
                                   lambda nome, **k: tomados.append(nome)):
                r = rh.confirm_receipt(self.env)
        self.assertFalse(r.confirmed)
        self.assertEqual(tomados, [])

    def test_o_lease_e_inerte(self):
        self.assertIsInstance(rh._poll_lease(self.env), rh._LeaseInerte)
        # E o legado continua tomando o real — sem isto o teste acima passaria com um `_poll_lease`
        # que devolvesse inerte sempre.
        self.assertNotIsInstance(
            rh._poll_lease({**AMBIENTE, "GATEKEEPER_REMOTE_MODE": "legacy"}), rh._LeaseInerte)


class TestOModoExportadoNoShellTambemConta(unittest.TestCase):
    """A direção espelhada, e a que foi aberta por uma correção da direção oposta.

    `_pesca_direto` passou a ler o `env` do doctor em vez de `os.environ` porque o modo pode morar
    no bloco `env` do settings.json, que um terminal comum não exporta. Só que ler **apenas** o
    `env` perde o caso simétrico: modo `hybrid` exportado no shell e ausente do arquivo. Aí o
    `env` que `suite_cli` monta não tem a chave, o doctor conclui "legado", toma o `telegram-poll`
    real e pesca ao lado do broker — com o mesmo `offset=` drenando os cliques do dono.

    As duas fontes são compostas, com o arquivo ganhando.
    """

    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)
        ctx = mock.patch.dict("os.environ",
                              {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False)
        ctx.start()
        self.addCleanup(ctx.stop)
        rm.reset_active_mode()
        # O `env` do `suite_cli`: settings.json + cofre, SEM a chave do modo.
        self.env = dict(AMBIENTE)

    def test_o_env_do_doctor_nao_tem_a_chave(self):
        """Sanidade: sem esta ausência a classe não prova nada."""
        self.assertNotIn("GATEKEEPER_REMOTE_MODE", self.env)

    def test_o_doctor_nao_pesca(self):
        chamados = []
        rh.probe_remote(self.env,
                        transport=lambda m, p, t=5.0: chamados.append(m) or {"ok": True})
        self.assertEqual(chamados, [])

    def test_o_lease_e_inerte(self):
        self.assertIsInstance(rh._poll_lease(self.env), rh._LeaseInerte)

    def test_o_settings_json_ainda_ganha_do_shell(self):
        """A composição não pode inverter a precedência: o arquivo é a fonte do contrato."""
        legado = {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": "legacy"}
        self.assertNotIsInstance(rh._poll_lease(legado), rh._LeaseInerte)

    def test_a_precedencia_do_arquivo_vale_nas_tres_pecas(self):
        """`_pesca_direto` tinha pin; `health._compoe_ambiente` e `observability` nao.

        Inverter a composicao nos outros dois (`{**env, **os.environ}`) deixava a suite verde, e as
        metades do relatorio voltavam a se contradizer quando shell e arquivo discordam — a direcao
        que esta fase acabou de fechar.
        """
        from suite_core import health, observability
        # Shell diz `hybrid` (posto pelo setUp); o arquivo diz `legacy`. O arquivo ganha.
        do_arquivo = {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": "legacy"}
        self.assertEqual(health._compoe_ambiente(do_arquivo)["GATEKEEPER_REMOTE_MODE"], "legacy")
        itens = {i.key: i for i in health._remote_mode_items(do_arquivo)}
        self.assertEqual(itens["remote_mode"].summary, "legacy")
        with tempfile.TemporaryDirectory() as cfg, \
                mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": cfg}, clear=False), \
                mock.patch.object(observability, "_settings", lambda: {"env": do_arquivo}):
            fluxo = [r for k, _n, r, _rem in observability.checks() if k == "remote_mode_flow"]
        self.assertEqual(fluxo, ["permission flow: legacy"])

    def test_o_relatorio_nao_se_contradiz(self):
        """As duas metades leem a mesma coisa, ou o dono ve `legacy` ao lado de `hybrid`."""
        from suite_core import health, observability
        itens = {i.key: i for i in health._remote_mode_items(self.env)}
        self.assertEqual(itens["remote_mode"].summary, "hybrid")
        # `CLAUDE_CONFIG_DIR` em tmpdir pelo mesmo motivo do irmao abaixo: `checks()` sonda o
        # `<config>` com `mkdir` + `write_text` + `unlink`, e sem isto escreve na instalacao viva.
        with tempfile.TemporaryDirectory() as cfg, \
                mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": cfg}, clear=False), \
                mock.patch.object(observability, "_settings",
                                  lambda: {"env": dict(AMBIENTE)}):
            fluxo = [r for k, _n, r, _rem in observability.checks()
                     if k == "remote_mode_flow"]
        self.assertEqual(fluxo, ["permission flow: hybrid"])

    def test_o_hibrido_nao_e_mais_incompleto(self):
        """SUB-ETAPA-B-20260814-01-06: apos o GATE-20260814-02 (APROVADO), `remote_mode_flow`
        e OK nos dois modos — o DEGRAD permanente com "O hibrido ainda esta incompleto" era
        texto anterior a Etapa B revisada e mentia no doctor de uma instalacao aprovada. A
        saude da peca tem check proprio (`hybrid_broker`)."""
        from suite_core import observability
        for modo in ("legacy", "hybrid"):
            with self.subTest(modo=modo), tempfile.TemporaryDirectory() as cfg, \
                    mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": cfg}, clear=False), \
                    mock.patch.object(observability, "_settings", lambda: {
                        "env": {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": modo}}):
                linhas = [(nivel, rem) for k, nivel, _r, rem in observability.checks()
                          if k == "remote_mode_flow"]
            self.assertEqual(linhas, [(observability.OK, "")],
                             f"remote_mode_flow tem de ser OK sem remediacao em `{modo}`")


class TestRelatorioDizOModo(unittest.TestCase):
    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def _itens(self, modo):
        from suite_core import health
        with _no_modo(modo):
            rm.reset_active_mode()
            return {i.key: i for i in health._remote_mode_items(
                {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": modo})}

    def test_o_modo_aparece_sempre(self):
        for modo in ("legacy", "hybrid"):
            with self.subTest(modo=modo):
                itens = self._itens(modo)
                self.assertIn("remote_mode", itens)
                self.assertEqual(itens["remote_mode"].summary, modo)

    def test_as_pecas_do_hibrido_aparecem_uma_por_uma(self):
        """Uma linha dizendo "híbrido incompleto" não diz QUAL peça falta.

        ETAPA-B revisada: a peça do híbrido é o BROKER. Channel, OTel e launcher foram
        aposentados pela política da organização — anunciá-los como "pendentes" no doctor seria
        prometer peça que nunca virá."""
        itens = self._itens("hybrid")
        self.assertIn("hybrid_broker", itens)
        for aposentada in ("hybrid_channel", "hybrid_otel", "hybrid_launcher"):
            with self.subTest(nome=aposentada):
                self.assertNotIn(aposentada, itens,
                                 "o doctor anuncia peca aposentada como pendente")

    def test_o_relatorio_de_verdade_carrega_o_modo(self):
        """Pela porta que o `doctor` usa, nao pelo helper.

        As duas linhas que ligam `_remote_mode_items` a `build_health_report` nao eram presas por
        nada: apaga-las deixava a suite inteira verde e o relatorio real sem `remote_mode` nem
        nenhuma das quatro `hybrid_*`. Testar so o helper mede a peca, nao a fiacao.
        """
        import json

        from suite_core import health
        for modo, espera_hibridas in (("legacy", False), ("hybrid", True)):
            with self.subTest(modo=modo):
                # `build_health_report()` nao recebe `env`: ele le o `settings.json` e o cofre. E por
                # isso que este caso tem de escrever o arquivo em vez de injetar um mapa — injetar
                # seria testar o helper outra vez, com aparencia de porta real.
                ambiente = {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": modo}
                with tempfile.TemporaryDirectory() as cfg:
                    raiz = Path(cfg)
                    (raiz / "settings.json").write_text(
                        json.dumps({"env": ambiente}), encoding="utf-8")
                    with mock.patch.dict("os.environ",
                                         {"CLAUDE_CONFIG_DIR": cfg}, clear=False):
                        rm.reset_active_mode()
                        chaves = {i.key for i in health.build_health_report().items}
                self.assertIn("remote_mode", chaves)
                hibridas = {"hybrid_broker", "hybrid_channel", "hybrid_otel", "hybrid_launcher"}
                self.assertEqual(bool(chaves & hibridas), espera_hibridas)

    def test_o_legado_nao_polui_o_relatorio_com_linhas_do_hibrido(self):
        itens = self._itens("legacy")
        self.assertEqual([n for n in itens if n.startswith("hybrid_")], [])

    def test_o_modo_e_atributo_de_baixa_cardinalidade(self):
        """Dois valores possíveis, nada derivado de sessão, comando ou identificador — é o que
        permite agregar sem que a série exploda, e o que impede alguém de pôr o request id aqui."""
        from suite_core import observability
        vistos = set()
        for modo in ("legacy", "hybrid"):
            # A fonte e o `settings.json`, nao `os.environ` — foi o defeito da primeira versao,
            # que fazia a linha dizer `legacy` numa instalacao hibrida.
            dados = {"env": {**AMBIENTE, "GATEKEEPER_REMOTE_MODE": modo}}
            # `CLAUDE_CONFIG_DIR` em tmpdir: `checks()` sonda o `<config>` com `mkdir` +
            # `write_text` + `unlink`, e sem isto escreve na instalacao viva do dono.
            with tempfile.TemporaryDirectory() as cfg, \
                    mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": cfg}, clear=False), \
                    mock.patch.object(observability, "_settings", lambda: dados):
                for chave, _nivel, resumo, _rem in observability.checks():
                    if chave == "remote_mode_flow":
                        vistos.add(resumo)
        self.assertEqual(vistos, {"permission flow: legacy", "permission flow: hybrid"})


class TestEndurecimentoRecusaRegressao(unittest.TestCase):
    """As invariantes rodam na instalação, depois de copiar o arquivo — o último ponto em que uma
    regressão estrutural pode ser barrada antes de a cópia instalada decidir permissões."""

    @classmethod
    def setUpClass(cls):
        # Limpar depois nao e higiene: `TestProcedimentoDeRemocao` importa `harden_gatekeeper` de
        # uma arvore desidratada em tmpdir, e um `sys.modules` sujo faria `import_module` devolver
        # ESTE modulo — a copia do procedimento nunca seria exercitada na suite inteira.
        sys.path.insert(0, str(RAIZ / "scripts"))
        cls.addClassCleanup(sys.modules.pop, "harden_gatekeeper", None)
        cls.addClassCleanup(sys.path.remove, str(RAIZ / "scripts"))
        import harden_gatekeeper
        cls.hg = harden_gatekeeper
        cls.fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")

    def test_o_arquivo_atual_passa(self):
        self.hg._check_remote_mode_invariants(self.fonte, self.fonte)

    def test_harden_text_de_fato_chama_a_invariante(self):
        """A invariante so serve se `harden_text` a chamar — e nada provava isso.

        Os outros casos desta classe chamam `_check_remote_mode_invariants` direto, e o executor do
        procedimento passa por `harden_text` um fonte que PASSA. Apagar a linha
        `_check_remote_mode_invariants(source, updated)` de `harden_text` deixava a suite inteira
        verde e a instalacao sem verificacao nenhuma — o mesmo defeito de proxy, um nivel acima.
        """
        with self.assertRaises(RuntimeError) as ctx:
            self.hg.harden_text(
                self._quebrado('"hybrid": _remote_ask_hybrid,'))
        self.assertIn("despacho sem o modo", str(ctx.exception))

    def _quebrado(self, velho, novo=""):
        self.assertIn(velho, self.fonte)
        return self.fonte.replace(velho, novo, 1)

    def test_recusa_despacho_sem_um_dos_modos(self):
        for modo in ('"legacy": _remote_ask_legacy,', '"hybrid": _remote_ask_hybrid,'):
            with self.subTest(modo=modo):
                with self.assertRaises(RuntimeError) as ctx:
                    self.hg._check_remote_mode_invariants(
                self.fonte, self._quebrado(modo))
                self.assertIn("despacho sem o modo", str(ctx.exception))

    def test_recusa_tg_api_sem_os_tres_parametros(self):
        with self.assertRaises(RuntimeError) as ctx:
            self.hg._check_remote_mode_invariants(
                self.fonte, self._quebrado("def _tg_api(method: str, params: dict, timeout: int,",
                               "def _tg_api(method: str, params: dict = None, timeout: int = 5,"))
        self.assertIn("tres parametros", str(ctx.exception))

    def test_recusa_perda_do_legado(self):
        with self.assertRaises(RuntimeError) as ctx:
            self.hg._check_remote_mode_invariants(
                self.fonte, self._quebrado("def _remote_ask_legacy(", "def _remote_ask_antigo("))
        self.assertIn("legado", str(ctx.exception))

    def test_recusa_default_diferente_de_legacy(self):
        with self.assertRaises(RuntimeError) as ctx:
            self.hg._check_remote_mode_invariants(
                self.fonte, self._quebrado('REMOTE_MODE = "legacy"', 'REMOTE_MODE = "hybrid"'))
        self.assertIn("default", str(ctx.exception))

    def test_recusa_hibrido_falando_direto_com_a_bot_api(self):
        alvo = 'log("[REMOTE] hibrido com broker indisponivel; decisao fica no terminal")'
        with self.assertRaises(RuntimeError) as ctx:
            self.hg._check_remote_mode_invariants(
                self.fonte, self._quebrado(alvo, 'url = "https://api.telegram.org/bot"\n    ' + alvo))
        self.assertIn("Bot API", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
