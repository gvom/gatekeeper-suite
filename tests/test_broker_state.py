"""Guardas dos invariantes de corrida do estado do broker (ETAPA-B-20260814-01, Fase 2).

Cada classe cobre UM invariante do plano, e cada teste foi escrito para ficar vermelho com a
mutação que reintroduz o defeito que o motivou — não para descrever a implementação. O relógio é
injetado: nenhum teste dorme.

O padrão `_primado()` existe por causa do invariante 6 (partida a frio): antes do primeiro
`ingest` não há cabeça onde um consumidor nascer, então os testes primam o estado com um update
sacrificial antes de registrar consumidores.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core.remote.broker_protocol import (  # noqa: E402
    BOT_API_METHODS,
    BrokerProtocolError,
    ConsumerRejected,
    CursorGap,
    MethodNotAllowed,
    ProtocolVersionMismatch,
    UpdatesReadRequest,
    error_from_code,
    error_payload,
    validate_bot_api_method,
    validate_consumer_label,
)
from suite_core.remote import broker_state as bs  # noqa: E402
from suite_core.remote.broker_state import BrokerState  # noqa: E402


class RelogioFake:
    def __init__(self, inicio: float = 1000.0) -> None:
        self.agora = inicio

    def __call__(self) -> float:
        return self.agora

    def avanca(self, s: float) -> None:
        self.agora += s


def _msg(uid: int, texto: str = "/config") -> dict:
    return {"update_id": uid, "message": {"message_id": uid, "text": texto}}


def _clique(uid: int, data: str = "a:beef") -> dict:
    return {"update_id": uid, "callback_query": {"id": str(uid), "data": data}}


def _primado(relogio=None, **kw) -> BrokerState:
    """Estado com um update sacrificial já ingerido — a cabeça existe (id 1)."""
    estado = BrokerState(clock=relogio or RelogioFake(), **kw)
    estado.ingest([_clique(1, "a:prime")])
    return estado


class TestPartidaAFrio(unittest.TestCase):
    """Invariante 6: a frio não há cabeça — nem backlog do servidor, nem cursor nascido em 1."""

    def test_poll_offset_a_frio_descarta_o_backlog(self):
        estado = BrokerState(clock=RelogioFake())
        self.assertEqual(estado.poll_offset(), -1,
                         "a frio, offset 0 pediria o backlog de 24h — Allow de sessao morta")

    def test_leitura_a_frio_nao_registra_cursor(self):
        estado = BrokerState(clock=RelogioFake())
        lidos, prox = estado.read("permission:frio1")
        self.assertEqual((lidos, prox), ([], 0))
        self.assertNotIn("permission:frio1", estado.snapshot()["cursors"],
                         "cursor nascido a frio (high_water 0) receberia o backlog inteiro")
        # Primado pelo PROPRIO lote (fila com resto na partida): o lote e backlog, e o consumidor
        # nasce na cabeca real — depois dele.
        estado.ingest([_clique(1000000000)])
        lidos2, _ = estado.read("permission:frio1")
        self.assertEqual(lidos2, [], "nasceu atras da cabeca e recebeu backlog")

    def test_fila_vazia_primada_entrega_a_primeira_decisao_real(self):
        """Bloqueante do 2º ciclo do painel: sem o sinal do poller, a fila vazia nunca primava,
        o consumidor só nascia DEPOIS do primeiro update — e a primeira permissão pós-partida
        expirava sempre, com o Allow do dono virando 'cabeça nova'."""
        estado = BrokerState(clock=RelogioFake())
        estado.ingest([])              # pesca de primagem: fila VAZIA
        estado.mark_primed()           # o poller sinaliza — só ele sabe que estava vazia
        lidos, _ = estado.read("permission:frio2")
        self.assertEqual(lidos, [])
        self.assertIn("permission:frio2", estado.snapshot()["cursors"],
                      "primado com fila vazia tem cabeca segura; o cursor tinha de nascer")
        estado.ingest([_clique(900, "a:primeira-decisao")])
        lidos2, _ = estado.read("permission:frio2")
        self.assertEqual([u["update_id"] for u in lidos2], [900],
                         "a primeira decisao real do dono foi descartada como backlog")

    def test_primagem_sobrevive_ao_restart(self):
        import tempfile
        caminho = os.path.join(tempfile.mkdtemp(prefix="gk-broker-"), "s.json")
        relogio = RelogioFake()
        estado = BrokerState(caminho, clock=relogio)
        estado.mark_primed()
        renascido = BrokerState(caminho, clock=relogio)
        self.assertTrue(renascido.snapshot()["primed"],
                        "restart entre a primagem e o primeiro update desprimou o broker")
        # Primado ≠ ter chao duravel: sem durable, o -1 CONTINUA — offset=1 pediria a fila de
        # 24h desde o inicio (bloqueante do 3º ciclo do painel). Consumidores nascem (flag), mas
        # o poller segue pedindo so o ultimo update ate o primeiro ingest persistido.
        self.assertEqual(renascido.poll_offset(), -1,
                         "primado sem chao duravel pediu o backlog inteiro")

    def test_primado_sem_chao_duravel_nao_pede_backlog(self):
        """Caminho (a) do 3º ciclo: pesca de primagem falha ao persistir, o poller prima mesmo
        assim (permitido), e poll_offset NAO pode virar 1."""
        import tempfile
        caminho = os.path.join(tempfile.mkdtemp(prefix="gk-broker-"), "s.json")
        estado = BrokerState(caminho, clock=RelogioFake())
        original = bs.atomic_write_json
        bs.atomic_write_json = lambda *a, **k: (_ for _ in ()).throw(OSError(5, "simulado"))
        try:
            with self.assertRaises(OSError):
                estado.ingest([_clique(800)])   # lote de primagem revertido
        finally:
            bs.atomic_write_json = original
        estado.mark_primed()
        self.assertEqual(estado.poll_offset(), -1,
                         "primado com durable==0 pediu a fila desde o inicio")
        # O ingest seguinte estabelece o chao e o poller passa a durable+1 naturalmente.
        estado.ingest([_clique(801)])
        self.assertEqual(estado.poll_offset(), 802)

    def test_commit_nao_primado_nao_fabrica_cursor(self):
        """Alto 4 do painel da Fase 3: o handler chama commit sempre, inclusive quando o read
        devolveu ([], 0) sem registrar cursor — um commit com offset guardado durante a janela
        de primagem fabricaria cursor clampado em 1 e o backlog cairia nele."""
        estado = BrokerState(clock=RelogioFake())
        estado.commit("config-trigger", 900)
        self.assertNotIn("config-trigger", estado.snapshot()["cursors"],
                         "commit nao-primado registrou cursor: invariante 6 pela porta vizinha")

    def test_mark_primed_recusa_fila_nao_vazia_sem_chao(self):
        """BAIXO 2 do 4º ciclo: primagem não-vazia cujo ingest falhou não pode primar — o último
        update da fila (backlog) cairia num consumidor nascido em 1."""
        estado = BrokerState(clock=RelogioFake())
        self.assertFalse(estado.mark_primed(empty=False),
                         "primou sem chao com fila nao-vazia: um update de backlog vaza")
        self.assertEqual(estado.poll_offset(), -1)
        estado.ingest([_clique(800)])
        self.assertTrue(estado.mark_primed(empty=False))

    def test_load_clampa_cursor_absurdo_do_arquivo(self):
        """BAIXO 1 do 4º ciclo: a terceira porta da propriedade cursor <= high_water + 1."""
        import json, tempfile
        caminho = os.path.join(tempfile.mkdtemp(prefix="gk-broker-"), "s.json")
        relogio = RelogioFake()
        estado = BrokerState(caminho, clock=relogio)
        estado.ingest([_clique(10)])
        estado.read("config-trigger")
        estado.commit("config-trigger", 11)
        bruto = json.loads(open(caminho, encoding="utf-8").read())
        bruto["cursors"]["config-trigger"] = 10 ** 12
        open(caminho, "w", encoding="utf-8").write(json.dumps(bruto))
        renascido = BrokerState(caminho, clock=relogio)
        renascido.ingest([_msg(20, "/status")])
        lidos, _ = renascido.read("config-trigger", allowed_updates=["message"])
        self.assertEqual([u["update_id"] for u in lidos], [20],
                         "cursor absurdo do arquivo emudeceu o consumidor")

    def test_commit_clampa_offset_absurdo(self):
        """Médio do 3º ciclo: o clamp do read fechou uma porta; o commit persistiria o absurdo
        e o consumidor ficaria surdo ATRAVES de restarts."""
        estado = _primado()
        c = "config-trigger"
        estado.read(c)
        estado.commit(c, 10 ** 12)
        estado.ingest([_msg(300, "/status")])
        lidos, _ = estado.read(c, allowed_updates=["message"])
        self.assertEqual([u["update_id"] for u in lidos], [300],
                         "commit absurdo persistiu e deixou o consumidor surdo")


class TestFiltroNaLeitura(unittest.TestCase):
    """Invariante 1: pescar a união, filtrar na leitura — o cursor de um consumidor não pode
    fazer sumir o update de outro."""

    def test_cada_consumidor_recebe_o_seu_tipo(self):
        estado = _primado()
        botoes, _ = estado.read("permission:aa11", allowed_updates=["callback_query"])
        self.assertEqual(botoes, [])
        textos, _ = estado.read("config-trigger", allowed_updates=["message"])
        self.assertEqual(textos, [])

        estado.ingest([_clique(20), _msg(21)])
        botoes, prox_b = estado.read("permission:aa11", allowed_updates=["callback_query"])
        self.assertEqual([u["update_id"] for u in botoes], [20])
        textos, prox_c = estado.read("config-trigger", allowed_updates=["message"])
        self.assertEqual([u["update_id"] for u in textos], [21],
                         "a leitura filtrada do outro consumidor apagou a message do /config")
        # O avanco do consumidor de botoes nao mexe no cursor do /config: sem confirmar, a
        # message e reentregue (semantica do getUpdates); confirmando, some — para ELE.
        estado.read("permission:aa11", offset=prox_b, allowed_updates=["callback_query"])
        textos2, _ = estado.read("config-trigger", allowed_updates=["message"])
        self.assertEqual([u["update_id"] for u in textos2], [21],
                         "leitura sem confirmacao deixou de reentregar")
        textos3, _ = estado.read("config-trigger", offset=prox_c, allowed_updates=["message"])
        self.assertEqual(textos3, [])

    def test_getupdates_nao_passa_pela_porta_generica(self):
        with self.assertRaises(MethodNotAllowed):
            validate_bot_api_method("getUpdates")
        self.assertNotIn("getUpdates", BOT_API_METHODS)

    def test_menu_button_da_miniapp_esta_na_allowlist(self):
        # Arco C: o daemon publica o Menu Button via broker no hibrido.
        self.assertIn("setChatMenuButton", BOT_API_METHODS)
        self.assertNotIn("answerWebAppQuery", BOT_API_METHODS, "nao usado pelo desenho")

    def test_leitura_devolve_copia_e_nao_o_buffer(self):
        estado = _primado()
        estado.read("permission:aa44")      # nasce na cabeca ANTES do update chegar
        estado.ingest([_clique(30)])
        lidos, _ = estado.read("permission:aa44")
        lidos[0]["callback_query"]["data"] = "MUTADO"
        de_novo, _ = estado.read("permission:aa44")
        self.assertEqual(de_novo[0]["callback_query"]["data"], "a:beef",
                         "mutacao do chamador corrompeu o buffer interno")


class TestCursorEOffset(unittest.TestCase):
    """Invariante 2: cursor = max(cursor, offset); novo sem posição nasce na cabeça; com posição
    afirmada nasce nela; nunca recua."""

    def test_consumidor_novo_nao_recebe_backlog(self):
        estado = _primado()
        estado.ingest([_clique(5000, "a:velho")])
        lidos, _ = estado.read("permission:novo1")
        self.assertEqual(lidos, [], "backlog entregue: um Allow velho destravaria pedido novo")

    def test_offset_zero_depois_do_avanco_nao_reentrega(self):
        estado = _primado()
        c = "permission:aa22"
        estado.read(c)                      # nasce na cabeça
        estado.ingest([_clique(30)])
        lidos, prox = estado.read(c, offset=0)
        self.assertEqual([u["update_id"] for u in lidos], [30])
        estado.commit(c, prox)
        # O padrao real dos call sites: a chamada seguinte pode voltar com offset=0 (descarte).
        lidos2, _ = estado.read(c, offset=0)
        self.assertEqual(lidos2, [], "offset menor que o cursor recuou o cursor")

    def test_offset_do_chamador_avanca_o_cursor(self):
        estado = _primado()
        c = "permission:aa33"
        estado.read(c)
        estado.ingest([_clique(40), _clique(41)])
        lidos, _ = estado.read(c, offset=41)
        self.assertEqual([u["update_id"] for u in lidos], [41],
                         "offset do chamador ignorado: 40 reentregue")

    def test_renascido_com_posicao_afirmada_nasce_nela(self):
        """Bloqueante 3 do painel: cursor coletado por TTL, updates AINDA no buffer, o dono do
        cursor volta afirmando a posição que guardou — jogá-lo para a cabeça devolveria lista
        vazia por cima de dados vivos ("o /config parou de responder")."""
        relogio = RelogioFake()
        estado = _primado(relogio, consumer_ttl_s=100.0)
        c = "config-trigger"
        estado.read(c)
        estado.ingest([_msg(50, "/status")])
        relogio.avanca(300)                # cursor expira e e coletado…
        estado.gc()
        self.assertNotIn(c, estado.snapshot()["cursors"])
        lidos, _ = estado.read(c, offset=50, allowed_updates=["message"])
        self.assertEqual([u["update_id"] for u in lidos], [50],
                         "renascido foi jogado para a cabeca por cima de update vivo no buffer")


class TestDurabilidade(unittest.TestCase):
    """Invariante 3: persistir antes de confirmar; restart nem perde nem reentrega; falha de
    escrita nunca deixa a memória à frente do confirmável."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp(prefix="gk-broker-")
        self.caminho = os.path.join(self.dir, "broker-state.json")

    def _primado_persistente(self, relogio):
        estado = BrokerState(self.caminho, clock=relogio)
        estado.ingest([_clique(1, "a:prime")])
        return estado

    def test_restart_preserva_updates_e_cursores(self):
        relogio = RelogioFake()
        estado = self._primado_persistente(relogio)
        c = "permission:bb11"
        estado.read(c)
        estado.ingest([_clique(50, "a:decisao")])
        lidos, prox = estado.read(c)
        self.assertEqual(len(lidos), 1)
        estado.commit(c, prox)

        renascido = BrokerState(self.caminho, clock=relogio)
        lidos2, _ = renascido.read(c)
        self.assertEqual(lidos2, [], "restart reentregou update ja confirmado")
        estado.ingest([_clique(51, "a:tardia")])
        renascido2 = BrokerState(self.caminho, clock=relogio)
        lidos3, _ = renascido2.read(c)
        self.assertEqual([u["update_id"] for u in lidos3], [51],
                         "decisao do dono persistida antes da queda sumiu no restart")

    def test_poll_offset_so_avanca_com_lote_persistido(self):
        relogio = RelogioFake()
        estado = self._primado_persistente(relogio)
        estado.ingest([_clique(60)])
        self.assertEqual(estado.poll_offset(), 61)
        renascido = BrokerState(self.caminho, clock=relogio)
        self.assertEqual(renascido.poll_offset(), 61,
                         "poll_offset regrediu no restart: o lote confirmado seria pedido de novo")

    def test_falha_de_persistencia_reverte_o_lote(self):
        """Bloqueante 1 do painel: com a memória à frente, o poll seguinte confirmaria no
        Telegram um lote que só existe em RAM; e a re-pesca seria toda deduplicada — a falha
        viraria sucesso silencioso permanente."""
        relogio = RelogioFake()
        estado = self._primado_persistente(relogio)
        offset_antes = estado.poll_offset()
        original = bs.atomic_write_json

        def _escrita_quebrada(*a, **kw):
            raise OSError(5, "Acesso negado (simulado)")

        bs.atomic_write_json = _escrita_quebrada
        try:
            with self.assertRaises(OSError):
                estado.ingest([_clique(70, "a:decisao")])
        finally:
            bs.atomic_write_json = original
        self.assertEqual(estado.poll_offset(), offset_antes,
                         "poll_offset andou sobre lote NAO persistido")
        # A re-pesca do mesmo lote agora tem de entrar e persistir — nada foi deduplicado.
        self.assertEqual(estado.ingest([_clique(70, "a:decisao")]), 1,
                         "reversao nao aconteceu: re-pesca deduplicada, decisao perdida")
        renascido = BrokerState(self.caminho, clock=relogio)
        self.assertEqual(renascido.poll_offset(), 71)

    def test_escrita_intermitente_e_retentada(self):
        """O [WinError 5] de D9/D10 e deste filesystem: duas falhas e um sucesso nao podem
        derrubar o ingest."""
        relogio = RelogioFake()
        estado = self._primado_persistente(relogio)
        original = bs.atomic_write_json
        falhas = {"n": 2}

        def _teimosa(*a, **kw):
            if falhas["n"] > 0:
                falhas["n"] -= 1
                raise OSError(5, "Acesso negado (simulado)")
            return original(*a, **kw)

        bs.atomic_write_json = _teimosa
        try:
            self.assertEqual(estado.ingest([_clique(80)]), 1)
        finally:
            bs.atomic_write_json = original
        self.assertEqual(falhas["n"], 0, "nao retentou")
        self.assertEqual(estado.poll_offset(), 81)

    def test_gc_pos_restart_nao_coleta_cursor_persistido(self):
        relogio = RelogioFake()
        estado = self._primado_persistente(relogio)
        c = "permission:bb22"
        estado.read(c)
        # Avanco REAL: com o clamp do commit, confirmar alem da cabeca e no-op e nada persiste.
        estado.ingest([_clique(5)])
        _, prox = estado.read(c)
        estado.commit(c, prox)
        renascido = BrokerState(self.caminho, clock=relogio)
        renascido.gc()
        self.assertIn(c, renascido.snapshot()["cursors"],
                      "cursor carregado do disco foi coletado no primeiro GC (sem janela de graça)")

    def test_graca_pos_restart_e_curta_nao_o_ttl_inteiro(self):
        """Médio 7 do painel: restarts em ciclo com graça de TTL inteiro manteriam cursores
        mortos como piso para sempre, suspendendo o corte de capacidade."""
        relogio = RelogioFake()
        estado = self._primado_persistente(relogio)
        c = "permission:bb33"
        estado.read(c)
        estado.ingest([_clique(5)])
        _, prox = estado.read(c)
        estado.commit(c, prox)          # avanco real: persiste o cursor de verdade
        renascido = BrokerState(self.caminho, clock=relogio)
        self.assertIn(c, renascido.snapshot()["cursors"],
                      "pre-condicao: o cursor tinha de estar persistido para o teste medir algo")
        relogio.avanca(bs.LOAD_GRACE_S + 5)
        renascido.gc()
        self.assertNotIn(c, renascido.snapshot()["cursors"],
                         "a graca pos-restart durou o TTL inteiro")

    def test_load_descarta_rotulo_fora_da_forma(self):
        import json
        relogio = RelogioFake()
        estado = self._primado_persistente(relogio)
        estado.commit("permission:bb44", 50)
        bruto = json.loads(open(self.caminho, encoding="utf-8").read())
        bruto["cursors"]["NAO E ROTULO $$$"] = 1
        open(self.caminho, "w", encoding="utf-8").write(json.dumps(bruto))
        renascido = BrokerState(self.caminho, clock=relogio)
        self.assertNotIn("NAO E ROTULO $$$", renascido.snapshot()["cursors"],
                         "cursor corrompido virou piso e imobilizaria o corte")


