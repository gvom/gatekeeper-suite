"""Seleção do modo remoto: default, congelamento, capacidades, faixas e diagnóstico.

A garantia que mais importa é a primeira: **instalação existente não muda de comportamento.** Não
há `GATEKEEPER_REMOTE_MODE` em nenhum `settings.json` gravado até hoje, então a ausência da
variável tem de resolver para `legacy` — e é o caso que um default trocado por descuido quebraria
sem quebrar nenhum outro teste.

As demais existem porque cada uma corresponde a uma forma de errar que o painel de revisão achou:

  * **modo relido a cada chamada.** Num hook é inócuo — processo novo, modo novo. Num processo
    longevo, duas perguntas dentro da mesma operação podem discordar: uma pega o lease de polling,
    a outra não, e o resultado é o `409` que o desenho existe para impedir. `active_mode()` congela;
    o teste fixa que congela mesmo quando o ambiente muda por baixo;
  * **eco de valor bruto.** `diagnostics()` interpola o que o usuário digitou, e o que ele digita
    às vezes é o token colado na variável errada. A primeira versão deste arquivo tinha um teste
    que punha o segredo em `GATEKEEPER_REMOTE_TOKEN` — variável que `diagnostics()` nunca lê —, e
    portanto passava por construção mesmo com a função vazando tudo. Agora o segredo vai no lugar
    onde ele de fato apareceria;
  * **`float()` aceita `inf`.** Um `CONTEXT_TTL=inf` deixaria todo contexto elegível para sempre.
    Os limites do `config_registry` só governam o caminho do `/config`; quem edita o arquivo à mão
    passa por cima, e por isso `hybrid_settings()` também impõe a faixa;
  * **defaults triplicados** entre `mode.py`, `hybrid_config.py` e `config_registry.py`. Sem
    amarração eles divergem na primeira edição distraída;
  * `hybrid_enabled()` e `legacy_enabled()` **não** são complementares: com `GATEKEEPER_REMOTE`
    vazio nenhum dos dois é verdadeiro, porque nenhum dos dois roda;
  * as capacidades são o contrato que substitui o `if legacy/hybrid` espalhado. Se alguma delas
    passar a responder o mesmo para os dois modos, a separação deixou de existir.
"""
from __future__ import annotations

import os
import pathlib
import sys
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core import remote as fachada  # noqa: E402
from suite_core.remote import hybrid_config as hc  # noqa: E402
from suite_core.remote import mode as rm  # noqa: E402

LIGADO = {"GATEKEEPER_REMOTE": "telegram"}
# Valor ja listado na allowlist do `.gitleaks.toml`. Inventar um fixture novo quebraria o job
# `secret-scan` ate ser adicionado la — que e o comportamento desejado, e evitavel reusando.
TOKEN_FALSO = "0000000000:OjwSAlU5AkojaeNcgrYLFPTFzua0GsGALGL"


class TestDefault(unittest.TestCase):
    def test_variavel_ausente_e_legado(self):
        self.assertIs(rm.remote_mode({}), rm.RemoteMode.LEGACY)

    def test_variavel_vazia_e_legado(self):
        self.assertIs(rm.remote_mode({"GATEKEEPER_REMOTE_MODE": ""}), rm.RemoteMode.LEGACY)
        self.assertIs(rm.remote_mode({"GATEKEEPER_REMOTE_MODE": "   "}), rm.RemoteMode.LEGACY)

    def test_valor_invalido_e_legado_e_nao_levanta(self):
        # Dentro de um hook, levantar aqui derrubaria a decisao inteira por causa de um typo.
        for bruto in ("hibrido", "HYBRID_", "telegram-hybrid", "1", "none"):
            with self.subTest(bruto=bruto):
                self.assertIs(rm.remote_mode({"GATEKEEPER_REMOTE_MODE": bruto}),
                              rm.RemoteMode.LEGACY)

    def test_default_declarado_bate_com_o_resolvido(self):
        self.assertIs(rm.DEFAULT_MODE, rm.RemoteMode.LEGACY)
        self.assertIs(rm.remote_mode({}), rm.DEFAULT_MODE)


