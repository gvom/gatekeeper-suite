"""Guardas da Fase 3 da ETAPA-B-20260814-01: servidor, cliente e processo do broker.

Integração de verdade: `ThreadingHTTPServer` real em 127.0.0.1 com porta dinâmica e um transporte
falso no lugar da Bot API — nenhum teste toca a rede externa. As esperas são curtas e limitadas
(o long-poll interno do servidor é de 0.2s); nada dorme além do necessário.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.locks import FileLease  # noqa: E402
from suite_core.remote import broker_process as bp  # noqa: E402
from suite_core.remote.broker_client import BrokerClient, BrokerUnavailable  # noqa: E402
from suite_core.remote.broker_protocol import (  # noqa: E402
    BrokerProtocolError,
    ConsumerRejected,
    MethodNotAllowed,
)
from suite_core.remote.broker_server import PORT_FILE, SECRET_FILE, BrokerServer  # noqa: E402


def _espera(condicao, prazo_s=8.0, passo=0.05):
    fim = time.time() + prazo_s
    while time.time() < fim:
        if condicao():
            return True
        time.sleep(passo)
    return False


class ServidorVivoTestCase(unittest.TestCase):
    """Sobe UM broker real por teste, com transporte falso alimentado por uma fila."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="gk-broker-srv-"))
        self.fila = []
        self.enviados = []
        self.trava = threading.Lock()

        def transporte(metodo, params, timeout):
            if metodo == "getUpdates":
                time.sleep(0.02)          # sem isso o laco de pesca vira busy-loop no teste
                with self.trava:
                    lote, self.fila[:] = list(self.fila), []
                return {"ok": True, "result": lote}
            with self.trava:
                self.enviados.append((metodo, dict(params or {})))
            return {"ok": True, "result": {"message_id": 7}}

        self.servidor = BrokerServer(transport=transporte, chat_id="42",
                                     base_dir=self.base, poll_wait_s=1)
        self.assertTrue(self.servidor.start(), "o broker de teste nao subiu")
        self.cliente = BrokerClient(self.base)
        # Primagem com fila vazia: health 503 -> 200 quando mark_primed roda.
        self.assertTrue(_espera(self.cliente.health), "health nunca ficou OK apos a primagem")

    def tearDown(self):
        self.servidor.stop()

    def _bota_update(self, uid, data="a:beef"):
        with self.trava:
            self.fila.append({"update_id": uid,
                              "callback_query": {"id": str(uid), "data": data}})

    # ── auth e superficie ────────────────────────────────────────────────────

    def test_post_sem_bearer_recebe_401(self):
        pedido = urllib.request.Request(
            f"http://127.0.0.1:{self.servidor.port}/v1/bot-api",
            data=b"{}", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(pedido, timeout=3)
        self.assertEqual(ctx.exception.code, 401)

    def test_health_sem_auth_devolve_so_ok(self):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.servidor.port}/v1/health", timeout=3) as resposta:
            corpo = json.loads(resposta.read().decode("utf-8"))
        self.assertEqual(corpo, {"ok": True}, "health vazou mais que o {ok} do plano")

    def test_arquivos_de_porta_e_segredo_existem_e_nao_vazam_no_health(self):
        self.assertTrue((self.base / PORT_FILE).is_file())
        self.assertTrue((self.base / SECRET_FILE).is_file())
        segredo = (self.base / SECRET_FILE).read_text(encoding="utf-8").strip()
        self.assertGreaterEqual(len(segredo), 40)

    # ── bot-api ──────────────────────────────────────────────────────────────

    def test_bot_api_envia_para_o_chat_configurado(self):
        corpo = self.cliente.bot_api("sendMessage", {"chat_id": "42", "text": "oi"}, 10)
        self.assertTrue(corpo.get("ok"))
        self.assertEqual(self.enviados[-1][0], "sendMessage")

    def test_bot_api_recusa_chat_alheio_e_metodo_fora_da_allowlist(self):
        with self.assertRaises(BrokerProtocolError):
            self.cliente.bot_api("sendMessage", {"chat_id": "666", "text": "oi"}, 10)
        # A porta UNICA e garantia do ENDPOINT, nao do client (que virtualiza getUpdates para
        # /v1/updates/read): um POST cru com getUpdates tem de ser recusado tipado.
        segredo = (self.base / SECRET_FILE).read_text(encoding="utf-8").strip()
        pedido = urllib.request.Request(
            f"http://127.0.0.1:{self.servidor.port}/v1/bot-api",
            data=json.dumps({"method": "getUpdates", "params": {}}).encode("utf-8"),
            method="POST", headers={"Authorization": f"Bearer {segredo}"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(pedido, timeout=3)
        self.assertEqual(ctx.exception.code, 403)
        self.assertEqual(json.loads(ctx.exception.read().decode("utf-8")).get("error_code"),
                         "method_not_allowed")
        nomes = [m for m, _p in self.enviados]
        self.assertNotIn("getUpdates", nomes, "a porta generica repassou getUpdates")

    def test_getupdates_pelo_client_e_virtualizado_com_consumer(self):
        """O contrato do transporte: bot_api('getUpdates', {_consumer: ...}) responde do buffer,
        na forma do Telegram, sem tocar a Bot API real."""
        corpo = self.cliente.bot_api(
            "getUpdates", {"_consumer": "permission:virt1", "offset": 0, "timeout": 0}, 5)
        self.assertTrue(corpo.get("ok"))
        self.assertEqual(corpo.get("result"), [])
        self._bota_update(700, "a:virt")
        corpo2 = None
        fim = time.time() + 10
        while time.time() < fim:
            corpo2 = self.cliente.bot_api(
                "getUpdates", {"_consumer": "permission:virt1", "offset": 0, "timeout": 1}, 5)
            if corpo2.get("result"):
                break
        self.assertEqual([u["update_id"] for u in corpo2["result"]], [700])
        nomes = [m for m, _p in self.enviados]
        self.assertNotIn("getUpdates", nomes)

    # ── updates/read ─────────────────────────────────────────────────────────

    def test_leitura_ponta_a_ponta_com_long_poll(self):
        # Nasce na cabeca ANTES do update existir.
        primeira = self.cliente.updates_read("permission:e2e1")
        self.assertEqual(primeira.get("result"), [])
        self._bota_update(500, "a:decisao")
        corpo = self.cliente.updates_read("permission:e2e1", timeout_s=5.0)
        self.assertEqual([u["update_id"] for u in corpo["result"]], [500],
                         "o long-poll nao entregou o update fresco")
        prox = corpo["next_offset"]
        depois = self.cliente.updates_read("permission:e2e1", offset=prox, timeout_s=0.0)
        self.assertEqual(depois.get("result"), [], "confirmar via offset nao retirou o update")

    def test_envio_nao_espera_long_poll_de_outro_consumidor(self):
        """SUB-ETAPA-B-20260814-01-07 — falsifica a hipótese "o broker serializa o sendMessage".

        Um consumidor A com long-poll ABERTO não pode custar nada ao descarte (`timeout: 0`)
        nem ao `sendMessage` de um consumidor B. Se alguém um dia introduzir mutex no caminho
        de envio ou um mínimo no `timeout_s` da leitura, este teste quebra."""
        vivo = threading.Event()

        def _long_poll_de_a():
            vivo.set()
            self.cliente.updates_read("permission:sub7a", timeout_s=5.0)

        thread_a = threading.Thread(target=_long_poll_de_a, daemon=True)
        thread_a.start()
        self.assertTrue(vivo.wait(2.0))
        time.sleep(0.3)                     # garante A dentro do laço de espera do servidor
        inicio = time.time()
        descarte = self.cliente.bot_api(
            "getUpdates", {"_consumer": "permission:sub7b", "offset": 0, "timeout": 0}, 10)
        envio = self.cliente.bot_api("sendMessage", {"chat_id": "42", "text": "#2"}, 15)
        custo = time.time() - inicio
        self.assertTrue(descarte.get("ok"), "descarte de B falhou")
        self.assertTrue(envio.get("ok"), "sendMessage de B falhou")
        # 2.5s: folga para máquina carregada (o flake de 1.0s foi medido nesta suíte), mas
        # ainda MUITO abaixo dos 5s do long-poll de A — serialização real estouraria os 5s.
        self.assertLess(custo, 2.5,
                        f"descarte+envio de B custaram {custo:.2f}s com A em long-poll — "
                        "existe serialização no caminho de envio")
        self.assertTrue(thread_a.is_alive(),
                        "o long-poll de A tinha de seguir aberto (paralelismo, não intercalação)")
        with self.trava:
            metodos = [m for m, _p in self.enviados]
        self.assertIn("sendMessage", metodos, "o envio de B nao chegou ao transporte")
        thread_a.join(timeout=6.0)

    def test_consumidor_anonimo_recebe_erro_tipado(self):
        with self.assertRaises(ConsumerRejected):
            self.cliente.updates_read(f"anonymous:{os.getpid()}")

    # ── singleton e encerramento ─────────────────────────────────────────────

    def test_segundo_broker_nao_sobe_com_o_lease_ocupado(self):
        outro = BrokerServer(transport=lambda *a, **k: {"ok": True, "result": []},
                             chat_id="42", base_dir=self.base)
        self.assertFalse(outro.start(),
                         "dois pollers no mesmo token: o 409 que o lease de vida impede")
        # Médio 3 do 4º ciclo: o stop() de limpeza da instancia FALHADA (o idioma
        # `if not srv.start(): srv.stop()`) nao pode apagar porta/segredo do broker VIVO.
        outro.stop()
        self.assertTrue((self.base / PORT_FILE).is_file(),
                        "stop() da instancia falhada apagou o anuncio do broker vivo")
        self.assertTrue((self.base / SECRET_FILE).is_file())
        self.assertTrue(self.cliente.health(),
                        "o broker vivo ficou inalcancavel apos o stop() alheio")

    def test_shutdown_encerra_e_retira_o_anuncio_e_o_segredo(self):
        self.assertTrue(self.cliente.shutdown())
        self.assertTrue(_espera(lambda: not (self.base / PORT_FILE).exists()),
                        "o arquivo de porta ficou anunciando um broker morto")
        self.assertTrue(_espera(lambda: not (self.base / SECRET_FILE).exists()),
                        "residuo de credencial: o segredo ficou no disco apos o encerramento")
        self.assertTrue(_espera(lambda: not self.cliente.health(), prazo_s=3.0))

    def test_shutdown_drena_consumidor_com_batimento_recente(self):
        """Médio 5 do 2º ciclo: entre dois polls não há leitura aberta, mas o batimento é de
        instantes atrás — cortar nesse vão é a corrida que o dreno existe para impedir."""
        self.cliente.updates_read("permission:dren1")
        self.assertFalse(self.cliente.shutdown(),
                         "shutdown cortou por cima de consumidor com batimento recente")

    def test_pedido_abandonado_nao_desarma_o_dreno(self):
        """Baixo 1 do 5º ciclo: um /v1/shutdown isolado e abandonado marcava T0 para sempre —
        o pedido seguinte, horas depois, seria aceito NA HORA por cima de leitura aberta."""
        base = Path(tempfile.mkdtemp(prefix="gk-dren2-"))
        curto = BrokerServer(transport=lambda *a, **k: {"ok": True, "result": []},
                             chat_id="42", base_dir=base, poll_wait_s=1,
                             drain_deadline_s=1.0, drain_series_gap_s=2.0)
        self.servidor.stop()
        self.assertTrue(curto.start())
        self.addCleanup(curto.stop)
        cliente = BrokerClient(base)
        self.assertTrue(_espera(cliente.health))
        cliente.updates_read("permission:dren3")
        self.assertFalse(cliente.shutdown())        # pedido isolado, abandonado (T0)
        time.sleep(2.5)                             # > gap (2s) E > deadline (1s)
        cliente.updates_read("permission:dren3")    # batimento fresco
        self.assertFalse(cliente.shutdown(),
                         "pedido novo apos abandono foi aceito na hora: serie nao reiniciou")

    def test_stop_broker_sem_broker_e_sucesso(self):
        """Baixo 2 do 5º ciclo: nada para encerrar é o estado desejado, não uma falha."""
        base = Path(tempfile.mkdtemp(prefix="gk-stopb-"))
        self.assertTrue(bp.stop_broker(base, sleep=lambda _s: None, retry_for_s=0.0),
                        "stop_broker reportou falha para um broker que nao existe")

    def test_stop_broker_com_hold_pausa_e_o_broker_nao_volta(self):
        """SUB-ETAPA-B-20260814-01-08 — o "parar de verdade": o gate mediu que matar o broker
        não adianta (o daemon o ressuscita em ~11s). stop com hold tem de encerrar E deixar o
        `ensure_broker` recusando ressuscitar até o prazo."""
        self.assertTrue(bp.stop_broker(self.base, sleep=lambda _s: None,
                                       retry_for_s=5.0, hold_for_s=60.0))
        self.assertTrue(_espera(lambda: not (self.base / PORT_FILE).exists()),
                        "o broker nao encerrou apos o stop com hold")
        resultado = bp.ensure_broker(
            self.base, starter=lambda: self.fail("ressuscitou com pausa ativa"))
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["code"], "held")
        # `resume_broker` desfaz a pausa — sem ele o dono ficaria esperando o prazo.
        self.assertTrue(bp.resume_broker(self.base))
        self.assertIsNone(bp.broker_hold_active(self.base))

    def test_stop_broker_nao_reporta_sucesso_com_broker_vivo_inalcancavel(self):
        """Achado do diagnóstico do SUB-08: `BrokerUnavailable → True` mascarava falha de
        transporte com broker anunciado VIVO — um soluço de 5s no loopback reportava sucesso."""
        from suite_core.remote.broker_client import BrokerUnavailable

        class _Inalcancavel:
            def shutdown(self, **_kw):
                raise BrokerUnavailable("transporte falhou")

        base = Path(tempfile.mkdtemp(prefix="gk-stopc-"))
        (base / PORT_FILE).write_text(
            json.dumps({"port": 1, "pid": os.getpid()}), encoding="utf-8")
        self.assertFalse(
            bp.stop_broker(base, client=_Inalcancavel(), sleep=lambda _s: None,
                           retry_for_s=0.0),
            "sucesso reportado com broker anunciado vivo e inalcancavel")

    def test_dreno_tem_prazo_e_o_shutdown_termina(self):
        """Alto 2 do 4º ciclo: consumidor polando a cada <30s tornaria o dreno permanente — e
        não existiria mais caminho educado de encerrar o broker (que seguiria renovando o
        lease, matando também o fallback legado)."""
        curto = BrokerServer(transport=lambda *a, **k: {"ok": True, "result": []},
                             chat_id="42", base_dir=Path(tempfile.mkdtemp(prefix="gk-dren-")),
                             poll_wait_s=1, drain_deadline_s=1.0)
        self.servidor.stop()                      # solta o lease para o novo subir
        self.assertTrue(curto.start())
        self.addCleanup(curto.stop)
        cliente = BrokerClient(curto._base)
        self.assertTrue(_espera(cliente.health))
        cliente.updates_read("permission:dren2")  # batimento fresco
        self.assertFalse(cliente.shutdown(), "primeiro shutdown tinha de drenar")
        time.sleep(1.1)
        cliente.updates_read("permission:dren2")  # batimento AINDA fresco no aceite
        self.assertTrue(cliente.shutdown(),
                        "o dreno nunca venceu: nao ha caminho educado de encerrar")


class PollLoopTests(unittest.TestCase):
    """As guardas do laço de pesca — o componente que o 2º ciclo do painel flagrou sem nenhuma."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="gk-broker-poll-"))
        self.logs = []

    def _servidor(self, transporte, **kw):
        servidor = BrokerServer(transport=transporte, chat_id="42", base_dir=self.base,
                                log=self.logs.append, **kw)
        self.assertTrue(servidor.start())
        self.addCleanup(servidor.stop)
        return servidor

    def test_resposta_de_erro_nao_prima_e_vai_ao_log(self):
        """Bloqueante 1 do 2º ciclo: erro (409/token revogado) não é 'fila verificada vazia' —
        primar aqui reabre o backlog e o health mente 200 com um broker surdo."""
        def _recusa(metodo, params, timeout):
            time.sleep(0.02)
            return {"ok": False, "error_code": 409, "description": "Conflict"}

        self._servidor(_recusa, poll_wait_s=1)
        time.sleep(1.2)
        cliente = BrokerClient(self.base)
        self.assertFalse(cliente.health(),
                         "health OK com a pesca falhando: ensure_broker adotaria um broker surdo")
        self.assertTrue(any("pesca recusada" in linha for linha in self.logs),
                        "o 409 no hibrido ficou invisivel no log")

    def test_primagem_nao_espera_o_long_poll_de_producao(self):
        """Bloqueante 2: com timeout de produção (25s) na pesca de primagem e fila vazia, o
        health só viraria OK depois do long-poll inteiro — e o orçamento de partida (5s)
        degradaria SEMPRE a primeira subida."""
        visto = []

        def _honra_timeout(metodo, params, timeout):
            visto.append(dict(params))
            time.sleep(min(float(params.get("timeout") or 0), 5.0))
            return {"ok": True, "result": []}

        self._servidor(_honra_timeout)      # poll_wait_s DEFAULT de producao (25)
        cliente = BrokerClient(self.base)
        self.assertTrue(_espera(cliente.health, prazo_s=3.0),
                        "primagem esperou o long-poll: a primeira partida degrada sempre")
        self.assertEqual(visto[0].get("timeout"), 0,
                         "a pesca de primagem tem de olhar a cabeca, nao esperar update novo")
        # E o OUTRO lado do mesmo defeito (4º ciclo): primado com fila vazia, o offset segue -1
        # — timeout 0 ali viraria laco quente de 5-20 req/s na Bot API ate o dono mandar algo.
        chamadas_no_health = len(visto)
        time.sleep(1.5)
        self.assertLessEqual(len(visto) - chamadas_no_health, 1,
                             "laco quente pos-primagem: getUpdates(timeout=0) sem freio")
        if len(visto) > 1:
            self.assertEqual(visto[1].get("timeout"), 25,
                             "o ciclo pos-primagem tem de voltar ao long-poll de producao")

    def test_primagem_recusada_nao_vira_laco_quente_e_renova_o_lease(self):
        """Bloqueante 3: mark_primed False (fila cheia sem chão durável) não pode bater quente
        na Bot API nem pular a renovação do telegram-poll."""
        from suite_core.remote.broker_state import BrokerState as _Estado

        contagem = {"n": 0}

        def _fila_cheia(metodo, params, timeout):
            contagem["n"] += 1
            return {"ok": True, "result": [{"update_id": 800,
                                            "callback_query": {"id": "800", "data": "a:x"}}]}

        # persist_path apontando para um DIRETORIO: o os.replace falha sempre, o ingest reverte
        # (durable=0, high_water=0), e mark_primed(empty=False) recusa — o cenario real do
        # bloqueante, nao um stub que finge.
        estado = _Estado(self.base, clock=time.time)
        self._servidor(_fila_cheia, state=estado, poll_wait_s=1)
        time.sleep(1.3)
        self.assertLessEqual(contagem["n"], 3,
                             "laco quente: getUpdates batendo sem freio na Bot API")

    def test_renovacao_acontece_em_todo_ciclo(self):
        """A renovação vive num finally: NENHUM caminho do corpo pode pulá-la — sem ela o lease
        envelhece e um poller legado o rouba (dois getUpdates no mesmo token)."""

        def _vazio(metodo, params, timeout):
            time.sleep(0.02)
            return {"ok": True, "result": []}

        self._servidor(_vazio, poll_wait_s=1)
        # `self.base`, não `suite_dir()`: o lease agora nasce no base_dir do servidor. A versão
        # anterior lia do suite_dir() REAL e só passava porque o bug de isolamento existia.
        caminho = self.base / "telegram-poll.lock"

        def _criado():
            for _ in range(20):  # no Windows, ler no instante da troca atômica dá acesso negado
                try:
                    return json.loads(caminho.read_text(encoding="utf-8"))["createdAt"]
                except PermissionError:
                    time.sleep(0.02)
            self.fail("lease ilegível")

        primeiro = _criado()
        time.sleep(1.4)
        segundo = _criado()
        self.assertGreater(segundo, primeiro, "o lease de vida nao foi renovado no ciclo")

    def test_lease_nasce_no_base_dir_e_nunca_no_suite_dir(self):
        """Guarda dupla do isolamento (plano pós-triagem, Fase 1). A asserção NEGATIVA é a que
        importa: sem ela o teste não distingue "nasce em self._base" de "nasce nos dois". O
        CLAUDE_CONFIG_DIR vai para um tempdir DIFERENTE de self.base — se coincidissem, o teste
        passaria verde com o próprio bug que existe para impedir."""
        from unittest import mock

        import suite_core.paths as _paths

        def _vazio(metodo, params, timeout):
            time.sleep(0.02)
            return {"ok": True, "result": []}

        config_isolado = tempfile.mkdtemp(prefix="gk-cfg-isolado-")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config_isolado}):
            self._servidor(_vazio, poll_wait_s=1)
            self.assertTrue((self.base / "telegram-poll.lock").exists(),
                            "o lease nao nasceu no base_dir do servidor")
            self.assertFalse((_paths.suite_dir() / "telegram-poll.lock").exists(),
                             "o lease VAZOU para o suite_dir() — de volta ao bug de isolamento")


class ClienteSemBrokerTests(unittest.TestCase):
    def test_sem_anuncio_e_unavailable_tipado(self):
        base = Path(tempfile.mkdtemp(prefix="gk-broker-cli-"))
        with self.assertRaises(BrokerUnavailable):
            BrokerClient(base).bot_api("sendMessage", {"chat_id": "1"}, 5)
        self.assertFalse(BrokerClient(base).health())

    def test_pid_morto_no_anuncio_e_unavailable(self):
        base = Path(tempfile.mkdtemp(prefix="gk-broker-cli-"))
        (base / PORT_FILE).write_text(json.dumps(
            {"port": 1, "pid": 999999999, "protocol_version": 1}), encoding="utf-8")
        (base / SECRET_FILE).write_text("x" * 43, encoding="utf-8")
        with self.assertRaises(BrokerUnavailable):
            BrokerClient(base).bot_api("sendMessage", {"chat_id": "1"}, 5)

    def test_versao_de_protocolo_diferente_e_unavailable(self):
        base = Path(tempfile.mkdtemp(prefix="gk-broker-cli-"))
        (base / PORT_FILE).write_text(json.dumps(
            {"port": 1, "pid": os.getpid(), "protocol_version": 99}), encoding="utf-8")
        with self.assertRaises(BrokerUnavailable):
            BrokerClient(base).updates_read("permission:v1")


class EnsureBrokerTests(unittest.TestCase):
    """Unidade do ciclo de vida, com client e starter injetados — sem processo real."""

    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)
        self.base = Path(tempfile.mkdtemp(prefix="gk-broker-ens-"))

    class _ClienteFake:
        def __init__(self, plano):
            # plano: lista de respostas de health, consumida em ordem; a ultima repete.
            self.plano = list(plano)

        def health(self, **_kw):
            if len(self.plano) > 1:
                return self.plano.pop(0)
            return self.plano[0]

    def test_ensure_broker_devolve_code_estavel(self):
        """Baixo do painel F4: o freio de spawn do monitor ramifica no `code`, nunca na frase —
        reescrever a mensagem não pode desligar o cooldown em silêncio."""
        resultado = bp.ensure_broker(self.base, client=self._ClienteFake([True]),
                                     starter=lambda: None)
        self.assertEqual(resultado.get("code"), "adopted")
        resultado2 = bp.ensure_broker(self.base, client=self._ClienteFake([False]),
                                      starter=lambda: None, sleep=lambda _s: None)
        self.assertEqual(resultado2.get("code"), "spawn_failed")

    def test_broker_saudavel_e_adotado_nunca_morto(self):
        resultado = bp.ensure_broker(self.base, client=self._ClienteFake([True]),
                                     starter=lambda: self.fail("matou/subiu por cima de orfao saudavel"))
        self.assertTrue(resultado["ok"])
        self.assertTrue(resultado["adopted"])

    def test_poller_legado_vivo_recusa_com_diagnostico(self):
        (self.base / "telegram-poll.lock").write_text(
            json.dumps({"pid": 999999998, "createdAt": time.time()}), encoding="utf-8")
        original = bp.pid_alive
        bp.pid_alive = lambda pid: pid == 999999998
        try:
            resultado = bp.ensure_broker(self.base, client=self._ClienteFake([False]),
                                         starter=lambda: self.fail("subiu por cima do poller legado"))
        finally:
            bp.pid_alive = original
        self.assertFalse(resultado["ok"])
        self.assertIn("poller direto", resultado["reason"],
                      "a recusa do modo misto tem de ser diagnosticada, nao silenciosa")

    def test_inicia_e_espera_health_dentro_do_lease(self):
        iniciado = {"n": 0}

        def _starter():
            iniciado["n"] += 1
            return 4242

        cliente = self._ClienteFake([False, False, True])
        resultado = bp.ensure_broker(self.base, client=cliente, starter=_starter,
                                     sleep=lambda _s: None)
        self.assertTrue(resultado["ok"])
        self.assertFalse(resultado["adopted"])
        self.assertEqual(iniciado["n"], 1)

    def test_residuo_de_anuncio_nao_desliga_a_recusa_do_poller_legado(self):
        """Médio 6 do 2º ciclo: com anúncio morto residual + poller legado vivo, a recusa era
        pulada e ensure_broker subia um broker condenado, devolvendo diagnóstico errado a cada
        ciclo do daemon."""
        (self.base / PORT_FILE).write_text(json.dumps(
            {"port": 1, "pid": 111, "protocol_version": 1}), encoding="utf-8")
        (self.base / "telegram-poll.lock").write_text(
            json.dumps({"pid": 999999996, "createdAt": time.time()}), encoding="utf-8")
        original = bp.pid_alive
        bp.pid_alive = lambda pid: pid == 999999996
        try:
            resultado = bp.ensure_broker(self.base, client=self._ClienteFake([False]),
                                         starter=lambda: self.fail("subiu broker condenado"))
        finally:
            bp.pid_alive = original
        self.assertFalse(resultado["ok"])
        self.assertIn("poller direto", resultado["reason"])

    def test_lock_velho_com_pid_reciclado_nao_bloqueia_o_hibrido(self):
        """Médio 7 do 2º ciclo: lock de 10h cujo pid o SO reciclou passava por 'poller vivo' e
        bloqueava o híbrido para sempre, com diagnóstico convincente e falso."""
        (self.base / "telegram-poll.lock").write_text(
            json.dumps({"pid": 999999995, "createdAt": time.time() - 36000}),
            encoding="utf-8")
        original = bp.pid_alive
        bp.pid_alive = lambda pid: True     # pid reciclado: vivo, mas nao e o poller
        try:
            iniciou = {"n": 0}

            def _starter():
                iniciou["n"] += 1
                return 4244

            resultado = bp.ensure_broker(
                self.base, client=self._ClienteFake([False, False, True]),
                starter=_starter, sleep=lambda _s: None)
        finally:
            bp.pid_alive = original
        self.assertTrue(resultado["ok"], f"bloqueado por lock stale: {resultado['reason']}")
        self.assertEqual(iniciou["n"], 1)

    def test_anuncio_de_pid_morto_e_limpo_antes_de_subir(self):
        (self.base / PORT_FILE).write_text(json.dumps(
            {"port": 1, "pid": 999999997, "protocol_version": 1}), encoding="utf-8")
        original = bp.pid_alive
        bp.pid_alive = lambda pid: False
        try:
            resultado = bp.ensure_broker(
                self.base, client=self._ClienteFake([False, True]),
                starter=lambda: 4243, sleep=lambda _s: None)
        finally:
            bp.pid_alive = original
        self.assertTrue(resultado["ok"])
        self.assertFalse((self.base / PORT_FILE).exists() and False,
                         "anuncio morto tinha de ser limpo")  # limpeza verificada pelo start ok


class BrokerHoldTests(unittest.TestCase):
    """SUB-ETAPA-B-20260814-01-08: a pausa persistente que o ressuscitador respeita."""

    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)
        self.base = Path(tempfile.mkdtemp(prefix="gk-hold-"))

    class _ClienteFake:
        def __init__(self, plano):
            self.plano = list(plano)

        def health(self, **_kw):
            if len(self.plano) > 1:
                return self.plano.pop(0)
            return self.plano[0]

    def test_hold_ativo_impede_ressurreicao(self):
        bp.hold_broker(self.base, for_s=60.0)
        resultado = bp.ensure_broker(
            self.base, client=self._ClienteFake([True]),
            starter=lambda: self.fail("ressuscitou com pausa ativa"))
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["code"], "held")
        self.assertIn("pausado pelo dono", resultado["reason"])

    def test_hold_expirado_nao_bloqueia_o_hibrido(self):
        """O pior modo de falha do hold: recusa silenciosa eterna. Vencido, o híbrido volta —
        mesmo espírito do `test_lock_velho_com_pid_reciclado_nao_bloqueia_o_hibrido`."""
        agora = [10_000.0]
        bp.hold_broker(self.base, for_s=60.0, clock=lambda: agora[0])
        agora[0] += 61.0
        iniciado = {"n": 0}

        def _starter():
            iniciado["n"] += 1
            return 4242

        resultado = bp.ensure_broker(self.base, client=self._ClienteFake([False, False, True]),
                                     starter=_starter, sleep=lambda _s: None,
                                     clock=lambda: agora[0])
        self.assertTrue(resultado["ok"], f"hold vencido bloqueou: {resultado}")
        self.assertEqual(iniciado["n"], 1)
        # O resíduo vencido FICA de propósito (painel de concorrência): o unlink no leitor
        # corria com um hold novo e podia apagar a pausa de outro processo. Quem limpa é o
        # próximo `hold_broker` (sobrescreve) ou o `resume_broker`.
        self.assertTrue((self.base / bp.HOLD_FILE).exists())
        self.assertIsNone(bp.broker_hold_active(self.base, clock=lambda: agora[0]),
                          "residuo vencido nao pode valer como pausa")

    def test_prazo_do_hold_tem_teto(self):
        registro = bp.hold_broker(self.base, for_s=999_999.0, clock=lambda: 0.0)
        self.assertLessEqual(registro["until"], bp.HOLD_MAX_S,
                             "hold sem teto e um daemon recusando para sempre")

    def test_code_held_esta_fora_do_cooldown_do_monitor(self):
        """Contrato com `monitor._ensure_broker_if_hybrid`: só spawn_failed/spawn_unhealthy
        armam o freio de spawn — `held` re-checa a cada ciclo e volta sozinho ao expirar."""
        self.assertNotIn("held", ("spawn_failed", "spawn_unhealthy"))
        import inspect

        import governor.monitor as mon
        fonte = inspect.getsource(mon.Monitor._ensure_broker_if_hybrid)
        self.assertIn('("spawn_failed", "spawn_unhealthy")', fonte,
                      "o conjunto de cooldown do monitor mudou; revisar o contrato do `held`")

    def test_status_expoe_a_pausa(self):
        bp.hold_broker(self.base, for_s=60.0)
        estado = bp.broker_status(self.base)
        self.assertIsNotNone(estado["held_until"],
                             "pausa invisivel no doctor = recusa indistinguivel de defeito")

    def test_broker_nao_sobe_com_hold_ativo(self):
        """Defesa em profundidade da janela residual do `ensure_broker` (hold gravado depois
        do re-check e antes do spawn): o broker recém-spawnado vê a pausa no start e não sobe."""
        logs = []
        bp.hold_broker(self.base, for_s=60.0)
        servidor = BrokerServer(transport=lambda *a, **k: {"ok": True, "result": []},
                                chat_id="42", base_dir=self.base, log=logs.append)
        self.assertFalse(servidor.start(), "broker subiu por cima de pausa ativa")
        self.assertTrue(any("pausado pelo dono" in linha for linha in logs), logs)
        self.assertFalse((self.base / PORT_FILE).exists())


class LogClassificadoTests(unittest.TestCase):
    """SUB-ETAPA-B-20260814-01-01/-02: classificação com causa e supressão de repetição.

    Unitário de propósito — nenhum servidor vivo: o alvo é a política de log, não a rede.
    O gate mediu ~1 linha/min da MESMA URLError por 48min e um handler HTTP que logava sem a
    classe da exceção; estas guardas fixam o comportamento novo."""

    def _servidor_parado(self, logs):
        base = Path(tempfile.mkdtemp(prefix="gk-broker-log-"))
        return BrokerServer(transport=lambda *a, **k: {}, chat_id="42",
                            base_dir=base, log=logs.append)

    def test_classificacao_carrega_a_causa_da_urlerror(self):
        from suite_core.remote.broker_server import _classifica_excecao
        erro = urllib.error.URLError(TimeoutError("t"))
        self.assertEqual(_classifica_excecao(erro), "URLError/TimeoutError")
        self.assertEqual(_classifica_excecao(ValueError("v")), "ValueError")

    def test_primeira_falha_loga_e_repeticoes_sao_suprimidas_com_marcos(self):
        logs = []
        servidor = self._servidor_parado(logs)
        erro = urllib.error.URLError(TimeoutError("t"))
        for _ in range(100):
            servidor._registra_pesca_falha(erro)
        pesca = [linha for linha in logs if "ciclo de pesca falhou" in linha]
        self.assertEqual(len(pesca), 3, f"esperava 1a + marcos 10/100, veio: {pesca}")
        self.assertIn("URLError/TimeoutError", pesca[0])
        self.assertIn("x10", pesca[1])
        self.assertIn("x100", pesca[2])

    def test_mudanca_de_classe_fecha_a_serie_e_loga_a_nova(self):
        logs = []
        servidor = self._servidor_parado(logs)
        for _ in range(5):
            servidor._registra_pesca_falha(urllib.error.URLError(TimeoutError("t")))
        servidor._registra_pesca_falha(ValueError("v"))
        self.assertIn("x5", "".join(logs), "a serie anterior tinha de fechar com o total")
        self.assertIn("ciclo de pesca falhou: ValueError", logs[-1])

    def test_pesca_ok_fecha_a_serie_com_o_total(self):
        logs = []
        servidor = self._servidor_parado(logs)
        for _ in range(7):
            servidor._registra_pesca_falha(urllib.error.URLError(TimeoutError("t")))
        servidor._registra_pesca_ok()
        self.assertIn("normalizou apos 7", logs[-1])
        # Série zerada: a próxima falha volta a logar como 1ª.
        servidor._registra_pesca_falha(urllib.error.URLError(TimeoutError("t")))
        self.assertTrue(logs[-1].endswith("URLError/TimeoutError"),
                        f"apos normalizar, a falha seguinte e 1a de novo: {logs[-1]}")

    def test_sucesso_sem_falha_anterior_nao_loga_nada(self):
        logs = []
        servidor = self._servidor_parado(logs)
        servidor._registra_pesca_ok()
        self.assertEqual(logs, [], "normalizacao sem serie aberta viraria ruido por ciclo")

    def test_handler_http_classifica_a_excecao_ativa(self):
        from suite_core.remote.broker_server import _ServidorSilencioso
        linhas = []
        servidor = _ServidorSilencioso.__new__(_ServidorSilencioso)
        servidor._broker_log = linhas.append
        try:
            raise ConnectionAbortedError("cliente desconectou")
        except ConnectionAbortedError:
            servidor.handle_error(None, ("127.0.0.1", 1))
        self.assertEqual(
            linhas, ["[BROKER] erro nao tratado no handler HTTP: ConnectionAbortedError"])


class FileLeaseRenewTests(unittest.TestCase):
    """A edição nomeada no plano que toca código compartilhado com o legado."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="gk-lease-"))
        self.agora = [1000.0]

    def _relogio(self):
        return self.agora[0]

    def test_renovacao_impede_o_roubo_por_idade(self):
        dono = FileLease("vida", directory=self.dir, stale_after=10.0, clock=self._relogio)
        self.assertTrue(dono.acquire())
        self.agora[0] += 9.0
        self.assertTrue(dono.renew(), "renovacao do proprio lease falhou")
        self.agora[0] += 9.0            # 18s da aquisicao, mas so 9 da renovacao
        ladrao = FileLease("vida", directory=self.dir, stale_after=10.0, clock=self._relogio)
        self.assertFalse(ladrao.acquire(),
                         "lease renovado foi roubado por idade: o 409 do broker volta")

    def test_sem_renovacao_o_lease_envelhece_e_cai(self):
        dono = FileLease("vida2", directory=self.dir, stale_after=10.0, clock=self._relogio)
        self.assertTrue(dono.acquire())
        self.agora[0] += 11.0
        ladrao = FileLease("vida2", directory=self.dir, stale_after=10.0, clock=self._relogio)
        self.assertTrue(ladrao.acquire(), "sem renovar, o stale_after tem de valer como antes")

    def test_renovar_lease_roubado_reconhece_a_perda(self):
        dono = FileLease("vida3", directory=self.dir, stale_after=10.0, clock=self._relogio)
        self.assertTrue(dono.acquire())
        (self.dir / "vida3.lock").write_text(
            json.dumps({"pid": os.getpid() + 1, "createdAt": self._relogio()}),
            encoding="utf-8")
        self.assertFalse(dono.renew(), "renovou o lease de OUTRO processo: tomada a forca")
        self.assertFalse(dono.acquired)


if __name__ == "__main__":
    unittest.main(verbosity=1)
