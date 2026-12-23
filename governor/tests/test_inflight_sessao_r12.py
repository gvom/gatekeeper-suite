"""Chamadas em voo por sessao (GATE-20261223-15): o fim de uma nao apaga a da outra."""
import io
import json
import os
import unittest
from unittest import mock

import governor_barrier as barrier
import governor_inflight_end as fim
from governor.inflight import InflightTracker
from governor.state_store import GlobalPauseStateStore

from .base import GovernorTestCase


class PorSessaoTests(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.t = InflightTracker(self.cfg)

    def test_fim_de_uma_sessao_nao_remove_a_da_outra(self):
        self.t.record_start("a")
        self.t.record_start("b")
        self.t.record_end("b")
        self.assertEqual((self.t.count(), self.t.count("a"), self.t.count("b")), (1, 1, 0))
        self.t.record_end("b")
        self.assertEqual(self.t.count("a"), 1, "fim sem par nao pode levar a da outra")

    def test_total_do_governor_continua_somando_todas(self):
        for sessao in ("a", "b", ""):
            self.t.record_start(sessao)
        self.assertEqual(self.t.count(), 3)
        self.t.record_end("")
        self.assertEqual((self.t.count(), self.t.count("a")), (2, 1))

    def test_fim_com_sessao_aproveita_marcador_antigo_sem_sessao(self):
        self.t.record_start()
        self.t.record_end("a")
        self.assertEqual(self.t.count(), 0)

    def test_os_dois_hooks_combinam_a_sessao(self):
        loja = GlobalPauseStateStore(self.cfg)
        for sessao in ("a", "b"):
            barrier.run({"session_id": sessao, "tool_name": "Read", "cwd": os.getcwd()}, env={},
                        store=loja, config=self.cfg)
        with mock.patch("sys.stdin", io.StringIO(json.dumps({"session_id": "b"}))):
            fim.main()
        self.assertEqual((self.t.count("a"), self.t.count("b")), (1, 0))


if __name__ == "__main__":
    unittest.main()
