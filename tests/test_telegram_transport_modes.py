"""Transporte da Bot API: contrato do caminho direto, despacho por modo e escopo de consumidor.

O que este arquivo protege, em ordem de consequência:

  * **erro HTTP é dado, falha de transporte é exceção.** Foi o defeito que motivou o commit
    anterior a esta fase: enquanto o corpo do Telegram não chegava ao chamador, `retry_after` era
    ignorado, o `409` não encerrava o laço de polling e a varredura retentava para sempre uma
    mensagem que a Bot API já dissera não ser editável. Aqui o transporte é exercitado onde de fato
    encontra o mundo, `urllib.request.urlopen` — a única fronteira cujo contrato não inventamos;
  * **o legado não depende do broker.** Uma instalação legada nunca teve `broker_client.py`
    copiado. Se este módulo passasse a exigi-lo no import, o remoto morreria inteiro num arquivo
    que não deveria fazer falta;
  * **o híbrido nunca cai para o caminho direto.** Começar a pescar o Telegram enquanto o broker
    ainda pode deter o token é exatamente como se produzem dois `getUpdates` num token só;
  * **o consumidor não vaza para a Bot API.** É campo do protocolo local; mandá-lo ao Telegram
    seria enviar um parâmetro que a API não conhece;
  * **o nome do consumidor é público.** Ele vai para o estado do broker e para o log, então não
    pode carregar token, caminho nem comando.
"""
from __future__ import annotations

import io
import json
import os
import pathlib
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from suite_core.remote import consumer as cons  # noqa: E402
from suite_core.remote import mode as rm  # noqa: E402
from suite_core.remote import telegram_direct as td  # noqa: E402
from suite_core.remote import telegram_transport as tt  # noqa: E402

LIGADO = {"GATEKEEPER_REMOTE": "telegram"}
# Uma origem só para o fixture. O commit 56c87b9 existe porque copias de token derivaram; a
# terceira copia literal seria a proxima a derivar.
from test_remote_mode import TOKEN_FALSO  # noqa: E402

TOKEN = TOKEN_FALSO


class _Cabecalhos(dict):
    def get(self, key, default=None):
        return dict.get(self, key, default)


class _Resposta:
    def __init__(self, bruto: bytes):
        self._bruto = bruto

    def read(self):
        return self._bruto

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def _urlopen_com(status, corpo, *, registro=None):
    """`urlopen` falsificado que devolve `status`/`corpo` e registra a URL e o payload."""
    bruto = corpo if isinstance(corpo, (bytes, bytearray)) else json.dumps(corpo).encode()

    def _fake(req, timeout=None):
        if registro is not None:
            registro.append((req.full_url, json.loads(req.data.decode()), timeout))
        if status == 200:
            return _Resposta(bruto)
        raise urllib.error.HTTPError(req.full_url, status, "erro", _Cabecalhos(),
                                     io.BytesIO(bruto))
    return _fake


class TestContratoDoCaminhoDireto(unittest.TestCase):
    def _chamar(self, status, corpo, **kw):
        with mock.patch.object(urllib.request, "urlopen", _urlopen_com(status, corpo)):
            return td.direct_telegram_api("sendMessage", {"chat_id": 1}, 5, token=TOKEN, **kw)

    def test_sucesso_devolve_o_corpo(self):
        r = self._chamar(200, {"ok": True, "result": {"message_id": 42}})
        self.assertEqual(r["result"]["message_id"], 42)
        self.assertEqual(td.classify_telegram_response(r)[0], td.TG_OK)

    def test_erro_http_devolve_dict_e_nao_levanta(self):
        r = self._chamar(400, {"ok": False, "error_code": 400,
                               "description": "Bad Request: message is not modified"})
        self.assertIsInstance(r, dict)
        self.assertEqual(r["error_code"], 400)
        self.assertEqual(td.classify_telegram_response(r)[0], td.TG_BENIGN)

    def test_429_preserva_o_retry_after_do_telegram(self):
        r = self._chamar(429, {"ok": False, "error_code": 429,
                               "description": "Too Many Requests",
                               "parameters": {"retry_after": 7}})
        classe, espera = td.classify_telegram_response(r)
        self.assertEqual(classe, td.TG_RETRY)
        self.assertEqual(espera, 7.0)

    def test_409_e_conflito(self):
        r = self._chamar(409, {"ok": False, "error_code": 409,
                               "description": "Conflict: terminated by other getUpdates request"})
        self.assertEqual(td.classify_telegram_response(r)[0], td.TG_CONFLICT)

    def test_erro_irrecuperavel_e_terminal(self):
        """A varredura precisa distinguir isto para PARAR de tentar."""
        r = self._chamar(400, {"ok": False, "error_code": 400,
                               "description": "Bad Request: message to edit not found"})
        self.assertEqual(td.classify_telegram_response(r)[0], td.TG_TERMINAL)

    def test_corpo_nao_json_ainda_devolve_dict(self):
        r = self._chamar(502, b"<html>bad gateway</html>")
        self.assertIsInstance(r, dict)
        self.assertIs(r["ok"], False)
        self.assertEqual(r["error_code"], 502)
        self.assertEqual(td.classify_telegram_response(r)[0], td.TG_UNKNOWN)

    def test_falha_de_transporte_levanta(self):
        """Não houve resposta, logo não há corpo. Virar dict apagaria a diferença entre
        'o Telegram recusou' e 'a rede caiu', que é a única informação útil desse caso."""
        def _morto(req, timeout=None):
            raise urllib.error.URLError("nome nao resolvido")
        with mock.patch.object(urllib.request, "urlopen", _morto):
            with self.assertRaises(urllib.error.URLError):
                td.direct_telegram_api("sendMessage", {}, 5, token=TOKEN)

    def test_classificacao_aceita_lixo_sem_levantar(self):
        # Roda dentro de um hook de permissão: levantar aqui derruba a decisão inteira.
        for entrada in (None, [], "texto", 7):
            with self.subTest(entrada=entrada):
                self.assertEqual(td.classify_telegram_response(entrada)[0], td.TG_UNKNOWN)

    def test_token_vai_na_url_e_o_metodo_tambem(self):
        registro = []
        with mock.patch.object(urllib.request, "urlopen",
                               _urlopen_com(200, {"ok": True}, registro=registro)):
            td.direct_telegram_api("getMe", {"a": 1}, 5, token=TOKEN)
        url, payload, _ = registro[0]
        self.assertEqual(url, f"https://api.telegram.org/bot{TOKEN}/getMe")
        self.assertEqual(payload, {"a": 1})

    def test_token_vem_do_chamador_e_nao_do_ambiente(self):
        """O guardião congela `REMOTE_TOKEN` no import e os testes o substituem. Ler o ambiente
        por dentro tornaria essa substituição inerte."""
        registro = []
        with mock.patch.dict("os.environ", {"GATEKEEPER_REMOTE_TOKEN": "9999999999:DOAMBIENTE"},
                             clear=False):
            with mock.patch.object(urllib.request, "urlopen",
                                   _urlopen_com(200, {"ok": True}, registro=registro)):
                td.direct_telegram_api("getMe", {}, 5, token=TOKEN)
        self.assertIn(TOKEN, registro[0][0])
        self.assertNotIn("DOAMBIENTE", registro[0][0])