class TestNormalizacao(unittest.TestCase):
    def test_maiuscula_e_espaco_sao_aceitos(self):
        for bruto in ("HYBRID", " hybrid ", "Hybrid"):
            with self.subTest(bruto=bruto):
                self.assertIs(rm.normalize_mode(bruto), rm.RemoteMode.HYBRID)

    def test_desconhecido_devolve_none_e_nao_o_default(self):
        """`None` e o que separa 'nao configurado' de 'configurado errado'. Se isto devolvesse
        `LEGACY`, `diagnostics()` nao teria como saber que houve erro de digitacao."""
        self.assertIsNone(rm.normalize_mode("hibrido"))
        self.assertIsNone(rm.normalize_mode(""))
        self.assertIsNone(rm.normalize_mode(None))

    def test_o_enum_tem_exatamente_dois_modos(self):
        # O dispatcher do gatekeeper e indexado por este enum. Um modo a mais sem handler seria
        # um KeyError em tempo de decisao.
        self.assertEqual([m.value for m in rm.RemoteMode], ["legacy", "hybrid"])

    def test_o_valor_do_enum_e_o_texto_da_configuracao(self):
        # `str, Enum`: o membro serializa como o proprio texto gravado no settings.json.
        self.assertEqual(rm.RemoteMode.LEGACY, "legacy")
        self.assertEqual(rm.RemoteMode.HYBRID, "hybrid")


class TestCongelamento(unittest.TestCase):
    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def test_resolve_do_ambiente_do_processo(self):
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.HYBRID)

    def test_nao_muda_quando_o_ambiente_muda_depois(self):
        """`env_snapshot.reconcile()` reescreve `os.environ` a partir do `settings.json` a cada
        import de hook. Num processo longevo isso poderia trocar o modo no meio de uma operacao:
        um chamador pegaria o lease de polling e o seguinte nao, e os dois brigariam por 409."""
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "legacy"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.LEGACY)
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.LEGACY)

    def test_hibrido_congelado_nao_volta_para_legado(self):
        """O lado que importa para o 409: um processo que subiu no hibrido nao pode voltar a
        pescar o Telegram sozinho porque o arquivo mudou embaixo dele."""
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.HYBRID)
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "legacy"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.HYBRID)
            self.assertFalse(rm.polls_directly())

    def test_passar_o_proprio_environ_nao_contorna_o_congelamento(self):
        """`polls_directly(env=os.environ)` e indistinguivel de `polls_directly()` a leitura. Sem
        a guarda, contornaria o congelamento em silencio."""
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.HYBRID)
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "legacy"}, clear=False):
            self.assertFalse(rm.polls_directly(env=os.environ))

    def test_consultas_sem_argumento_concordam_entre_si(self):
        """`hybrid_enabled()` e `needs_broker()` respondiam por fontes diferentes — uma pelo
        ambiente vivo, outra pelo congelado — e podiam discordar no mesmo processo."""
        with mock.patch.dict(os.environ, {**LIGADO, "GATEKEEPER_REMOTE_MODE": "hybrid"},
                             clear=False):
            self.assertTrue(rm.hybrid_enabled())
            self.assertTrue(rm.needs_broker())
        with mock.patch.dict(os.environ, {**LIGADO, "GATEKEEPER_REMOTE_MODE": "legacy"},
                             clear=False):
            self.assertEqual(rm.hybrid_enabled(), rm.needs_broker())

    def test_resolucao_concorrente_devolve_um_valor_so(self):
        """Sem lock, duas threads resolvendo enquanto o ambiente muda podem devolver valores
        diferentes — e o processo age por dois modos ao mesmo tempo."""
        import threading
        vistos = []
        barreira = threading.Barrier(8)

        def ler():
            barreira.wait()
            vistos.append(rm.active_mode())

        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            fios = [threading.Thread(target=ler) for _ in range(8)]
            for fio in fios:
                fio.start()
            for fio in fios:
                fio.join()
        self.assertEqual(set(vistos), {rm.RemoteMode.HYBRID})

    def test_reset_permite_reresolver(self):
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "legacy"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.LEGACY)
        rm.reset_active_mode()
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            self.assertIs(rm.active_mode(), rm.RemoteMode.HYBRID)

    def test_remote_mode_com_mapa_explicito_nunca_usa_o_congelado(self):
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            rm.active_mode()
            self.assertIs(rm.remote_mode({"GATEKEEPER_REMOTE_MODE": "legacy"}),
                          rm.RemoteMode.LEGACY)