class TestConsumidorLento(unittest.TestCase):
    """Invariante 4: vivo não perde em silêncio; lacuna é erro tipado com retomada; leitura
    renova heartbeat; teto duro existe."""

    def test_entrada_nao_lida_por_vivo_sobrevive_ao_gc(self):
        relogio = RelogioFake()
        estado = _primado(relogio, buffer_cap=2)
        c = "permission:cc11"
        estado.read(c)
        estado.ingest([_clique(70), _clique(71), _clique(72), _clique(73)])
        estado.gc()
        lidos, _ = estado.read(c)
        self.assertEqual([u["update_id"] for u in lidos][:1], [70],
                         "capacidade despejou o que um consumidor vivo ainda nao leu")

    def test_lacuna_e_erro_tipado_com_retomada(self):
        relogio = RelogioFake()
        estado = _primado(relogio, buffer_cap=2, consumer_ttl_s=100.0)
        c = "permission:cc22"
        estado.read(c)
        estado.ingest([_clique(80), _clique(81)])
        relogio.avanca(200)            # o consumidor expira…
        estado.ingest([_clique(82), _clique(83), _clique(84)])  # …e o buffer anda por cima
        estado.gc()
        try:
            estado.read(c, offset=80)
            self.fail("lacuna devolveu lista em vez de erro tipado")
        except CursorGap as erro:
            self.assertIsInstance(getattr(erro, "resume_from", None), int)
            self.assertIn("resume_from", error_payload(erro))
        # Alto 4 do painel: a lacuna REPOSICIONA — a leitura seguinte entrega os sobreviventes
        # em vez de levantar a mesma lacuna para sempre.
        lidos, _ = estado.read(c)
        self.assertTrue(lidos, "consumidor ficou morto-vivo apos a lacuna")

    def test_leitura_aberta_impede_expiracao(self):
        relogio = RelogioFake()
        estado = _primado(relogio, consumer_ttl_s=100.0)
        c = "permission:cc33"
        estado.read(c)
        with estado.open_read(c):
            relogio.avanca(500)        # muito alem do TTL, mas a leitura esta aberta
            estado.gc()
            self.assertIn(c, estado.snapshot()["cursors"],
                          "consumidor expirou NO MEIO de uma leitura aberta")
        relogio.avanca(90)
        estado.touch(c)
        relogio.avanca(90)
        estado.gc()
        self.assertIn(c, estado.snapshot()["cursors"])

    def test_consumidor_morto_solta_o_buffer(self):
        relogio = RelogioFake()
        estado = _primado(relogio, buffer_cap=2, consumer_ttl_s=100.0)
        c = "permission:cc44"
        estado.read(c)
        estado.ingest([_clique(90), _clique(91), _clique(92)])
        relogio.avanca(200)
        estado.gc()
        self.assertNotIn(c, estado.snapshot()["cursors"])
        self.assertLessEqual(estado.snapshot()["updates"], 2,
                             "cursor morto continuou prendendo o buffer acima da capacidade")

    def test_teto_duro_vence_ate_leitura_aberta(self):
        """Médio 8 do painel: um contador de leitura vazado não pode derreter o broker — acima
        de 10x a capacidade, corta com lacuna tipada."""
        relogio = RelogioFake()
        estado = _primado(relogio, buffer_cap=2)
        c = "permission:cc55"
        estado.read(c)
        with estado.open_read(c):
            estado.ingest([_clique(100 + i) for i in range(30)])
            estado.gc()
        self.assertLessEqual(estado.snapshot()["updates"], 20,
                             "teto duro nao valeu com leitura aberta segurando o piso")

    def test_commit_cria_heartbeat(self):
        """Médio 5 do painel: cursor criado por commit sem heartbeat seria coletado pelo
        primeiro GC de qualquer ingest."""
        estado = _primado()
        c = "permission:cc66"
        estado.commit(c, 50)
        estado.ingest([_clique(200)])   # ingest roda o GC
        self.assertIn(c, estado.snapshot()["cursors"],
                      "cursor confirmado foi coletado por nascer sem heartbeat")

    def test_heartbeat_orfao_expira(self):
        """Médio 3 do 2º ciclo: rótulo de permissão é único por nonce — batimento sem cursor que
        nunca expira é um float vazado POR ASK num daemon que vive dias."""
        relogio = RelogioFake()
        estado = _primado(relogio, consumer_ttl_s=100.0)
        for i in range(3):
            estado.touch(f"permission:orfao{i}")   # heartbeat sem cursor
        antes = estado.snapshot()["heartbeats"]
        self.assertGreaterEqual(antes, 3)
        relogio.avanca(200)
        estado.gc()
        self.assertLess(estado.snapshot()["heartbeats"], 3,
                        "heartbeats orfaos nunca sao coletados")

    def test_offset_absurdo_e_clampado_na_cabeca(self):
        """Médio 4 do 2º ciclo: offset de OUTRO bot (arquivo velho) deixaria o consumidor surdo
        para sempre — sem lacuna, sem erro, sem volta."""
        estado = _primado()
        c = "config-trigger"
        estado.read(c, offset=10 ** 15)
        estado.ingest([_msg(300, "/status")])
        lidos, _ = estado.read(c, allowed_updates=["message"])
        self.assertEqual([u["update_id"] for u in lidos], [300],
                         "offset absurdo tornou o consumidor surdo sem recuperacao")

    def test_high_water_e_durable_andam_juntos_em_todo_ponto_observavel(self):
        """INFO 7 do painel: a defesa em profundidade do _durable_high_water só vale se for
        VERIFICADA — um caminho futuro que avance _high_water sem persistir tem de ficar
        vermelho aqui, não mentir em silêncio."""
        import tempfile
        caminho = os.path.join(tempfile.mkdtemp(prefix="gk-broker-"), "s.json")
        relogio = RelogioFake()
        estado = BrokerState(caminho, clock=relogio)

        def _iguais(rotulo):
            s = estado.snapshot()
            self.assertEqual(s["high_water"], s["durable_high_water"], rotulo)

        _iguais("a frio")
        estado.ingest([_clique(10)])
        _iguais("apos ingest ok")
        original = bs.atomic_write_json
        bs.atomic_write_json = lambda *a, **k: (_ for _ in ()).throw(OSError(5, "simulado"))
        try:
            with self.assertRaises(OSError):
                estado.ingest([_clique(11)])
        finally:
            bs.atomic_write_json = original
        _iguais("apos ingest com falha (lote revertido)")
        estado.read("permission:eq11")
        estado.commit("permission:eq11", 11)
        estado.gc()
        _iguais("apos read/commit/gc")
        estado2 = BrokerState(caminho, clock=relogio)
        s2 = estado2.snapshot()
        self.assertEqual(s2["high_water"], s2["durable_high_water"], "apos restart")