class TestTokenObrigatorio(unittest.TestCase):
    def test_token_e_keyword_only_sem_default(self):
        """Com default, `telegram_api("sendMessage", p, 15)` — a forma de tres posicionais que
        `governor/remote.py` e `plan_review/telegram.py` usam — montava `.../bot/sendMessage`, o
        Telegram respondia 404 e o laco de polling repetia de segundo em segundo ate o prazo. Erro
        de configuracao que se manifesta como lentidao e pior que o que se manifesta como erro."""
        import inspect
        for fn in (td.direct_telegram_api, tt.telegram_api):
            with self.subTest(fn=fn.__name__):
                p = inspect.signature(fn).parameters["token"]
                self.assertIs(p.kind, inspect.Parameter.KEYWORD_ONLY)
                self.assertIs(p.default, inspect.Parameter.empty)

    def test_token_malformado_nao_vira_requisicao(self):
        """Token com espaco, CRLF ou byte de controle faz `http.client` levantar `InvalidURL` —
        que nao e `OSError`, escapa da funcao e leva a URL INTEIRA, com o token, na mensagem. Um
        `.env` gravado em CRLF no Windows basta para chegar aqui."""
        def _nao_deveria(req, timeout=None):
            raise AssertionError("nao deveria ter chegado a rede")
        for ruim in ("", "   ", "111 SEGREDOAAA", "111:SEGREDO\r\nX: 1", "111:SEGREDO\x00",
                     "111:SEG/REDO", "111:SEG?redo"):
            with self.subTest(ruim=repr(ruim)):
                with mock.patch.object(urllib.request, "urlopen", _nao_deveria):
                    r = td.direct_telegram_api("sendMessage", {}, 5, token=ruim)
                self.assertIs(r["ok"], False)
                self.assertNotIn("SEGREDO", str(r))
                # `unknown`, e nao `terminal`: `terminal` viraria `ASK_UNRECOVERABLE` na
                # varredura de expiracao e queimaria o store inteiro por um erro de configuracao
                # que e global e reversivel. O laco quente que isto provoca e real, e o conserto
                # pertence ao laco.
                self.assertEqual(td.classify_telegram_response(r)[0], td.TG_UNKNOWN)


class TestTetoDeParede(unittest.TestCase):
    def test_desiste_no_teto_e_devolve_dict(self):
        """O `timeout` do `urlopen` é por operação de socket e o `getaddrinfo` roda fora dele:
        medido, um `timeout=2` retornou em 59,2s. Onde o usuário espera, o teto é este."""
        import threading
        entrou = threading.Event()

        def _lento(req, timeout=None):
            # Sinaliza ANTES de dormir: sem isto, se a órfã não fosse escalonada antes de o teto
            # estourar, o `with` sairia e ela chamaria o `urlopen` de verdade — um POST real para
            # api.telegram.org saindo de um teste unitário.
            entrou.set()
            time.sleep(30)
            raise AssertionError("o teto deveria ter desistido antes desta linha")
        inicio = time.time()
        with mock.patch.object(urllib.request, "urlopen", _lento):
            r = td.direct_telegram_api("sendMessage", {}, 30, wall_clock=1.0, token=TOKEN)
            self.assertTrue(entrou.wait(5), "a thread do teto nunca chegou ao transporte")
        decorrido = time.time() - inicio
        self.assertLess(decorrido, 5.0, f"nao respeitou o teto: {decorrido:.1f}s")
        self.assertIs(r["ok"], False)
        self.assertEqual(td.classify_telegram_response(r)[0], td.TG_UNKNOWN)

    def test_teto_nao_quebra_o_dict_de_erro(self):
        with mock.patch.object(urllib.request, "urlopen",
                               _urlopen_com(429, {"ok": False, "error_code": 429,
                                                  "description": "Too Many Requests"})):
            r = td.direct_telegram_api("sendMessage", {}, 5, wall_clock=5.0, token=TOKEN)
        self.assertEqual(r["error_code"], 429)

    def test_o_corpo_e_serializado_na_thread_do_chamador(self):
        """Serializar dentro da thread faria a orfa ler o dict do chamador depois que ele ja
        retornou — e um chamador que reaproveite o dict veria `RuntimeError: dictionary changed
        size during iteration` numa thread cujo erro ninguem mais le.

        A primeira versao deste teste comparava o payload que chegou ao `urlopen`, e passava com o
        defeito de volta: o `urlopen` e alcancado logo apos o `start()`, muito antes de o teto
        estourar, entao a mutacao nunca competia com a serializacao. Este observa QUEM serializa,
        que e a propriedade afirmada."""
        import threading
        onde = []
        real = json.dumps

        def espiao(*a, **k):
            onde.append(threading.current_thread() is threading.main_thread())
            return real(*a, **k)

        def _lento(req, timeout=None):
            time.sleep(5)
            raise AssertionError("teto deveria ter desistido")

        with mock.patch.object(td.json, "dumps", espiao):
            with mock.patch.object(urllib.request, "urlopen", _lento):
                td.direct_telegram_api("sendMessage", {"a": 1}, 30, wall_clock=0.5, token=TOKEN)
        self.assertEqual(onde, [True], f"serializou fora da thread do chamador: {onde}")

    def test_excecao_da_thread_chega_ao_chamador(self):
        """A falha é do transporte e pertence a quem chamou, não à thread daemon."""
        def _morto(req, timeout=None):
            raise urllib.error.URLError("recusada")
        with mock.patch.object(urllib.request, "urlopen", _morto):
            with self.assertRaises(urllib.error.URLError):
                td.direct_telegram_api("sendMessage", {}, 5, wall_clock=5.0, token=TOKEN)


class TestDespachoPorModo(unittest.TestCase):
    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def test_legado_vai_direto(self):
        registro = []
        with mock.patch.dict("os.environ", {**LIGADO, "GATEKEEPER_REMOTE_MODE": "legacy"},
                             clear=False):
            with mock.patch.object(urllib.request, "urlopen",
                                   _urlopen_com(200, {"ok": True}, registro=registro)):
                r = tt.telegram_api("getMe", {}, 5, token=TOKEN)
        self.assertIs(r["ok"], True)
        self.assertIn("api.telegram.org", registro[0][0])

    def test_hibrido_nunca_toca_a_bot_api_diretamente(self):
        """Se caísse para o caminho direto, começaria a pescar enquanto o broker ainda pode deter
        o token — que é exatamente como se produzem dois `getUpdates` num token só."""
        chamou_direto = []

        def _nao_deveria(req, timeout=None):
            chamou_direto.append(req.full_url)
            raise AssertionError("o hibrido nao pode falar direto com a Bot API")

        with mock.patch.dict("os.environ", {**LIGADO, "GATEKEEPER_REMOTE_MODE": "hybrid"},
                             clear=False):
            with mock.patch.object(urllib.request, "urlopen", _nao_deveria):
                with self.assertRaises(tt.RemoteTransportUnavailable):
                    tt.telegram_api("getMe", {}, 5, token=TOKEN)
        self.assertEqual(chamou_direto, [])

    def test_broker_ausente_da_erro_tipado_e_nao_generico(self):
        """Quem decide o que fazer com um híbrido degradado é a política de degradação, no
        chamador. Um erro genérico obrigaria cada chamador a adivinhar a causa."""
        with mock.patch.dict("os.environ", {**LIGADO, "GATEKEEPER_REMOTE_MODE": "hybrid"},
                             clear=False):
            with self.assertRaises(tt.RemoteTransportUnavailable) as ctx:
                tt.telegram_api("sendMessage", {}, 5, token=TOKEN)
        self.assertNotIn(TOKEN, str(ctx.exception))

    def test_o_despacho_segue_o_modo_congelado(self):
        with mock.patch.dict("os.environ", {**LIGADO, "GATEKEEPER_REMOTE_MODE": "hybrid"},
                             clear=False):
            rm.active_mode()
        # Ambiente volta ao legado, mas o processo já resolveu: continua no híbrido.
        with mock.patch.dict("os.environ", {**LIGADO, "GATEKEEPER_REMOTE_MODE": "legacy"},
                             clear=False):
            with self.assertRaises(tt.RemoteTransportUnavailable):
                tt.telegram_api("getMe", {}, 5, token=TOKEN)


