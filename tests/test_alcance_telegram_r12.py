"""Telegram fora de alcance: o pedido vai ao terminal em vez de gastar a espera (GATE-20261223-26)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "gatekeeper")):
    if p not in sys.path:
        sys.path.insert(0, p)

import gatekeeper as gk  # noqa: E402
from governor.remote import RemoteInteractionBridge  # noqa: E402
from suite_core.remote import telegram_transport as tt  # noqa: E402
from suite_core.remote.broker_client import BrokerClient  # noqa: E402
from suite_core.remote.broker_protocol import TelegramUnreachable  # noqa: E402
from suite_core.remote.broker_server import BrokerServer  # noqa: E402


class _Relogio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class RegraTests(unittest.TestCase):
    def setUp(self):
        self.rel = _Relogio()
        self.base = Path(tempfile.mkdtemp(prefix="alcance-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.srv = BrokerServer(transport=lambda *_a: {"ok": True, "result": []}, chat_id="42",
                                base_dir=self.base, clock=self.rel)

    def falha(self):
        self.srv._registra_pesca_falha(URLError(OSError("sem rede")))

    def test_uma_falha_ou_oscilacao_curta_nao_desvia(self):
        self.falha()
        self.assertFalse(self.srv.telegram_unreachable())
        self.rel.t += 2
        self.falha()
        self.assertFalse(self.srv.telegram_unreachable(), "2 s de oscilacao nao e queda")

    def test_falhas_seguidas_desviam_e_a_volta_da_rede_religa(self):
        self.falha()
        self.rel.t += 6
        self.falha()
        self.assertTrue(self.srv.telegram_unreachable())
        self.srv._marca_pesca_ok()
        self.srv._registra_pesca_ok()
        self.assertFalse(self.srv.telegram_unreachable())

    def test_silencio_acordado_desvia_mas_hibernar_nao(self):
        for _ in range(10):
            self.rel.t += 5
            self.srv._tique()
        self.assertTrue(self.srv.telegram_unreachable())
        self.srv._marca_pesca_ok()
        self.rel.t += 8 * 3600
        self.assertFalse(self.srv.telegram_unreachable())

    def test_resposta_de_erro_do_telegram_prova_que_ha_rede(self):
        self.falha()
        self.rel.t += 60
        self.srv._registra_contato()
        self.assertFalse(self.srv.telegram_unreachable())


    def test_silencio_conta_desde_a_ultima_resposta_de_qualquer_tipo(self):
        for _ in range(30):
            self.rel.t += 5
            self.srv._tique()
            self.srv._registra_contato()
        self.rel.t += 1
        self.falha()
        self.assertFalse(self.srv.telegram_unreachable(), "uma falha depois de um 429 nao e queda")

    def test_sonda_da_mais_prazo_a_cada_falha(self):
        prazos = []
        for _ in range(5):
            self.falha()
            prazos.append(self.srv._prazo_sonda_s())
        self.assertEqual(prazos[0], 5)
        self.assertGreaterEqual(prazos[-1], 35, "rede lenta precisa conseguir voltar")


class PontaAPontaTests(unittest.TestCase):
    """Broker real, cliente real, sem rede externa."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="alcance-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.caiu = threading.Event()

        def transporte(metodo, _params, _timeout):
            time.sleep(0.02)
            if self.caiu.is_set():
                raise URLError(OSError("sem rede"))
            return {"ok": True, "result": [] if metodo == "getUpdates" else {"message_id": 7}}
        self.srv = BrokerServer(transport=transporte, chat_id="42", base_dir=self.base, poll_wait_s=1)
        self.assertTrue(self.srv.start())
        self.addCleanup(self.srv.stop)
        fim = time.time() + 5
        while not BrokerClient(self.base).health() and time.time() < fim:
            time.sleep(0.05)
        for alvo in (mock.patch.object(tt, "needs_broker", return_value=True),
                     mock.patch("suite_core.remote.broker_client.suite_dir", return_value=self.base)):
            alvo.start()
            self.addCleanup(alvo.stop)

    def _derruba(self):
        self.caiu.set()
        self.srv._rede_fora_desde = time.time() - 30
        self.srv._falhas_rede = 5

    def test_queda_durante_a_espera_interrompe_a_leitura(self):
        from suite_core.remote.consumer import telegram_consumer
        t = threading.Timer(0.5, self._derruba)
        t.start()
        inicio = time.time()
        with telegram_consumer("permission:teste"), self.assertRaises(tt.RemoteTransportUnavailable) as erro:
            tt.telegram_api("getUpdates", {"timeout": 20, "offset": 0}, 30, token="t")
        self.assertLess(time.time() - inicio, 5)
        self.assertIn("Telegram", str(erro.exception))

    def test_ja_fora_de_alcance_nem_tenta_enviar(self):
        self._derruba()
        inicio = time.time()
        with self.assertRaises(tt.RemoteTransportUnavailable):
            tt.telegram_api("sendMessage", {"chat_id": "42", "text": "x"}, 15, token="t")
        self.assertLess(time.time() - inicio, 5)

    def test_erro_tipado_atravessa_o_http(self):
        self._derruba()
        with self.assertRaises(TelegramUnreachable):
            BrokerClient(self.base).bot_api("sendMessage", {"chat_id": "42", "text": "x"}, 15)


