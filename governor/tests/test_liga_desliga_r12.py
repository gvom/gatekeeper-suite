"""Chave que liga e desliga o governor (GATE-20261223-13) e pausa sem metricas (GATE-20261223-18)."""
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import governor_barrier as barrier
from governor.metrics import MetricsUnavailable, UsageSnapshot, UsageWindow
from governor.monitor import Monitor
from governor.state_store import GlobalPauseStateStore
from suite_core.miniapp import session_pause
from suite_core.paths import settings_path

from .base import GovernorTestCase

FUTURO = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()


def _liga(valor):
    destino = settings_path()
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"env": {"GOVERNOR_ENABLED": valor}}), encoding="utf-8")


class _Provedor:
    def __init__(self):
        self.util, self.erro, self.chamadas = 50.0, "", 0

    def fetch_usage(self, force=False):
        self.chamadas += 1
        if self.erro:
            raise MetricsUnavailable(self.erro)
        return UsageSnapshot({"five_hour": UsageWindow("five_hour", self.util, FUTURO and
                              datetime.fromisoformat(FUTURO))}, 0.0)


class _Remoto:
    def __init__(self):
        self.textos = []

    def notify(self, texto, event="", critical=False, reply_markup=None):
        self.textos.append(texto)


class _Base(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)
        self.agora = 1000.0
        self.prov, self.remoto = _Provedor(), _Remoto()
        self.mon = Monitor(config=self.cfg, provider=self.prov, store=self.store,
                           remote=self.remoto, clock=lambda: self.agora)

    def pausa(self, reset=FUTURO):
        self.store.request_pause("usage_limit", 96.0, reset, "five_hour")
        self.store.mark_waiting_for_reset(96.0, reset, "five_hour")

    def roda(self, segundos, passo=60):
        for _ in range(int(segundos // passo)):
            self.agora += passo
            self.mon.run_once()

    def liberacoes(self):
        return [t for t in self.remoto.textos if "sem métricas" in t]


class LigaDesligaTests(_Base):
    def test_desligado_solta_chamada_presa_e_religar_volta_a_segurar(self):
        self.pausa()
        dados = {"session_id": "s1", "cwd": os.getcwd(), "tool_name": "Edit"}
        voltas = []

        def dorme(_s):
            voltas.append(1)
            self.assertLess(len(voltas), 5, "a chamada continuou presa")
            _liga("false")
        self.assertEqual(barrier.run(dados, env={}, store=self.store, config=self.cfg, sleep_fn=dorme), 0)
        self.assertEqual(len(voltas), 1)
        self.assertFalse(self.store.read().is_paused())
        _liga("true")
        self.assertTrue(self.store.read().is_paused())

    def test_pausa_do_dono_nao_depende_do_governor(self):
        _liga("false")
        voltas = []
        with mock.patch.object(session_pause, "is_paused", side_effect=lambda _s: len(voltas) < 2):
            barrier.run({"session_id": "s1", "tool_name": "Edit"}, env={}, store=self.store,
                        config=self.cfg, sleep_fn=lambda _s: voltas.append(1))
        self.assertEqual(len(voltas), 2)

    def test_monitor_desligado_nao_consulta_uso_mas_mantem_os_servicos(self):
        self.pausa()
        _liga("false")
        with mock.patch.object(self.mon, "_ensure_broker_if_hybrid") as broker, \
                mock.patch.object(self.mon, "_ensure_miniapp_if_enabled") as api:
            self.mon.run_once()
        self.assertTrue(broker.called and api.called)
        self.assertEqual((self.prov.chamadas, self.remoto.textos), (0, []))
        _liga("true")
        self.assertFalse(self.store.read().is_paused(), "a pausa velha voltou ao religar")
        self.prov.util = 99.0
        self.mon.run_once()
        self.assertTrue(self.store.read().is_paused(), "religado, voltou a proteger")

    def test_o_arquivo_vence_a_copia_velha_do_ambiente(self):
        with mock.patch.dict(os.environ, {"GOVERNOR_ENABLED": "true"}):
            _liga("false")
            self.pausa()
            self.assertFalse(self.store.read().is_paused())


    def test_ambiente_do_projeto_nao_desliga(self):
        """Um settings do projeto injeta ambiente nos hooks: so o arquivo do dono desliga."""
        self.pausa()
        with mock.patch.dict(os.environ, {"GOVERNOR_ENABLED": "false"}):
            self.assertTrue(self.store.read().is_paused())


class SemMetricasTests(_Base):
    def test_outra_janela_no_teto_segura_mesmo_com_monitor_recem_iniciado(self):
        vencido = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        self.store.request_pause("usage_limit", 96.0, vencido, "five_hour")
        self.store.mark_waiting_for_reset(96.0, vencido, "five_hour", windows={
            "five_hour": {"utilization": 96.0}, "seven_day": {"utilization": 100.0}})
        self.prov.erro = "request failed: URLError"
        self.roda(60)
        self.assertTrue(self.store.read().is_paused())

    def test_acordar_o_computador_nao_libera_a_pausa(self):
        self.pausa(reset=None)
        self.prov.erro = "request failed: URLError"
        self.agora += 46 * 3600
        self.mon.run_once()
        self.assertTrue(self.store.read().is_paused())
        self.assertEqual(self.liberacoes(), [])
        self.assertLessEqual(self.mon.next_interval_s(), 10.0, "ao acordar, tenta logo de novo")

    def test_trinta_minutos_acordado_libera_uma_vez_e_nao_repausa(self):
        self.prov.util = 91.5
        self.mon.run_once()
        self.pausa(reset=None)
        self.prov.erro = "http 500"
        self.roda(31 * 60)
        self.assertFalse(self.store.read().is_paused())
        self.roda(60 * 60)
        self.assertFalse(self.store.read().is_paused())
        self.assertEqual(len(self.liberacoes()), 1)
        with open(self.cfg.log_file_path, encoding="utf-8") as log:
            self.assertIn("RESUME reason=metrics_timeout", log.read())

    def test_reset_previsto_que_ja_passou_libera_como_reset(self):
        self.pausa(reset=(datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat())
        self.prov.erro = "request failed: URLError"
        self.roda(60)
        self.assertFalse(self.store.read().is_paused())
        self.assertEqual(self.liberacoes(), [])
        self.assertEqual(len(self.remoto.textos), 1)

    def test_sem_login_avisa_uma_vez(self):
        self.prov.erro = "accessToken missing"
        self.roda(40 * 60)
        self.assertEqual(len([t for t in self.remoto.textos if "login" in t]), 1, self.remoto.textos)


if __name__ == "__main__":
    unittest.main()