class TestIsolamento(unittest.TestCase):
    """Invariante 5: só o próprio cursor; anônimo e forma inválida são recusados."""

    def test_anonimo_e_recusado(self):
        estado = _primado()
        with self.assertRaises(ConsumerRejected):
            estado.read(f"anonymous:{os.getpid()}")

    def test_forma_invalida_e_recusada_nunca_recortada(self):
        estado = _primado()
        with self.assertRaises(ConsumerRejected):
            estado.read("question:0000000000:OjwSAlU5Akoj_parece_token")
        with self.assertRaises(ConsumerRejected):
            estado.read("")

    def test_request_do_protocolo_valida_consumidor_e_versao(self):
        with self.assertRaises(ConsumerRejected):
            UpdatesReadRequest.from_dict({"consumer": "anonymous:123",
                                          "protocol_version": 1})
        with self.assertRaises(ProtocolVersionMismatch):
            UpdatesReadRequest.from_dict({"consumer": "permission:dd11",
                                          "protocol_version": 99})
        req = UpdatesReadRequest.from_dict({
            "consumer": "permission:dd11", "offset": 7, "limit": 9999,
            "allowed_updates": ["callback_query"], "protocol_version": 1})
        self.assertEqual(req.offset, 7)
        self.assertEqual(req.limit, 100, "limit nao foi clampado ao teto do protocolo")
        self.assertEqual(req.allowed_updates, ("callback_query",))

    def test_erro_tipado_atravessa_o_http_pelos_codigos(self):
        for exc in (ConsumerRejected("x"), CursorGap("x"), MethodNotAllowed("x")):
            self.assertIsInstance(error_from_code(exc.code, "y"), type(exc))
        self.assertIsInstance(error_from_code("desconhecido"), BrokerProtocolError)

    def test_resume_from_sobrevive_a_ida_e_volta_do_http(self):
        """Médio 2 do 2º ciclo: o servidor põe resume_from no corpo, mas se a reconstrução do
        cliente o descartar, ele retenta com o offset antigo e entra em laço na mesma lacuna."""
        original = CursorGap("perdeu", resume_from=842)
        corpo = error_payload(original)
        self.assertEqual(corpo.get("resume_from"), 842)
        reconstruido = error_from_code(corpo["error_code"], corpo["description"],
                                       resume_from=corpo.get("resume_from"))
        self.assertIsInstance(reconstruido, CursorGap)
        self.assertEqual(getattr(reconstruido, "resume_from", None), 842,
                         "resume_from morreu na reconstrucao do lado do cliente")

    def test_rotulo_valido_passa_e_volta_igual(self):
        self.assertEqual(validate_consumer_label(" config-trigger "), "config-trigger")

    def test_erro_nunca_ecoa_o_valor_recusado(self):
        """Rótulo fora da forma é a classe de valor com mais chance de ser segredo colado por
        engano (o bug medido em consumer.py). A mensagem carrega metadado, nunca o valor."""
        segredo = "question:0000000000:OjwSAlU5AkojSEGREDO"
        try:
            validate_consumer_label(segredo)
            self.fail("aceitou forma de token")
        except ConsumerRejected as erro:
            self.assertNotIn("OjwSAlU5", str(erro), "o erro ecoou o segredo recusado")
        try:
            validate_bot_api_method("sendSegredo_OjwSAlU5")
            self.fail("aceitou metodo fora da allowlist")
        except MethodNotAllowed as erro:
            self.assertNotIn("OjwSAlU5", str(erro))

    def test_corpo_malformado_vira_erro_tipado_nunca_traceback_cru(self):
        """A promessa do protocolo é erro tipado SEMPRE — a Fase 3 devolve o code no corpo HTTP,
        e uma exceção crua viraria 500 com traceback (caminho interno vazado)."""
        casos = (
            {"consumer": "permission:ee11", "protocol_version": "x"},
            {"consumer": "permission:ee11", "protocol_version": "1" + "9" * 10000},
            {"consumer": "permission:ee11", "protocol_version": 1, "allowed_updates": 5},
            {"consumer": "permission:ee11", "protocol_version": 1, "allowed_updates": True},
            {"consumer": "permission:ee11", "protocol_version": 1, "offset": "x"},
            {"consumer": "permission:ee11", "protocol_version": 1, "limit": "x"},
        )
        for corpo in casos:
            with self.subTest(corpo=str(corpo)[:60]):
                with self.assertRaises(BrokerProtocolError):
                    UpdatesReadRequest.from_dict(corpo)