class TestCanalLigado(unittest.TestCase):
    def test_remote_vazio_desliga_tudo(self):
        for env in ({}, {"GATEKEEPER_REMOTE": ""}, {"GATEKEEPER_REMOTE": "   "}):
            with self.subTest(env=env):
                self.assertFalse(rm.remote_enabled(env))
                self.assertFalse(rm.hybrid_enabled(env))
                self.assertFalse(rm.legacy_enabled(env))

    def test_hibrido_exige_canal_ligado(self):
        so_modo = {"GATEKEEPER_REMOTE_MODE": "hybrid"}
        self.assertFalse(rm.hybrid_enabled(so_modo))
        self.assertTrue(rm.hybrid_enabled({**LIGADO, **so_modo}))

    def test_legado_e_hibrido_nao_sao_complementares(self):
        """Com o remoto desligado nenhum dos dois roda. Tratar isso como legado faria o doctor
        relatar um modo ativo que nao existe."""
        self.assertFalse(rm.legacy_enabled({}))
        self.assertFalse(rm.hybrid_enabled({}))

    def test_canal_diferente_de_telegram_nao_liga(self):
        self.assertFalse(rm.remote_enabled({"GATEKEEPER_REMOTE": "slack"}))

    def test_normalizacao_do_canal_e_a_mesma_do_guardiao(self):
        """`gatekeeper.py:485` compara com `.lower()` puro, sem `strip()`. Ser mais tolerante aqui
        faria este modulo declarar o canal ligado enquanto o guardiao o considera desligado."""
        for bruto in (" telegram", "telegram ", " telegram "):
            with self.subTest(bruto=bruto):
                esperado = bruto.lower() == "telegram"
                self.assertEqual(rm.remote_enabled({"GATEKEEPER_REMOTE": bruto}), esperado)


class TestCapacidades(unittest.TestCase):
    # `permission_timeout_applies` saiu daqui: com a ETAPA-B revisada ela devolve True nos DOIS
    # modos por desenho (a promessa "ask retorna imediatamente" morreu com o channel), entao ela
    # legitimamente NAO distingue — e o teste de particao abaixo nao deve cobra-la.
    CAPACIDADES = ("polls_directly", "needs_broker", "loads_channel",
                   "defers_to_terminal")

    def test_polling_direto_e_so_do_legado(self):
        self.assertTrue(rm.polls_directly(rm.RemoteMode.LEGACY))
        self.assertFalse(rm.polls_directly(rm.RemoteMode.HYBRID))

    def test_broker_e_channel_sao_so_do_hibrido(self):
        self.assertFalse(rm.needs_broker(rm.RemoteMode.LEGACY))
        self.assertTrue(rm.needs_broker(rm.RemoteMode.HYBRID))
        self.assertFalse(rm.loads_channel(rm.RemoteMode.LEGACY))
        self.assertTrue(rm.loads_channel(rm.RemoteMode.HYBRID))

    def test_prazo_de_permissao_vale_nos_dois_modos(self):
        """ETAPA-B revisada: o hibrido espera o prazo como o legado, pescando pelo broker. O
        False antigo do hibrido servia ao desenho channel+OTel, aposentado pela politica da
        organizacao."""
        self.assertTrue(rm.permission_timeout_applies(rm.RemoteMode.LEGACY))
        self.assertTrue(rm.permission_timeout_applies(rm.RemoteMode.HYBRID))

    def test_so_o_hibrido_delega_ao_terminal(self):
        """E a pergunta que o dispatcher de `gatekeeper.py` fara na fase 3. Sem capacidade, aquele
        arquivo compararia o enum direto — o que este modulo existe para evitar."""
        self.assertFalse(rm.defers_to_terminal(rm.RemoteMode.LEGACY))
        self.assertTrue(rm.defers_to_terminal(rm.RemoteMode.HYBRID))

    def test_nenhuma_capacidade_responde_igual_para_os_dois(self):
        """Capacidade que nao distingue os modos nao esta separando nada — e o sinal de que a
        pergunta certa e outra."""
        for nome in self.CAPACIDADES:
            with self.subTest(nome=nome):
                fn = getattr(rm, nome)
                self.assertNotEqual(fn(rm.RemoteMode.LEGACY), fn(rm.RemoteMode.HYBRID), nome)

    def test_mapa_explicito_vence_o_congelado(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            self.assertTrue(rm.polls_directly(env={"GATEKEEPER_REMOTE_MODE": "legacy"}))
            self.assertFalse(rm.polls_directly(env={"GATEKEEPER_REMOTE_MODE": "hybrid"}))

    def test_sem_argumento_usa_o_modo_congelado(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "hybrid"}, clear=False):
            self.assertTrue(rm.needs_broker())

    def test_capacidade_e_sobre_o_modo_nao_sobre_o_canal(self):
        """Documentado no modulo: com o remoto desligado o modo continua sendo `legacy`. Quem for
        adquirir lease checa `remote_enabled()` antes."""
        self.assertTrue(rm.polls_directly(env={}))
        self.assertFalse(rm.remote_enabled({}))