class EsperaTests(unittest.TestCase):
    def test_pergunta_do_governor_para_quando_o_canal_cai(self):
        def transporte(metodo, _params, _timeout):
            if metodo == "getUpdates" and transporte.enviado:
                raise tt.RemoteTransportUnavailable("fora") from TelegramUnreachable("fora")
            transporte.enviado = transporte.enviado or metodo == "sendMessage"
            return {"ok": True, "result": {"message_id": 1} if metodo == "sendMessage" else []}
        transporte.enviado = False
        ponte = RemoteInteractionBridge(enabled=True, transport=transporte, chat_id="1", timeout=60)
        ponte._retry_wait_s = 0.01
        inicio = time.time()
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tempfile.mkdtemp(prefix="alcance-")}):
            self.assertIsNone(ponte.ask("p", [("Sim", "y")]))
        self.assertLess(time.time() - inicio, 5)

    def test_broker_reiniciando_nao_derruba_a_pergunta(self):
        chamadas = []

        def transporte(metodo, params, _timeout):
            chamadas.append(metodo)
            if metodo == "sendMessage":
                transporte.botao = params["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
                return {"ok": True, "result": {"message_id": 1}}
            if metodo == "getUpdates" and transporte.botao:
                transporte.quedas += 1
                if transporte.quedas <= 5:
                    raise tt.RemoteTransportUnavailable("broker reiniciando")
                return {"ok": True, "result": [{"update_id": 9, "callback_query": {
                    "id": "q", "from": {"id": 1}, "data": transporte.botao,
                    "message": {"message_id": 1, "chat": {"id": 1}}}}]}
            return {"ok": True, "result": []}
        transporte.botao, transporte.quedas = "", 0
        ponte = RemoteInteractionBridge(enabled=True, transport=transporte, chat_id="1", timeout=60)
        ponte._retry_wait_s = 0.01
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tempfile.mkdtemp(prefix="alcance-")}):
            self.assertEqual(ponte.ask("p", [("Sim", "y")]), "y")

    def test_legado_desiste_depois_de_falhas_seguidas(self):
        falhas = gk._NetworkDrop(clock=(rel := _Relogio()))
        self.assertFalse(falhas.failed())
        rel.t += 20
        self.assertFalse(falhas.failed())
        rel.t += 20
        self.assertTrue(falhas.failed())
        falhas.ok()
        self.assertFalse(falhas.failed())
        rel.t += 8 * 3600
        self.assertFalse(falhas.failed(), "hibernar no meio da espera nao e queda")


if __name__ == "__main__":
    unittest.main(verbosity=2)