class TestMedicaoDoPersist(unittest.TestCase):
    """Plano pós-triagem, Fase 4: medir o `_persist` (a única serialização real do broker)
    antes de qualquer otimização. Agregado por contagem OU por tempo, o que vier primeiro."""

    def _estado(self, tmp, relogio, **kw):
        import tempfile
        from pathlib import Path
        caminho = Path(tempfile.mkdtemp(prefix="gk-persist-med-")) / "state.json"
        logs = []
        estado = BrokerState(caminho, clock=relogio, log=logs.append, **kw)
        return estado, logs

    def test_agrega_por_contagem_com_n_parametrizavel(self):
        """Dirige o AGREGADOR direto (um `ingest` pode persistir mais de uma vez — contar
        flushes por ingest mediria o chamador, não o contrato do agregador)."""
        relogio = RelogioFake()
        estado, logs = self._estado(None, relogio, persist_report_every_n=3,
                                     persist_report_every_s=99999.0)
        for ms in (1.0, 2.0, 9.0):
            estado._registra_persist_ms(ms)
        pers = [linha for linha in logs if "persist:" in linha]
        self.assertEqual(len(pers), 1, f"esperava 1 agregado na 3a amostra: {logs}")
        self.assertRegex(pers[0], r"n=3 p50=2\.0ms p95=9\.0ms max=9\.0ms")
        # Janela zerada: as próximas 2 amostras não logam nada.
        estado._registra_persist_ms(1.0)
        estado._registra_persist_ms(1.0)
        self.assertEqual(len([l for l in logs if "persist:" in l]), 1)

    def test_agrega_por_tempo_em_janela_de_baixo_trafego(self):
        relogio = RelogioFake()
        estado, logs = self._estado(None, relogio, persist_report_every_n=500,
                                     persist_report_every_s=900.0)
        estado._registra_persist_ms(1.0)
        self.assertEqual([l for l in logs if "persist:" in l], [],
                         "1 amostra dentro da janela nao pode logar")
        relogio.avanca(901.0)
        estado._registra_persist_ms(2.0)
        pers = [linha for linha in logs if "persist:" in linha]
        self.assertEqual(len(pers), 1, "janela de tempo vencida tinha de soltar o agregado")
        self.assertIn("n=2", pers[0])

    def test_ingest_alimenta_o_agregador(self):
        """A fiação: uma gravação real passa pelo cronômetro e produz amostra."""
        relogio = RelogioFake()
        estado, logs = self._estado(None, relogio, persist_report_every_n=1,
                                     persist_report_every_s=99999.0)
        estado.ingest([_clique(1)])
        self.assertTrue(any("persist:" in l for l in logs),
                        f"ingest nao passou pelo cronometro: {logs}")

    def test_persist_que_falha_e_medido_mesmo_assim(self):
        """O caminho de ERRO (retries + backoff) é o pior caso — não pode escapar da medição."""
        from unittest import mock
        relogio = RelogioFake()
        estado, logs = self._estado(None, relogio, persist_report_every_n=1,
                                     persist_report_every_s=99999.0)
        with mock.patch.object(bs, "atomic_write_json", side_effect=OSError("disco travado")), \
                mock.patch.object(bs.time, "sleep"):
            with self.assertRaises(OSError):
                estado.ingest([_clique(1)])
        pers = [linha for linha in logs if "persist:" in linha]
        self.assertEqual(len(pers), 1, "falha de persistencia escapou da medicao")

    def test_sem_persist_path_nao_mede_noop(self):
        relogio = RelogioFake()
        logs = []
        estado = BrokerState(None, clock=relogio, log=logs.append, persist_report_every_n=1)
        estado.ingest([_clique(1)])
        self.assertEqual([l for l in logs if "persist:" in l], [],
                         "no-op de memoria pura nao e amostra de disco")


if __name__ == "__main__":
    unittest.main(verbosity=1)