class TestDegradacao(unittest.TestCase):
    def test_default_e_local(self):
        self.assertIs(hc.degraded_policy({}), hc.DegradedPolicy.LOCAL)

    def test_so_aceita_local_e_abort(self):
        self.assertEqual([p.value for p in hc.DegradedPolicy], ["local", "abort"])
        self.assertIs(hc.degraded_policy({"GATEKEEPER_HYBRID_DEGRADED_POLICY": "abort"}),
                      hc.DegradedPolicy.ABORT)

    def test_politica_desconhecida_cai_em_local(self):
        """Nao existe 'cair para o legado': isso comecaria polling direto enquanto o broker ainda
        pode deter o token, e os dois brigariam por 409. E nao existe 'aprovar'."""
        for bruto in ("legacy", "fallback", "allow", "approve", "sim", "auto"):
            with self.subTest(bruto=bruto):
                self.assertIs(hc.degraded_policy({"GATEKEEPER_HYBRID_DEGRADED_POLICY": bruto}),
                              hc.DegradedPolicy.LOCAL)


class TestAjustesDoHibrido(unittest.TestCase):
    def test_defaults(self):
        cfg = hc.hybrid_settings({})
        self.assertEqual(cfg.min_claude_version, "2.1.216")
        self.assertEqual(cfg.broker_start_timeout, 5.0)
        self.assertEqual(cfg.context_ttl, 120.0)
        self.assertEqual(cfg.update_retention, 600.0)
        self.assertIs(cfg.degraded_policy, hc.DegradedPolicy.LOCAL)

    def test_valores_do_ambiente(self):
        cfg = hc.hybrid_settings({
            "GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION": "2.2.0",
            "GATEKEEPER_HYBRID_BROKER_START_TIMEOUT": "12",
            "GATEKEEPER_HYBRID_CONTEXT_TTL": "300",
            "GATEKEEPER_HYBRID_UPDATE_RETENTION": "900",
            "GATEKEEPER_HYBRID_DEGRADED_POLICY": "abort",
        })
        self.assertEqual(cfg.min_claude_version, "2.2.0")
        self.assertEqual(cfg.broker_start_timeout, 12.0)
        self.assertEqual(cfg.context_ttl, 300.0)
        self.assertEqual(cfg.update_retention, 900.0)
        self.assertIs(cfg.degraded_policy, hc.DegradedPolicy.ABORT)

    def test_valor_ilegivel_cai_no_default(self):
        for bruto in ("abc", "", "   "):
            with self.subTest(bruto=bruto):
                cfg = hc.hybrid_settings({"GATEKEEPER_HYBRID_CONTEXT_TTL": bruto})
                self.assertEqual(cfg.context_ttl, 120.0)

    def test_infinito_e_nan_caem_no_default(self):
        """`float()` aceita os dois sem reclamar, e nenhuma comparacao de faixa os contem. Um TTL
        infinito deixaria todo contexto elegivel para sempre — ligavel ao pedido errado."""
        for bruto in ("inf", "-inf", "Infinity", "nan", "1e400"):
            with self.subTest(bruto=bruto):
                cfg = hc.hybrid_settings({"GATEKEEPER_HYBRID_CONTEXT_TTL": bruto})
                self.assertEqual(cfg.context_ttl, 120.0)

    def test_fora_da_faixa_e_grampeado_no_limite(self):
        """Os limites do `config_registry` so governam o caminho do `/config`. Quem edita o
        `settings.json` a mao passa por cima, e `HybridSettings` promete valor normalizado."""
        alto = hc.hybrid_settings({"GATEKEEPER_HYBRID_CONTEXT_TTL": "999999"})
        self.assertEqual(alto.context_ttl, 900.0)
        baixo = hc.hybrid_settings({"GATEKEEPER_HYBRID_CONTEXT_TTL": "-5"})
        self.assertEqual(baixo.context_ttl, 30.0)
        self.assertEqual(hc.hybrid_settings(
            {"GATEKEEPER_HYBRID_BROKER_START_TIMEOUT": "0"}).broker_start_timeout, 1.0)

    def test_ajustes_sao_imutaveis(self):
        cfg = hc.hybrid_settings({})
        with self.assertRaises(Exception):
            cfg.context_ttl = 1  # type: ignore[misc]