class TestAssinaturaPublica(unittest.TestCase):
    def test_tres_posicionais_continuam_funcionando(self):
        """`governor/remote.py` resolve o transporte por `getattr` e chama com três posicionais, e
        há dublês de teste com exatamente essa forma."""
        import inspect
        params = list(inspect.signature(tt.telegram_api).parameters.values())
        posicionais = [p for p in params
                       if p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD]
        self.assertEqual([p.name for p in posicionais], ["method", "params", "timeout"])
        self.assertTrue(all(p.default is inspect.Parameter.empty for p in posicionais))

    def test_extras_sao_keyword_only(self):
        import inspect
        params = inspect.signature(tt.telegram_api).parameters
        for nome in ("wall_clock", "token"):
            with self.subTest(nome=nome):
                self.assertIs(params[nome].kind, inspect.Parameter.KEYWORD_ONLY)

    def test_o_direto_tem_a_mesma_forma(self):
        import inspect
        params = inspect.signature(td.direct_telegram_api).parameters
        self.assertEqual([n for n, p in params.items()
                          if p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD],
                         ["method", "params", "timeout"])


class TestLegadoNaoDependeDoBroker(unittest.TestCase):
    def test_o_modulo_importa_sem_o_pacote_do_broker(self):
        """Instalação legada nunca teve `broker_client.py` copiado. Um import no topo faria o
        remoto inteiro morrer por um arquivo que não deveria fazer falta."""
        fonte = (RAIZ / "suite_core" / "remote" / "telegram_transport.py").read_text(
            encoding="utf-8")
        topo = fonte.split("class RemoteTransportUnavailable", 1)[0]
        self.assertNotIn("from .broker_client", topo)
        self.assertNotIn("import broker_client", topo)

    def test_o_caminho_direto_nao_conhece_o_modo(self):
        """`telegram_direct` é compartilhado: no híbrido é o broker que o usa. Se ele consultasse
        o modo, o broker teria de mentir sobre o próprio modo para conseguir chamar o Telegram."""
        fonte = (RAIZ / "suite_core" / "remote" / "telegram_direct.py").read_text(encoding="utf-8")
        for proibido in ("from .mode", "needs_broker", "remote_mode", "GATEKEEPER_REMOTE"):
            with self.subTest(proibido=proibido):
                self.assertNotIn(proibido, fonte)


class TestConsumidor(unittest.TestCase):
    def test_default_carrega_o_pid(self):
        import os
        self.assertEqual(cons.current_consumer(), f"anonymous:{os.getpid()}")

    def test_o_proprio_default_e_um_rotulo_valido(self):
        # Se nao fosse, `sanitize_consumer(default_consumer())` cairia em recursao conceitual:
        # o valor de fallback seria ele mesmo rejeitado.
        self.assertTrue(cons.is_valid_consumer(cons.default_consumer()))

    def test_escopo_marca_e_restaura(self):
        anterior = cons.current_consumer()
        with cons.telegram_consumer("question:3f9a1c"):
            self.assertEqual(cons.current_consumer(), "question:3f9a1c")
        self.assertEqual(cons.current_consumer(), anterior)

    def test_escopo_aninhado_restaura_o_externo_e_nao_o_default(self):
        with cons.telegram_consumer("governor:7b2e"):
            with cons.telegram_consumer("question:1"):
                self.assertEqual(cons.current_consumer(), "question:1")
            self.assertEqual(cons.current_consumer(), "governor:7b2e")

    def test_restaura_mesmo_com_excecao(self):
        anterior = cons.current_consumer()
        with self.assertRaises(ValueError):
            with cons.telegram_consumer("plan-review-buttons:12"):
                raise ValueError("boom")
        self.assertEqual(cons.current_consumer(), anterior)

    def test_cada_thread_tem_o_seu(self):
        import threading
        vistos = {}
        pronto = threading.Barrier(2)

        def trabalhar(nome):
            with cons.telegram_consumer(nome):
                pronto.wait()
                vistos[nome] = cons.current_consumer()

        fios = [threading.Thread(target=trabalhar, args=(n,))
                for n in ("question:a", "governor:b")]
        for f in fios:
            f.start()
        for f in fios:
            f.join()
        self.assertEqual(vistos, {"question:a": "question:a", "governor:b": "governor:b"})

    def test_a_convencao_familia_id_sobrevive(self):
        for bom in ("question:3f9a1c", "governor:7b2e", "plan-review-buttons:12",
                    "config-trigger", "elicitation:ab12", "perm:a_b-1"):
            with self.subTest(bom=bom):
                self.assertEqual(cons.sanitize_consumer(bom), bom)

    def test_segredo_no_rotulo_e_descartado_inteiro(self):
        """A versao anterior recortava para o alfabeto `[A-Za-z0-9:._-]` — que e exatamente o
        alfabeto de um token do Telegram, de um `sk-ant-`, de um `ghp_` e de um `AKIA`. Ela
        devolvia o segredo intacto, e o teste que deveria pegar isso media comprimento e ausencia
        de espaco. Filtrar caractere nao separa segredo de rotulo; separar pela FORMA separa."""
        segredos = (
            "0000000000:OjwSAlU5AkojaeNcgrYLFPTFzua0GsGALGL",
            "question:0000000000:OjwSAlU5AkojaeNcgrYLFPTFzua0GsGALGL",
            "sk-ant-api03-gxY35YuoShDXNN7ILAfnKAn0J7QbfwWne",
            "ghp_aB3cD4eF5gH6iJ7kL8mN9oP0qR1sT2uV3wX4",
            "AKIA1VF38N70ISAO58AJ",
            "postgres://admin:Sup3rS3cr3t@db.internal:5432/gk",
            r"C:\Users\alguem\Documents\segredo.txt",
            "curl -H 'Authorization: Bearer abc' https://x",
            "question:a\nWARN: linha falsa",
        )
        for bruto in segredos:
            with self.subTest(bruto=bruto[:24]):
                limpo = cons.sanitize_consumer(bruto)
                self.assertTrue(limpo.startswith("anonymous:"),
                                f"nao foi descartado: {limpo!r}")
                # Nem em pedaco: doze caracteres de um segredo ja sao material util.
                self.assertNotIn(bruto[:12], limpo)

    def test_rotulo_fora_da_forma_cai_no_default(self):
        for bruto in ("", "   ", None, "---", "!!!", ":::", "Question:1", "9questions:1",
                      "a" * 25, "question:" + "b" * 17, "question:a:b"):
            with self.subTest(bruto=bruto):
                self.assertTrue(cons.sanitize_consumer(bruto).startswith("anonymous:"))

    def test_o_teto_nao_trunca_e_por_isso_nao_colide(self):
        """Truncar preservaria a familia e cortaria o id — que e justamente a parte que distingue
        duas instancias do mesmo fluxo. Dois consumidores com o mesmo rotulo compartilham cursor
        no broker, que e o defeito que o consumidor existe para impedir."""
        a = cons.sanitize_consumer("question:" + "a" * 20)
        b = cons.sanitize_consumer("question:" + "b" * 20)
        self.assertTrue(a.startswith("anonymous:"))
        self.assertEqual(a, b)   # ambos viraram o default DESTE processo, nao dois rotulos iguais
        self.assertNotEqual(cons.sanitize_consumer("question:aaaa"),
                            cons.sanitize_consumer("question:bbbb"))