class TestDiagnostico(unittest.TestCase):
    def test_configuracao_boa_nao_gera_aviso(self):
        self.assertEqual(fachada.diagnostics({**LIGADO, "GATEKEEPER_REMOTE_MODE": "hybrid"}), [])
        self.assertEqual(fachada.diagnostics({**LIGADO}), [])

    def test_ausencia_nao_e_aviso(self):
        """Modo ausente e o default documentado, nao um erro. Avisar aqui encheria o doctor de
        ruido em toda instalacao que nunca tocou a chave."""
        self.assertEqual(fachada.diagnostics({}), [])

    def test_modo_invalido_gera_aviso_com_os_valores_aceitos(self):
        avisos = fachada.diagnostics({**LIGADO, "GATEKEEPER_REMOTE_MODE": "hibrido"})
        self.assertEqual(len(avisos), 1)
        self.assertIn("GATEKEEPER_REMOTE_MODE", avisos[0])
        self.assertIn("legacy", avisos[0])
        self.assertIn("hybrid", avisos[0])

    def test_politica_invalida_gera_aviso(self):
        avisos = fachada.diagnostics({**LIGADO, "GATEKEEPER_HYBRID_DEGRADED_POLICY": "fallback"})
        self.assertEqual(len(avisos), 1)
        self.assertIn("GATEKEEPER_HYBRID_DEGRADED_POLICY", avisos[0])
        self.assertIn("abort", avisos[0])

    def test_prazo_fora_da_faixa_gera_aviso_com_o_valor_usado(self):
        avisos = fachada.diagnostics({**LIGADO, "GATEKEEPER_HYBRID_CONTEXT_TTL": "999999"})
        self.assertEqual(len(avisos), 1)
        self.assertIn("900", avisos[0])

    def test_prazo_ilegivel_nao_e_chamado_de_fora_da_faixa(self):
        """`abc` nao esta fora da faixa, e ilegivel — e as duas coisas levam a correcoes
        diferentes. Alem disso o valor ilegivel cai no default, nao no limite."""
        avisos = fachada.diagnostics({**LIGADO, "GATEKEEPER_HYBRID_CONTEXT_TTL": "abc"})
        self.assertEqual(len(avisos), 1)
        self.assertIn("ilegivel", avisos[0])
        self.assertNotIn("fora da faixa", avisos[0])
        self.assertIn("120", avisos[0])

    def test_modo_definido_com_canal_desligado_gera_aviso(self):
        avisos = fachada.diagnostics({"GATEKEEPER_REMOTE_MODE": "hybrid"})
        self.assertEqual(len(avisos), 1)
        self.assertIn("GATEKEEPER_REMOTE", avisos[0])

    def test_nenhum_aviso_repete_o_que_o_usuario_digitou(self):
        """Variavel de configuracao e onde se cola segredo por engano, e o aviso viaja para log,
        doctor e Telegram. `suite_core.redaction` cobre alguns formatos e nao outros — chave AWS,
        senha em URL e JWT nu passariam inteiros. Nao repetir o valor fecha a classe toda, e o
        aviso continua acionavel: quem digitou sabe o que digitou.

        A primeira versao deste teste punha o segredo em `GATEKEEPER_REMOTE_TOKEN`, variavel que
        `diagnostics()` nunca le — passava por construcao mesmo se a funcao vazasse tudo."""
        segredos = (
            TOKEN_FALSO,
            "sk-ant-api03-gxY35YuoShDXNN7ILAfnKAn0J7QbfwWne",
            "AKIA1VF38N70ISAO58AJ",
            "postgres://admin:Sup3rS3cr3t@db.internal:5432/gk",
            "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.dBjftJeZ4CVPmB92K27uhbUJU1p1r",
        )
        chaves = ("GATEKEEPER_REMOTE_MODE", "GATEKEEPER_HYBRID_DEGRADED_POLICY",
                  "GATEKEEPER_HYBRID_CONTEXT_TTL")
        for chave in chaves:
            for segredo in segredos:
                with self.subTest(chave=chave, segredo=segredo[:12]):
                    avisos = fachada.diagnostics({**LIGADO, chave: segredo})
                    self.assertTrue(avisos, "%s deveria gerar aviso" % chave)
                    for aviso in avisos:
                        self.assertNotIn(segredo, aviso)
                        # Nem em pedaco: 12 caracteres de um segredo ja sao material util.
                        self.assertNotIn(segredo[:12], aviso)

    def test_valor_gigante_nao_vira_log_gigante(self):
        avisos = fachada.diagnostics({**LIGADO, "GATEKEEPER_REMOTE_MODE": "x" * 100_000})
        self.assertTrue(avisos)
        for aviso in avisos:
            self.assertLess(len(aviso), 500, "aviso longo demais para log ou para a Bot API")


class TestAmarracaoComORegistro(unittest.TestCase):
    """Os mesmos números vivem em três arquivos. Sem amarração eles divergem na primeira edição."""

    def setUp(self):
        from suite_core import config_registry
        self.reg = config_registry.SETTINGS

    def test_as_escolhas_do_registro_sao_os_membros_do_enum(self):
        self.assertEqual(tuple(self.reg["GATEKEEPER_REMOTE_MODE"].choices),
                         tuple(m.value for m in rm.RemoteMode))
        self.assertEqual(tuple(self.reg["GATEKEEPER_HYBRID_DEGRADED_POLICY"].choices),
                         tuple(p.value for p in hc.DegradedPolicy))

    def test_os_defaults_do_registro_sao_os_do_codigo(self):
        esperado = {
            "GATEKEEPER_REMOTE_MODE": rm.DEFAULT_MODE.value,
            "GATEKEEPER_HYBRID_DEGRADED_POLICY": hc.DEFAULT_DEGRADED.value,
            "GATEKEEPER_HYBRID_MIN_CLAUDE_VERSION": hc.DEFAULT_MIN_CLAUDE_VERSION,
            "GATEKEEPER_HYBRID_BROKER_START_TIMEOUT": f"{hc.BROKER_START_TIMEOUT[0]:g}",
            "GATEKEEPER_HYBRID_CONTEXT_TTL": f"{hc.CONTEXT_TTL[0]:g}",
            "GATEKEEPER_HYBRID_UPDATE_RETENTION": f"{hc.UPDATE_RETENTION[0]:g}",
        }
        for chave, valor in esperado.items():
            with self.subTest(chave=chave):
                self.assertEqual(self.reg[chave].default, valor)

    def test_as_faixas_do_registro_sao_as_do_codigo(self):
        faixas = {
            "GATEKEEPER_HYBRID_BROKER_START_TIMEOUT": hc.BROKER_START_TIMEOUT,
            "GATEKEEPER_HYBRID_CONTEXT_TTL": hc.CONTEXT_TTL,
            "GATEKEEPER_HYBRID_UPDATE_RETENTION": hc.UPDATE_RETENTION,
        }
        for chave, (_padrao, minimo, maximo) in faixas.items():
            with self.subTest(chave=chave):
                self.assertEqual(self.reg[chave].minimum, minimo)
                self.assertEqual(self.reg[chave].maximum, maximo)


class TestCongelamentoPorSessao(unittest.TestCase):
    """`GATEKEEPER_REMOTE_MODE` nao pode mudar no meio de uma sessao.

    `env_snapshot.reconcile()` traz o valor do `settings.json` para o ambiente a cada invocacao de
    hook. Sem excecao, uma troca gravada no meio da sessao valeria na chamada seguinte — com um
    long-poll legado ainda vivo segurando `FileLease("telegram-poll")` e um broker subindo para
    pescar o mesmo token. Dois `getUpdates` num token so devolvem 409 aos dois.

    `needs_restart` nao resolve: e um aviso na interface, e o caminho de escrita nao o consulta.
    Quem impede e `session_frozen`, declarado no registry e respeitado por `reconcile()`.
    """

    def test_o_modo_e_declarado_congelado_no_registro(self):
        from suite_core import config_registry
        self.assertTrue(config_registry.SETTINGS["GATEKEEPER_REMOTE_MODE"].session_frozen)

    def test_reconcile_pula_exatamente_as_chaves_congeladas(self):
        """Prova o mecanismo, nao o plumbing: roda o laco de `reconcile()` com e sem a flag e
        mostra que ela e o que decide. Assim o teste morde se alguem tirar o `continue` de
        `env_snapshot`, sem depender de como `_settings_env()` descobre o arquivo."""
        import dataclasses
        from suite_core import config_registry, env_snapshot

        arquivo = {"GATEKEEPER_REMOTE_MODE": "hybrid", "GATEKEEPER_REMOTE_TIMEOUT": "120"}
        retrato = {"GATEKEEPER_REMOTE_MODE": ("legacy",), "GATEKEEPER_REMOTE_TIMEOUT": ("60",)}

        def rodar(congelado: bool):
            ambiente = {"GATEKEEPER_REMOTE_MODE": "legacy", "GATEKEEPER_REMOTE_TIMEOUT": "60"}
            base = config_registry.SETTINGS["GATEKEEPER_REMOTE_MODE"]
            settings = dict(config_registry.SETTINGS)
            settings["GATEKEEPER_REMOTE_MODE"] = dataclasses.replace(
                base, session_frozen=congelado)
            with mock.patch.object(config_registry, "SETTINGS", settings),                  mock.patch.object(config_registry, "_settings_env", lambda: arquivo),                  mock.patch.object(env_snapshot, "read", lambda: retrato):
                alteradas = env_snapshot.reconcile(ambiente)
            return ambiente, alteradas

        # Com a flag: o modo NAO muda; a chave vizinha muda, provando que o laco rodou.
        ambiente, alteradas = rodar(True)
        self.assertEqual(ambiente["GATEKEEPER_REMOTE_MODE"], "legacy",
                         "o modo foi trocado a quente: e o caminho do 409")
        self.assertNotIn("GATEKEEPER_REMOTE_MODE", alteradas)
        self.assertEqual(ambiente["GATEKEEPER_REMOTE_TIMEOUT"], "120")
        self.assertIn("GATEKEEPER_REMOTE_TIMEOUT", alteradas)

        # Sem a flag: o modo mudaria. E a prova de que a flag e o que impede, e nao um acidente.
        ambiente, alteradas = rodar(False)
        self.assertEqual(ambiente["GATEKEEPER_REMOTE_MODE"], "hybrid")
        self.assertIn("GATEKEEPER_REMOTE_MODE", alteradas)