class TestConsumidorNoTransporte(unittest.TestCase):
    def setUp(self):
        rm.reset_active_mode()
        self.addCleanup(rm.reset_active_mode)

    def test_o_legado_nao_manda_consumidor_para_a_bot_api(self):
        """Campo do protocolo local. A Bot API não o conhece, e mandá-lo seria enviar um
        parâmetro inventado para um servidor de terceiro."""
        registro = []
        with mock.patch.dict("os.environ", {**LIGADO, "GATEKEEPER_REMOTE_MODE": "legacy"},
                             clear=False):
            with cons.telegram_consumer("question:abc"):
                with mock.patch.object(urllib.request, "urlopen",
                                       _urlopen_com(200, {"ok": True, "result": []},
                                                    registro=registro)):
                    tt.telegram_api("getUpdates", {"offset": 3}, 5, token=TOKEN)
        _url, payload, _ = registro[0]
        self.assertEqual(payload, {"offset": 3})
        self.assertNotIn("_consumer", payload)

    def test_campo_interno_nao_sai_para_a_bot_api_nem_se_o_chamador_puser(self):
        """A garantia fica no ultimo ponto antes da rede, e nao so no despacho: assim vale tambem
        para o dia em que o broker encaminhar um payload que recebeu de fora."""
        registro = []
        with mock.patch.object(urllib.request, "urlopen",
                               _urlopen_com(200, {"ok": True}, registro=registro)):
            td.direct_telegram_api("getUpdates", {"offset": 3, "_consumer": "question:a"},
                                   5, token=TOKEN)
        _url, payload, _ = registro[0]
        self.assertEqual(payload, {"offset": 3})

    def test_o_transporte_nao_muta_o_dict_do_chamador(self):
        registro = []
        params = {"offset": 3}
        with mock.patch.dict("os.environ", {**LIGADO, "GATEKEEPER_REMOTE_MODE": "legacy"},
                             clear=False):
            with mock.patch.object(urllib.request, "urlopen",
                                   _urlopen_com(200, {"ok": True}, registro=registro)):
                tt.telegram_api("getUpdates", params, 5, token=TOKEN)
        self.assertEqual(params, {"offset": 3})


class TestParidadeComOGuardiao(unittest.TestCase):
    """As duas cópias das constantes existem enquanto a Fase 3 não liga `_tg_api` ao transporte.

    O comentário em `telegram_direct.py` afirma que os valores são os mesmos de `gatekeeper.TG_*`
    porque são comparados entre módulos. Afirmação sem teste é comentário. E a Fase 3 delega a
    FUNÇÃO, o que não obriga ninguém a unificar as CONSTANTES — a janela não fecha sozinha.
    """

    @classmethod
    def setUpClass(cls):
        import importlib.util
        import sys as _sys
        import tempfile
        # Importar `gatekeeper.py` tem efeito colateral: `_mirror_env_prefixes()` escreve dezenas
        # de `QWEN_GUARDIAN_*` no ambiente do processo, e `_reconcile_env()` le o `settings.json`
        # real. Nenhum e novidade — quatro testes da suite ja fazem `exec_module` do mesmo arquivo
        # —, mas conter aqui custa tres linhas e tira este teste da lista de coisas que dependem
        # da ordem de execucao.
        cls._tmp = tempfile.TemporaryDirectory()
        cls._env = mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": cls._tmp.name},
                                   clear=False)
        cls._env.start()
        caminho = RAIZ / "gatekeeper" / "gatekeeper.py"
        spec = importlib.util.spec_from_file_location("qg_paridade", caminho)
        cls.qg = importlib.util.module_from_spec(spec)
        # Registrar antes do `exec_module`, como os outros carregadores da suite fazem.
        _sys.modules["qg_paridade"] = cls.qg
        spec.loader.exec_module(cls.qg)

    @classmethod
    def tearDownClass(cls):
        import sys as _sys
        cls._env.stop()
        _sys.modules.pop("qg_paridade", None)
        cls._tmp.cleanup()

    def test_o_guardiao_ainda_tem_a_propria_copia(self):
        """Se a Fase 3 fizer o guardiao IMPORTAR as constantes daqui, os testes acima passam a
        comparar o objeto consigo mesmo e ficam verdes sem provar nada. Quando este teste falhar,
        a duplicacao acabou e a classe inteira cumpriu o papel — apague-a."""
        fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        self.assertIn('TG_OK = "ok"', fonte)

    def test_as_classes_de_desfecho_sao_as_mesmas(self):
        for nome in ("TG_OK", "TG_BENIGN", "TG_TERMINAL", "TG_RETRY", "TG_CONFLICT", "TG_UNKNOWN"):
            with self.subTest(nome=nome):
                self.assertEqual(getattr(td, nome), getattr(self.qg, nome), nome)

    def test_as_marcas_de_erro_sao_as_mesmas(self):
        self.assertEqual(td.BENIGN_MARKS, self.qg._TG_BENIGN_MARKS)
        self.assertEqual(td.TERMINAL_MARKS, self.qg._TG_TERMINAL_MARKS)

    def test_a_recusa_local_classifica_igual_dos_dois_lados(self):
        """O guardião não valida token nem método, então nunca produz estas descrições — mas se um
        dia produzir, os dois lados têm de concordar. Uma recusa local que fosse `terminal` de um
        lado e `unknown` do outro daria comportamentos opostos conforme o caminho: a varredura de
        expiração poda um `terminal` para sempre."""
        for marca in (td.LOCAL_BAD_TOKEN, td.LOCAL_BAD_METHOD):
            with self.subTest(marca=marca):
                resposta = {"ok": False, "error_code": None, "description": marca}
                self.assertEqual(td.classify_telegram_response(resposta),
                                 self.qg._tg_classify(resposta))

    def test_as_duas_classificacoes_concordam(self):
        casos = (
            {"ok": True, "result": {}},
            {"ok": False, "error_code": 400, "description": "Bad Request: message is not modified"},
            {"ok": False, "error_code": 400, "description": "Bad Request: message to edit not found"},
            {"ok": False, "error_code": 429, "description": "Too Many Requests",
             "parameters": {"retry_after": 7}},
            {"ok": False, "error_code": 409, "description": "Conflict"},
            {"ok": False, "error_code": 500, "description": "Internal Server Error"},
            None,
            "lixo",
        )
        for caso in casos:
            with self.subTest(caso=str(caso)[:40]):
                self.assertEqual(td.classify_telegram_response(caso), self.qg._tg_classify(caso))