class TestFachada(unittest.TestCase):
    def test_exporta_o_que_o_doctor_precisa(self):
        for nome in ("diagnostics", "remote_mode", "active_mode", "hybrid_enabled",
                     "hybrid_settings", "degraded_policy", "RemoteMode"):
            with self.subTest(nome=nome):
                self.assertIn(nome, fachada.__all__)
                self.assertTrue(hasattr(fachada, nome))

    def test_all_nao_promete_o_que_nao_existe(self):
        for nome in fachada.__all__:
            with self.subTest(nome=nome):
                self.assertTrue(hasattr(fachada, nome), nome)

    def test_nao_vaza_detalhe_interno(self):
        """A superficie publica e pequena de proposito: e o que permite trocar a implementacao por
        baixo. `_bounded`, `_resolve` e `echo` sao internos."""
        for nome in ("_bounded", "_resolve", "_source", "_text", "reset_active_mode",
                     "direct_telegram_api", "default_consumer", "is_valid_consumer"):
            with self.subTest(nome=nome):
                self.assertNotIn(nome, fachada.__all__)


class TestCentralizacao(unittest.TestCase):
    """A garantia estrutural do desenho: nenhum outro arquivo interpreta a variável de modo."""

    # Catalogar não é interpretar: sem estas entradas a chave não apareceria no `/config`. A
    # lista é curta de propósito — pré-aprovar um arquivo que hoje não cita a chave abriria a
    # porta para um `if modo == hybrid` entrar ali sem o teste ver. Ela cresce quando uma fase
    # ensinar o instalador a perguntar pelo modo, e não antes.
    CATALOGOS = {
        "suite_core/config_registry.py",
        "suite_core/config_help.py",
        "suite_core/config_groups.py",
    }
    # A fachada cita `GATEKEEPER_HYBRID_*` no procedimento de remoção, ao dizer de quais arquivos
    # as chaves têm de sair. Documentar a remoção não é interpretar a variável. A isenção vale
    # SÓ para os ajustes do híbrido: pô-la em `CATALOGOS` isentaria a fachada também do teste do
    # modo, e um `if os.environ[...] == "hybrid"` dentro dela passaria batido.
    CATALOGOS_HIBRIDO = CATALOGOS | {"suite_core/remote/__init__.py"}
    RAIZES = ("suite_core", "gatekeeper", "governor", "plan_review", "scripts")

    def _fontes(self):
        for raiz in self.RAIZES:
            base = RAIZ / raiz
            if not base.is_dir():
                continue
            for caminho in base.rglob("*.py"):
                if "__pycache__" in caminho.parts or caminho.parts[-2:-1] == ("tests",):
                    continue
                # Arquivo de teste FIXA a variavel para exercitar o codigo — isso e o oposto de
                # interpreta-la por conta propria. `gatekeeper/test_gatekeeper.py` nao mora num
                # diretorio `tests/`, entao o filtro acima nao o alcanca.
                if caminho.name.startswith("test_"):
                    continue
                yield caminho
        # Glob em vez de lista fixa: `governor_barrier.py`, `governor_monitor_start.py` e
        # `manifest_bootstrap.py` moram na raiz e são exatamente o tipo de hook que uma fase
        # futura ensinaria a ler o modo. Lista fixa apodrece.
        for caminho in sorted(RAIZ.glob("*.py")):
            yield caminho

    # O invariante e sobre LER a variavel do ambiente, nao sobre citar o nome dela. `gatekeeper.py`
    # nomeia `GATEKEEPER_HYBRID_DEGRADED_POLICY` na mensagem que explica ao dono por que o hibrido
    # nao respondeu, e nomeia `GATEKEEPER_REMOTE_MODE` no comentario que diz de onde o modo vem —
    # nenhum dos dois interpreta coisa alguma. Proibir a mencao obrigaria a escrever diagnostico
    # que nao diz qual variavel conferir, que e pior que o problema.
    @staticmethod
    def _leituras(fonte: str, nome: str) -> bool:
        """Se o arquivo LE a variavel do ambiente, em qualquer dos idiomas usados no projeto."""
        return any(idioma in fonte for idioma in (
            f'getenv("{nome}', f"getenv('{nome}",
            f'environ.get("{nome}', f"environ.get('{nome}",
            f'environ["{nome}', f"environ['{nome}",
        ))

    def test_so_o_modulo_de_modo_le_a_variavel(self):
        """Varre o repositorio inteiro, nao so `suite_core/`: o dispatcher vive em
        `gatekeeper/gatekeeper.py` e governor e plan review tambem consomem o modo. Varrer um
        diretorio so daria conforto sem alcance."""
        infratores = []
        for caminho in self._fontes():
            rel = caminho.relative_to(RAIZ).as_posix()
            if rel == "suite_core/remote/mode.py" or rel in self.CATALOGOS:
                continue
            if self._leituras(caminho.read_text(encoding="utf-8", errors="replace"),
                              "GATEKEEPER_REMOTE_MODE"):
                infratores.append(rel)
        self.assertEqual(sorted(infratores), [],
                         f"leem o modo por conta propria: {sorted(infratores)}")

    def test_so_o_hybrid_config_le_os_ajustes_do_hibrido(self):
        infratores = []
        for caminho in self._fontes():
            rel = caminho.relative_to(RAIZ).as_posix()
            if rel == "suite_core/remote/hybrid_config.py" or rel in self.CATALOGOS_HIBRIDO:
                continue
            fonte = caminho.read_text(encoding="utf-8", errors="replace")
            if any(self._leituras(fonte, f"GATEKEEPER_HYBRID_{s}")
                   for s in ("DEGRADED_POLICY", "MIN_CLAUDE_VERSION", "BROKER_START_TIMEOUT",
                             "CONTEXT_TTL", "UPDATE_RETENTION")):
                infratores.append(rel)
        self.assertEqual(sorted(infratores), [],
                         f"leem ajuste do hibrido por conta propria: {sorted(infratores)}")

    def test_o_guardiao_nao_compara_o_enum_espalhado(self):
        """A outra metade do invariante: `gatekeeper.py` pode DERIVAR o modo, mas nao pode voltar a
        decidir com `if modo == ...`. O despacho e uma tabela, e as capacidades sao o resto."""
        fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        for proibido in ('REMOTE_MODE == "hybrid"', "REMOTE_MODE == 'hybrid'",
                         'REMOTE_MODE == "legacy"', "RemoteMode.HYBRID", "RemoteMode.LEGACY"):
            with self.subTest(proibido=proibido):
                # `REMOTE_HYBRID = REMOTE_MODE == "hybrid"` e a UNICA derivacao permitida, e vive
                # junto das outras constantes remotas congeladas no import.
                ocorrencias = fonte.count(proibido)
                esperado = 1 if proibido == 'REMOTE_MODE == "hybrid"' else 0
                self.assertEqual(ocorrencias, esperado, proibido)

    def test_o_hibrido_esta_confinado_a_um_arquivo_removivel(self):
        """Requisito central: remover o hibrido tem de ser apagar arquivos. `mode.py` so pode
        conter o membro do enum e o ramo de cada capacidade — o minimo irredutivel."""
        fonte = (RAIZ / "suite_core" / "remote" / "mode.py").read_text(encoding="utf-8")
        for proibido in ("DegradedPolicy", "HybridSettings", "hybrid_settings",
                         "GATEKEEPER_HYBRID_"):
            with self.subTest(proibido=proibido):
                self.assertNotIn(proibido, fonte,
                                 f"{proibido} pertence a hybrid_config.py")


if __name__ == "__main__":
    unittest.main()