class TestProcedimentoDeRemocao(unittest.TestCase):
    """O procedimento de remoção é a promessa central do trabalho. Texto que envelhece é pior que
    nenhum: quem o seguir daqui a seis fases tem de encontrar exatamente o que ele descreve."""

    # Nomes que o procedimento manda tirar de `__all__` ao remover o híbrido, e nomes que ficam.
    # A partição é o que faz o teste morder: um export novo não cai em nenhum dos dois conjuntos e
    # quebra até alguém decidir de qual lado ele está.
    CAPACIDADES_HIBRIDAS = ("hybrid_enabled", "needs_broker", "loads_channel",
                            "defers_to_terminal")
    SAEM = frozenset({
        "DegradedPolicy", "HybridSettings", "degraded_policy", "hybrid_settings",
        "RemoteTransportUnavailable", "telegram_api",
    } | set(CAPACIDADES_HIBRIDAS))
    # Sobreviventes que podem ser chamados sem argumento — é como o teste prova que nenhum deles
    # ficou prometendo algo que estoura depois da remoção.
    SEM_ARGUMENTO = frozenset({
        "polls_directly", "permission_timeout_applies", "remote_enabled", "legacy_enabled",
        "active_mode", "diagnostics", "remote_mode", "current_consumer",
        "closes_remote_message_on_local",
    })
    FICAM = frozenset({
        "RemoteMode", "active_mode", "remote_mode", "remote_enabled", "legacy_enabled",
        "polls_directly", "permission_timeout_applies", "closes_remote_message_on_local",
        "diagnostics",
        "classify_telegram_response", "current_consumer", "telegram_consumer",
        "sanitize_consumer", "TG_OK", "TG_BENIGN", "TG_TERMINAL", "TG_RETRY", "TG_CONFLICT",
        "TG_UNKNOWN",
    })

    def setUp(self):
        doc = (RAIZ / "suite_core" / "remote" / "__init__.py").read_text(encoding="utf-8")
        # Só a seção do procedimento. Buscar no arquivo inteiro acharia qualquer nome no bloco de
        # import e em `__all__` — a versão anterior deste teste passava mesmo com o passo 4
        # apagado. Os dois marcadores são afirmados: se um sumir, `split` devolve o arquivo
        # inteiro e a fatia volta a ser decorativa em silêncio.
        self.assertIn("## Remover o híbrido", doc)
        self.assertIn("O import de", doc)
        self.doc = doc.split("## Remover o híbrido", 1)[1].split("O import de", 1)[0]

    def test_os_alvos_citados_existem(self):
        for alvo in ("hybrid_config.py", "telegram_transport.py",
                     "broker_protocol.py", "broker_state.py",
                     "broker_server.py", "broker_client.py", "broker_process.py"):
            with self.subTest(alvo=alvo):
                self.assertIn(alvo, self.doc)
                self.assertTrue((RAIZ / "suite_core" / "remote" / alvo).is_file(), alvo)

    def test_os_arquivos_aposentados_nunca_aparecem(self):
        """Os três nomes são o desenho channel+OTel APOSENTADO pela ETAPA-B-20260814-01 —
        aparecer um deles é regressão de escopo, não fase nova."""
        for nome in ("otlp_json.py", "launcher.py", "shell_integration.py"):
            with self.subTest(nome=nome):
                self.assertFalse((RAIZ / "suite_core" / "remote" / nome).exists(), nome)

    def test_todo_export_esta_de_um_lado_ou_do_outro(self):
        import suite_core.remote as fachada
        nao_classificados = sorted(set(fachada.__all__) - self.SAEM - self.FICAM)
        self.assertEqual(nao_classificados, [],
                         f"export novo sem decisao de remocao: {nao_classificados}")

    def test_os_nomes_que_saem_estao_no_procedimento(self):
        import suite_core.remote as fachada
        for nome in sorted(self.SAEM):
            with self.subTest(nome=nome):
                # Entre crases, nao por substring: `telegram_api` casa dentro de
                # `direct_telegram_api` e daria o nome por citado sem que estivesse.
                self.assertIn(f"`{nome}`", self.doc,
                              f"{nome} sai mas nao esta escrito no procedimento")
                self.assertIn(nome, fachada.__all__, f"{nome} nao esta em __all__")

    def test_a_particao_nao_tem_nome_morto(self):
        """`FICAM` só é cruzado com `__all__` pelo teste de partição, que olha o que sobra. Um
        nome tirado de `__all__` e esquecido em `FICAM` passaria despercebido."""
        import suite_core.remote as fachada
        mortos = sorted((self.SAEM | self.FICAM) - set(fachada.__all__))
        self.assertEqual(mortos, [], f"na particao mas fora de __all__: {mortos}")

    def test_o_procedimento_produz_um_pacote_que_funciona(self):
        """Executa **apenas** os passos escritos, numa cópia, e chama tudo que sobrou.

        A versão anterior deste teste fazia uma edição a mais que o texto não prescrevia — tirava
        as capacidades do bloco `from .mode import (...)` — e portanto corrigia o procedimento em
        silêncio: seguir o texto à risca dava `ImportError` e o teste continuava verde. Aqui cada
        edição corresponde a um passo numerado, e nada além.
        """
        import importlib
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            raiz = pathlib.Path(tmp)
            # A ARVORE INTEIRA, nao so `suite_core/`. A versao anterior copiava apenas aquele
            # pacote e por isso era estruturalmente incapaz de ver consumidor em `governor/`,
            # `plan_review/` ou `gatekeeper/`: o procedimento podia deixa-los quebrados no import e
            # este teste ficava verde. Foi o que aconteceu — `governor/remote.py` importava
            # `telegram_api` no topo, e seguir o texto matava cinco modulos de teste.
            # `scripts` entra porque a invariante do endurecimento decide se `install.py`
            # instala: uma versao dela exigia os dois modos literais e fazia a remocao tornar a
            # suite NAO-INSTALAVEL. Sem copiar, o procedimento nao consegue provar o contrario.
            for pacote in ("suite_core", "governor", "plan_review", "scripts", "gatekeeper"):
                shutil.copytree(RAIZ / pacote, raiz / pacote,
                                ignore=shutil.ignore_patterns("__pycache__", "tests",
                                                              "test_*.py"))
            destino = raiz / "suite_core"
            remoto = destino / "remote"

            # passo 1 e 2
            (remoto / "hybrid_config.py").unlink()
            (remoto / "telegram_transport.py").unlink()

            # passo 3: o membro e as quatro capacidades, em `mode.py`
            modo = (remoto / "mode.py").read_text(encoding="utf-8")
            modo = modo.replace('    HYBRID = "hybrid"\n', "")
            # `closes_remote_message_on_local` FICA (opt-in do legado); so o ramo do HYBRID sai,
            # como o docstring de `__init__.py` prescreve — o corpo vira a leitura do env.
            modo = modo.replace(
                "    if _resolve(mode, env) is RemoteMode.HYBRID:\n        return True\n", "")
            for nome in self.CAPACIDADES_HIBRIDAS:
                i = modo.index(f"def {nome}(")
                modo = modo[:i] + modo[modo.index("\ndef ", i) + 1:]
            (remoto / "mode.py").write_text(modo, encoding="utf-8")

            # passo 4: os tres blocos de import E as quatro capacidades dentro do de `.mode`
            texto = (remoto / "__init__.py").read_text(encoding="utf-8")
            for bloco in ("from .hybrid_config import (\n    DegradedPolicy,\n"
                          "    HybridSettings,\n    degraded_policy,\n    hybrid_settings,\n)\n",
                          "from .hybrid_config import diagnostics as _hybrid_diagnostics\n",
                          "from .telegram_transport import RemoteTransportUnavailable, "
                          "telegram_api\n"):
                texto = texto.replace(bloco, "")
            for nome in self.CAPACIDADES_HIBRIDAS:
                texto = texto.replace(f"    {nome},\n", "")

            # passo 5: a parcela hibrida de `diagnostics()` e os nomes de `__all__`
            texto = texto.replace(" + _hybrid_diagnostics(env)", "")
            for nome in self.SAEM:
                texto = texto.replace(f'    "{nome}",\n', "")
            (remoto / "__init__.py").write_text(texto, encoding="utf-8")

            # passo 8c: os dois consumidores que apontam para nomes apagados
            gr = raiz / "governor" / "remote.py"
            fonte = gr.read_text(encoding="utf-8")
            fonte = fonte.replace(
                "from suite_core.remote import polls_directly, telegram_api, telegram_consumer",
                "from suite_core.remote import polls_directly, telegram_consumer"
                + chr(10)
                + "from suite_core.remote.telegram_direct import direct_telegram_api")
            fonte = fonte.replace("return telegram_api(method, params, timeout, token=token)",
                                  "return direct_telegram_api(method, params, timeout,"
                                  " token=token)")
            gr.write_text(fonte, encoding="utf-8")

            ct = raiz / "governor" / "config_trigger.py"
            fonte = ct.read_text(encoding="utf-8")
            i = fonte.index("def _offset_path():")
            j = fonte.index(chr(10) * 2, i)
            fonte = (fonte[:i] + "def _offset_path():" + chr(10)
                     + "    return suite_dir() / OFFSET_NAME" + fonte[j:])
            ct.write_text(fonte, encoding="utf-8")

            # passo 8d: o consumidor de diagnostico que aponta para a fachada
            rhp = destino / "remote_health.py"
            fonte = rhp.read_text(encoding="utf-8")
            fonte = fonte.replace(
                "from suite_core.remote import telegram_api as _compartilhado",
                "from suite_core.remote.telegram_direct import "
                "direct_telegram_api as _compartilhado")
            rhp.write_text(fonte, encoding="utf-8")

            # ── passo 8, em `gatekeeper/gatekeeper.py` ──
            import ast as _ast
            _NL = chr(10)
            gkp = raiz / "gatekeeper" / "gatekeeper.py"
            gk = gkp.read_text(encoding="utf-8")

            def _corta(fonte, nos):
                """Apaga cada no pelas suas proprias linhas, de baixo para cima."""
                linhas = fonte.splitlines(keepends=True)
                for no in sorted(nos, key=lambda n: n.lineno, reverse=True):
                    del linhas[no.lineno - 1:no.end_lineno]
                return "".join(linhas)

            arv = _ast.parse(gk)
            fora = [n for n in _ast.walk(arv)
                    if isinstance(n, (_ast.FunctionDef, _ast.ClassDef))
                    and n.name in ("_remote_ask_hybrid", "_RemoteTransportUnavailable")]
            self.assertEqual(len(fora), 2, "as duas definicoes do passo 8 tem de existir")
            # Os tres ramos `except _RemoteTransportUnavailable`. Cada `try` tem um segundo handler
            # (`Exception`), entao apagar so este nao deixa `try` sem clausula.
            ramos = [h for n in _ast.walk(arv) if isinstance(n, _ast.Try)
                     for h in n.handlers
                     if h.type is not None
                     and _ast.unparse(h.type) == "_RemoteTransportUnavailable"]
            self.assertEqual(len(ramos), 3, "os tres ramos do passo 8 tem de existir")
            gk = _corta(gk, fora + ramos)
            alvo_tab = '    "hybrid": _remote_ask_hybrid,' + _NL
            self.assertIn(alvo_tab, gk)
            gk = gk.replace(alvo_tab, "", 1)
            # A delegacao de `_tg_api`, com o caminho COMPLETO: a forma curta da `ImportError`, o
            # `except Exception: pass` a engole, e o guardiao fica permanentemente no inline.
            ini = gk.index("        from suite_core.remote import "
                           "RemoteTransportUnavailable as _RTU")
            fim = gk.index("            raise _RemoteTransportUnavailable(str(erro)) from erro")
            fim = gk.index(_NL, fim) + 1
            gk = (gk[:ini]
                  + "        from suite_core.remote.telegram_direct import direct_telegram_api"
                  + _NL
                  + "    except Exception:" + _NL
                  + "        pass" + _NL
                  + "    else:" + _NL
                  + "        return direct_telegram_api(method, params, timeout," + _NL
                  + "                                   wall_clock=wall_clock," + _NL
                  + "                                   token=REMOTE_TOKEN)" + _NL
                  + gk[fim:])
            compile(gk, "gatekeeper.py", "exec")
            self.assertNotIn("_remote_ask_hybrid", gk)
            self.assertNotIn("_RemoteTransportUnavailable", gk)
            gkp.write_text(gk, encoding="utf-8")
            # O import que a delegacao passou a usar tem de RESOLVER na arvore desidratada. Escrever
            # a forma curta (`from suite_core.remote import direct_telegram_api`) compila igual,
            # passa no `assertNotIn` igual, e e engolida pelo `except Exception: pass` de `_tg_api`
            # — o guardiao fica permanentemente no fallback inline, que e exatamente o que o passo 8
            # proibe em negrito. So executar o import revela.
            _imports_tg = [n for f in _ast.walk(_ast.parse(gk))
                           if isinstance(f, _ast.FunctionDef) and f.name == "_tg_api"
                           for n in _ast.walk(f) if isinstance(n, _ast.ImportFrom)]
            self.assertEqual(len(_imports_tg), 1, "o passo 8 deixa UM import em `_tg_api`")
            self.imports_da_delegacao = _imports_tg[0]

            salvo = list(sys.path)
            # `gatekeeper` entra aqui porque entrou no `copytree`: hoje o executor so le o arquivo
            # como texto, mas se algum passo passar a importa-lo a copia desidratada vazaria para o
            # resto da suite sem limpeza.
            prefixos = ("suite_core", "governor", "plan_review", "gatekeeper")
            guardados = {m: sys.modules.pop(m)
                         for m in [m for m in sys.modules
                                   if m.split(".")[0] in prefixos]}
            sys.path.insert(0, str(raiz))
            try:
                fachada = importlib.import_module("suite_core.remote")
                self.assertEqual(sorted(fachada.__all__), sorted(self.FICAM))
                self.assertNotIn("hybrid", [m.value for m in fachada.RemoteMode])
                # O passo 3 nao e opcional: uma capacidade esquecida em `mode.py` fica como
                # funcao morta referenciando um membro de enum que nao existe mais — nao quebra o
                # import, e por isso so um teste explicito a encontra. Por AST, e nao por texto:
                # o docstring cita `RemoteMode.HYBRID` de proposito, ao descrever a remocao.
                # Os CONSUMIDORES tem de continuar importaveis. Cinco bloqueantes desta fase
                # eram exatamente isto: seguir o texto deixava `governor.remote`,
                # `governor.monitor`, `RemoteInteractionBridge` e `config_trigger` mortos no
                # import, e cinco modulos de teste nem coletavam.
                for nome in ("governor.remote", "governor.config_trigger",
                             "plan_review.telegram"):
                    with self.subTest(consumidor=nome):
                        importlib.import_module(nome)
                # CHAMAR, nao so verificar que existe. `callable(...)` era decorativo: se o
                # executor nao trocasse o import, `governor.remote` ja teria morrido no subTest
                # acima; se trocou, o nome existe sempre. Nao distinguia nada — a mesma forma que
                # deixou a metade `config_trigger` sem guarda.
                #
                # O que falta guardar e a SEGUNDA metade do marcador de `governor/remote.py`:
                # ajustar o corpo de `_builtin_transport` para chamar `direct_telegram_api`. Sem
                # ela o modulo importa limpo e a funcao levanta `NameError` na primeira chamada —
                # e no monitor do governor ela e o UNICO transporte, com `notify()` engolindo
                # `Exception`: as notificacoes morrem em silencio absoluto.
                with self.subTest(consumidor="governor.remote._builtin_transport"):
                    gr_mod = importlib.import_module("governor.remote")
                    # O duble vai no NOME LIGADO em `governor.remote`, nao no modulo de origem: o
                    # passo 8c manda `from suite_core.remote.telegram_direct import
                    # direct_telegram_api`, que liga o nome no import, e trocar o atributo da
                    # origem depois nao alcanca o caminho vivo. E a terceira vez que este projeto
                    # tropeca nisso.
                    original = gr_mod.direct_telegram_api
                    tocou = []
                    gr_mod.direct_telegram_api = (
                        lambda *a, **k: tocou.append(k.get("token")) or {"ok": True})
                    ambiente = dict(os.environ)
                    os.environ["GATEKEEPER_REMOTE_TOKEN"] = TOKEN_FALSO
                    try:
                        self.assertTrue(
                            gr_mod._builtin_transport("getMe", {}, 5).get("ok"))
                        self.assertEqual(tocou, [TOKEN_FALSO])
                    finally:
                        gr_mod.direct_telegram_api = original
                        os.environ.clear()
                        os.environ.update(ambiente)
                # Importar NAO basta para `config_trigger`: o `from suite_core.remote import
                # needs_broker` mora dentro de `_offset_path()`, entao o import passa e so a
                # chamada estoura. Apagar essa metade do passo 8c deixava a suite verde — o
                # bloqueante da segunda rodada. Chamar e o que ve a falha.
                with self.subTest(consumidor="governor.config_trigger._offset_path"):
                    ct_mod = importlib.import_module("governor.config_trigger")
                    self.assertTrue(str(ct_mod._offset_path()).endswith("config-trigger.json"))

                # Os consumidores de DIAGNOSTICO tem de responder, nao so importar: os tres
                # importam de `suite_core.remote` dentro da funcao, entao o import passa e so a
                # chamada revela a falha. Foi o padrao dos bloqueantes das fases 4 e 5.
                with self.subTest(consumidor="remote_health.probe_remote"):
                    rh = importlib.import_module("suite_core.remote_health")
                    probe = rh.probe_remote({}, transport=lambda *a, **k: {"ok": True})
                    self.assertFalse(probe.configured)   # sem token: nao chega a rede
                with self.subTest(consumidor="_tg_api: o import da delegacao resolve"):
                    imp = self.imports_da_delegacao
                    # Pinado: o nome vem do AST de codigo que o executor gerou, entao e fixo hoje,
                    # mas sem isto uma edicao futura do executor viraria import arbitrario.
                    self.assertEqual(imp.level, 0)
                    self.assertEqual(imp.module, "suite_core.remote.telegram_direct")
                    self.assertEqual([a.name for a in imp.names], ["direct_telegram_api"])
                    mod = importlib.import_module(imp.module)
                    for alias in imp.names:
                        # `getattr`, nao `hasattr`: a falha tem de nomear o que faltou.
                        getattr(mod, alias.name)

                with self.subTest(consumidor="remote_health.make_transport"):
                    tocou = []
                    td = importlib.import_module("suite_core.remote.telegram_direct")
                    orig = td.direct_telegram_api
                    td.direct_telegram_api = (
                        lambda *a, **k: tocou.append(k.get("token")) or {"ok": True})
                    try:
                        # Delegacao REAL: sem isto o doctor volta ao fallback inline em silencio,
                        # que e o terceiro caminho direto a Bot API. E `urlopen` bloqueado, porque e
                        # justamente esse fallback que sairia para a rede se a delegacao quebrasse —
                        # o teste emitiria a requisicao antes de o assert falhar.
                        import urllib.request as _ur

                        def _sem_rede(*_a, **_k):
                            raise AssertionError("a delegacao caiu no fallback inline")

                        with mock.patch.object(_ur, "urlopen", _sem_rede):
                            self.assertTrue(
                                rh.make_transport("0000000000:X")("getMe", {}, 5).get("ok"))
                        self.assertEqual(tocou, ["0000000000:X"])
                    finally:
                        td.direct_telegram_api = orig
                with self.subTest(consumidor="health._remote_mode_items"):
                    hl = importlib.import_module("suite_core.health")
                    chaves = [i.key for i in hl._remote_mode_items({})]
                    self.assertIn("remote_mode", chaves)
                    # Sem o hibrido, as linhas dele desaparecem sozinhas.
                    self.assertEqual([c for c in chaves if c.startswith("hybrid_")], [])
                with self.subTest(consumidor="observability.checks"):
                    ob = importlib.import_module("suite_core.observability")
                    # `checks()` sonda o `<config>` com `mkdir` + `write_text` + `unlink`. Sem
                    # redirecionar, este teste escreve na instalacao VIVA do dono — o padrao de
                    # `CLAUDE_CONFIG_DIR` em tmpdir que ~10 modulos da suite ja usam.
                    with tempfile.TemporaryDirectory() as cfg:
                        with mock.patch.dict("os.environ",
                                             {"CLAUDE_CONFIG_DIR": cfg}, clear=False):
                            self.assertTrue(ob.checks())
                with self.subTest(consumidor="harden_gatekeeper"):
                    sys.path.insert(0, str(raiz / "scripts"))
                    # `pop` ANTES do import, nao so depois: `TestEndurecimentoRecusaRegressao`
                    # (arquivo anterior na ordem alfabetica) deixa o modulo REAL em `sys.modules`, e
                    # `import_module` devolveria o cacheado — a copia desidratada nunca seria
                    # exercitada numa execucao de suite inteira, so isolada.
                    sys.modules.pop("harden_gatekeeper", None)
                    try:
                        hg = importlib.import_module("harden_gatekeeper")
                        # A invariante le os modos do enum, entao com o hibrido fora ela exige so
                        # `legacy` — e `install.py` continua instalando.
                        self.assertEqual(hg._modos_conhecidos(), ("legacy",))
                        # E a invariante DE VERDADE, sobre o `gatekeeper.py` que o passo 8 produz.
                        # Afirmar so `_modos_conhecidos()` era proxy: uma versao que voltasse a
                        # exigir os dois literais deixava este teste VERDE e fazia `install.py` sair
                        # 1 com `despacho sem o modo hybrid` — a suite nao-instalavel, o defeito
                        # exato que o passo 8e documenta. `harden_text` e o que `install.py` chama.
                        endurecido = hg.harden_text(
                            (raiz / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8"))
                        compile(endurecido, "gatekeeper.py", "exec")
                    finally:
                        sys.path.remove(str(raiz / "scripts"))
                        sys.modules.pop("harden_gatekeeper", None)

                import ast
                arvore = ast.parse((remoto / "mode.py").read_text(encoding="utf-8"))
                definidas = {n.name for n in ast.walk(arvore)
                             if isinstance(n, ast.FunctionDef)}
                self.assertEqual(definidas & set(self.CAPACIDADES_HIBRIDAS), set())
                self.assertEqual([m.value for m in fachada.RemoteMode], ["legacy"])
                for nome in fachada.__all__:
                    obj = getattr(fachada, nome)
                    if nome in self.SEM_ARGUMENTO:
                        obj()      # nao pode levantar
            finally:
                for m in [m for m in sys.modules if m.split(".")[0] in prefixos]:
                    del sys.modules[m]
                sys.modules.update(guardados)
                sys.path[:] = salvo

    def test_o_passo_dos_imports_cita_o_bloco_que_e_o_erro_facil(self):
        """A cláusula sobre o bloco `from .mode import (...)` é o conserto do defeito que travou a
        terceira rodada: seguir o texto sem ela dá `ImportError` no pacote inteiro. Os quatro nomes
        aparecem nos passos 3 e 5, então nenhum outro teste percebe se esta frase sumir."""
        self.assertIn("from .mode import", self.doc)

    def test_o_passo_do_verificador_de_pacote_e_necessario(self):
        """O passo 6 manda tirar duas entradas de `verify-npm-package.js`. Ele existe porque esta
        fase as acrescentou: sem o passo, `npm run verify:package` reprova por falta de arquivo
        que a remoção apagou de propósito."""
        script = (RAIZ / "scripts" / "verify-npm-package.js").read_text(encoding="utf-8")
        for alvo in ("suite_core/remote/hybrid_config.py",
                     "suite_core/remote/telegram_transport.py"):
            with self.subTest(alvo=alvo):
                self.assertIn(alvo, script)
                self.assertIn(alvo.rsplit("/", 1)[1], self.doc)

    def test_o_procedimento_cobre_o_guardiao(self):
        """A primeira versao nao mencionava `gatekeeper.py`, e executa-la deixava dois casos
        vermelhos no harness mais uma delegacao quebrada que nenhum teste via: sem
        `telegram_transport`, `_tg_api` voltava permanentemente ao fallback inline, e o check de
        delegacao continuava verde porque so procura texto no fonte."""
        for alvo in ("gatekeeper.py", "_remote_ask_hybrid", "_REMOTE_PERMISSION_HANDLERS",
                     "direct_telegram_api", "_RemoteTransportUnavailable", "session_frozen",
                     # O caminho completo do import: `from suite_core.remote import
                     # direct_telegram_api` da ImportError engolido e fallback permanente.
                     "suite_core.remote.telegram_direct",
                     # Os marcadores do bloco do harness, e as chaves do passo 7 que faltavam.
                     "HYBRID-ONLY HARNESS CHECKS", "_MODES", "CONFIGURATION.md"):
            with self.subTest(alvo=alvo):
                self.assertIn(alvo, self.doc, f"{alvo} nao esta no procedimento")

    def test_os_alvos_do_guardiao_existem(self):
        fonte = (RAIZ / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        for alvo in ("def _remote_ask_hybrid(", "_REMOTE_PERMISSION_HANDLERS = {",
                     "class _RemoteTransportUnavailable("):
            with self.subTest(alvo=alvo):
                self.assertIn(alvo, fonte)
        # Os tres ramos existem, um por laco de polling.
        self.assertEqual(fonte.count("except _RemoteTransportUnavailable as e:"), 3)

    def test_o_passo_do_harness_aponta_para_um_bloco_autocontido(self):
        """O passo 8b manda apagar um bloco delimitado. Ele so e uma acao completa se o bloco for
        autocontido: nada dentro referenciado de fora, nada fora dependendo dele. Duas versoes
        erraram aqui — `_insp2` dentro e usado fora abortava o harness sem contagem.

        Este teste morde os dois lados: se os marcadores sumirem, se um simbolo do hibrido escapar
        do bloco, ou se um nome definido dentro passar a ser usado depois do END."""
        import re
        h = (RAIZ / "gatekeeper" / "test_gatekeeper.py").read_text(encoding="utf-8")
        self.assertIn("# >>> BEGIN HYBRID-ONLY HARNESS CHECKS >>>", self.doc)
        ini = h.index("# >>> BEGIN HYBRID-ONLY HARNESS CHECKS >>>")
        fim = h.index("# <<< END HYBRID-ONLY HARNESS CHECKS <<<")
        dentro, depois = h[ini:fim], h[fim:]

        # (a) todo simbolo que a remocao apaga esta DENTRO.
        for simbolo in ("_remote_ask_hybrid", "_RemoteTransportUnavailable",
                        '_REMOTE_PERMISSION_HANDLERS["hybrid"]'):
            with self.subTest(simbolo=simbolo, lado="dentro"):
                self.assertIn(simbolo, dentro)
            with self.subTest(simbolo=simbolo, lado="depois"):
                self.assertNotIn(simbolo, depois, f"{simbolo} escapou do bloco removivel")

        # (b) nenhum nome de topo ligado dentro e usado depois. E o que garante que apagar o bloco
        # nao deixa `NameError` — o defeito das duas versoes anteriores.
        #
        # Por AST, e nao por regex: a primeira versao desta guarda usava
        # `^(?:def |)(_\w+)\s*(?:=|\()`, que nao casa `import inspect as _insp2` — que foi
        # EXATAMENTE o defeito original. Reintroduzi-lo deixava esta guarda verde e o harness
        # abortando sem contagem. AST enxerga import, atribuicao, desempacotamento e `def`/`class`
        # sem eu ter de enumerar as formas.
        import ast

        def _nomes_ligados(alvo):
            """Nomes que o alvo LIGA. `qg.X = 1` liga nada — `qg` e leitura, nao binding; e `_` e
            descarte por convencao. Sem essa distincao a guarda acusa o modulo `qg` e o `_` de
            `for _ in ()` como se fossem vazamento."""
            if isinstance(alvo, ast.Name):
                return set() if alvo.id == "_" else {alvo.id}
            if isinstance(alvo, (ast.Tuple, ast.List)):
                return set().union(*(_nomes_ligados(e) for e in alvo.elts)) if alvo.elts else set()
            if isinstance(alvo, ast.Starred):
                return _nomes_ligados(alvo.value)
            return set()        # Attribute, Subscript: escrevem em outro objeto, nao ligam nome

        arvore = ast.parse(dentro.replace("# >>> BEGIN HYBRID-ONLY HARNESS CHECKS >>>", ""))
        ligados = set()
        for no in arvore.body:                      # so nivel de modulo
            if isinstance(no, (ast.Import, ast.ImportFrom)):
                ligados |= {(a.asname or a.name.split(".")[0]) for a in no.names}
            elif isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                ligados.add(no.name)
            elif isinstance(no, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                alvos = no.targets if isinstance(no, ast.Assign) else [no.target]
                for alvo in alvos:
                    ligados |= _nomes_ligados(alvo)
        usados_depois = {n.id for n in ast.walk(ast.parse(depois.replace(
            "# <<< END HYBRID-ONLY HARNESS CHECKS <<<", ""))) if isinstance(n, ast.Name)}
        vazando = sorted(ligados & usados_depois)
        self.assertEqual(vazando, [],
                         f"ligados no bloco removivel e usados depois: {vazando}")

    def test_a_delegacao_e_verificada_por_comportamento(self):
        """Um check de texto sobre o fonte de `_tg_api` ficava vermelho quando o passo 8 trocava o
        literal — uma mudanca correta produzindo falha. E texto nunca provou delegacao."""
        h = (RAIZ / "gatekeeper" / "test_gatekeeper.py").read_text(encoding="utf-8")
        self.assertIn("_tg_api_chega_ao_compartilhado", h)
        self.assertNotIn('"from suite_core.remote import telegram_api" in', h)

    def test_o_passo_dos_testes_nomeia_o_criterio_certo(self):
        """O critério 'as classes que importam `hybrid_config`' deixava 46 falhas: metade das
        classes que quebram referencia `RemoteMode.HYBRID` sem importar aquele módulo.

        Fatia o passo 7 antes de afirmar: o passo 8 contém os mesmos tokens, e buscar na seção
        inteira daria o critério por escrito mesmo com o passo 7 esvaziado."""
        passo7 = self.doc.split("  7. ", 1)[1].split("  8. ", 1)[0]
        self.assertIn("test_telegram_transport_modes.py", passo7)
        self.assertIn("test_remote_consumers.py", passo7)
        self.assertIn("RemoteMode.HYBRID", passo7)
        self.assertIn("GATEKEEPER_HYBRID_", passo7)

    def test_o_passo_dos_consumidores_de_diagnostico_existe(self):
        """A fase 5 acrescentou tres consumidores em `suite_core/` e uma invariante no endurecimento.
        Sem passo proprio, seguir o procedimento fazia `install.py` ABORTAR e o `doctor` morrer
        inteiro — nao um item degradado, o relatorio todo."""
        for alvo in ("remote_health.py", "make_transport", "direct_telegram_api",
                     "_remote_mode_items", "observability.py", "harden_gatekeeper.py",
                     "NAO-INSTALAVEL"):
            with self.subTest(alvo=alvo):
                self.assertIn(alvo, self.doc, f"{alvo} nao esta no procedimento")

    def test_o_passo_dos_consumidores_nomeia_os_dois_e_a_diferenca(self):
        """O passo 8c foi o unico sem pin de texto por uma rodada, e as tres mutacoes que o
        apagavam passavam verdes. Os dois consumidores tem de estar nomeados, com o caminho
        completo do import e com a distincao import-versus-chamada, que e o que decide o que o
        executor precisa fazer para ver a falha."""
        passo = self.doc.split("  8c.", 1)[1].split("  9. ", 1)[0]
        for alvo in ("governor/remote.py", "governor/config_trigger.py",
                     "suite_core.remote.telegram_direct", "_offset_path",
                     "OFFSET_NAME_HYBRID", "CHAMADA",
                     # Em negrito: o pin `"import"` solto era satisfeito pelo proprio snippet
                     # `from suite_core.remote import ...` dentro do passo, entao so a metade
                     # `CHAMADA` da distincao estava presa.
                     "**import**",
                     # A segunda metade do marcador de `governor/remote.py`: sem ela o modulo
                     # importa limpo e a funcao levanta `NameError` na primeira chamada.
                     "_builtin_transport"):
            with self.subTest(alvo=alvo):
                self.assertIn(alvo, passo, f"{alvo} nao esta no passo 8c")


if __name__ == "__main__":
    unittest.main()
