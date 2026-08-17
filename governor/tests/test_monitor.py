import os
import unittest
from datetime import timedelta

from governor.monitor import Monitor, SingleInstanceLock, _pid_alive
import governor.monitor as mon
from governor.inflight import InflightTracker
from governor.state_store import GlobalPauseStateStore, PAUSED_WAITING_FOR_RESET
from .base import GovernorTestCase
from .fakes import FakeProvider, base_dt


class TestSingleInstanceLock(GovernorTestCase):
    def test_pid_alive(self):
        self.assertTrue(_pid_alive(os.getpid()))
        self.assertFalse(_pid_alive(999999))

    def test_acquire_and_release(self):
        p = os.path.join(self.tmpdir, "x.lock")
        lk = SingleInstanceLock(p)
        self.assertTrue(lk.acquire())
        self.assertEqual(lk.existing_pid(), os.getpid())
        lk.release()
        self.assertIsNone(lk.existing_pid())

    def test_takeover_stale(self):
        p = os.path.join(self.tmpdir, "x.lock")
        with open(p, "w") as f:
            f.write("999999")
        lk = SingleInstanceLock(p)
        self.assertFalse(lk.is_another_instance_running())
        self.assertTrue(lk.acquire())

    def test_blocked_by_live_instance(self):
        p = os.path.join(self.tmpdir, "x.lock")
        with open(p, "w") as f:
            f.write(str(os.getpid() + 1))
        orig = mon._pid_alive
        mon._pid_alive = lambda pid: True
        try:
            lk = SingleInstanceLock(p)
            self.assertTrue(lk.is_another_instance_running())
            self.assertFalse(lk.acquire())
        finally:
            mon._pid_alive = orig


class TestMonitorCycle(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)
        self.fp = FakeProvider()
        self.m = Monitor(config=self.cfg, provider=self.fp, store=self.store)
        self.base = base_dt()

    def test_normal_running(self):
        self.fp.set(50.0, self.base)
        self.m.run_once()
        s = self.store.read()
        self.assertTrue(s.allows_execution())
        self.assertFalse(s.is_paused())

    def test_pause_on_threshold(self):
        self.fp.set(96.0, self.base)
        self.m.run_once()
        s = self.store.read()
        self.assertEqual(s.state, PAUSED_WAITING_FOR_RESET)
        self.assertFalse(s.allows_execution())

    def test_stays_paused_same_window(self):
        self.fp.set(96.0, self.base); self.m.run_once()
        self.fp.set(96.0, self.base); self.m.run_once()
        self.assertTrue(self.store.read().is_paused())

    def test_resume_on_resets_advanced(self):
        # The post-reset reading has to be genuinely low. It used to be 94, which cleared the
        # single 95 ceiling; `five_hour` now has its own ceiling of 92, so 94 is still over it
        # and resuming there would re-pause on the very next cycle.
        self.fp.set(96.0, self.base); self.m.run_once()
        self.fp.set(20.0, self.base + timedelta(hours=5)); self.m.run_once()
        self.assertTrue(self.store.read().allows_execution())

    def test_resume_on_resource_available(self):
        self.fp.set(97.0, self.base); self.m.run_once()
        self.assertTrue(self.store.read().is_paused())
        self.fp.set(30.0, self.base); self.m.run_once()
        self.assertTrue(self.store.read().allows_execution())

    def test_inflight_pushes_over_threshold(self):
        # util 90 sozinho não pausa; com 2 chamadas in-flight (2*1.0%) vira 92 ≥ 92 → pausa.
        # Os números mudaram com o teto próprio de `five_hour` (92, antes 95 para todas as
        # janelas); a propriedade sob teste é a mesma.
        tr = InflightTracker(self.cfg)
        m = Monitor(config=self.cfg, provider=self.fp, store=self.store, inflight=tr)
        self.fp.set(90.0, self.base)
        m.run_once()
        self.assertFalse(self.store.read().is_paused())  # 90 < 92
        tr.record_start(); tr.record_start()
        self.fp.set(90.0, self.base)
        m.run_once()
        self.assertTrue(self.store.read().is_paused())    # 90 + 2 = 92 ≥ 92

    def test_metrics_unavailable_fail_open(self):
        self.store.mark_running()
        v = self.store.read().version
        self.fp.fail()
        self.m.run_once()
        self.assertEqual(self.store.read().version, v)
        self.assertTrue(self.store.read().allows_execution())


class TestPublicacaoDoMenu(GovernorTestCase):
    """SUB-ETAPA-B-20260814-01-04: no híbrido, o broker pode não existir no start do daemon —
    a publicação do menu falhava UMA vez, em silêncio, para sempre (célula B8 do gate)."""

    def setUp(self):
        super().setUp()
        self.m = Monitor(config=self.cfg, provider=FakeProvider(),
                         store=GlobalPauseStateStore(self.cfg))

    def test_falha_devolve_false_para_o_retry_por_ciclo(self):
        from unittest import mock
        with mock.patch("governor.config_trigger.register_commands",
                        side_effect=RuntimeError("broker ainda nao subiu")):
            self.assertFalse(self.m._publicar_menu_do_bot(primeira=True))
        with mock.patch("governor.config_trigger.register_commands", return_value=False):
            self.assertFalse(self.m._publicar_menu_do_bot())

    def test_sucesso_devolve_true_e_encerra_o_retry(self):
        from unittest import mock
        with mock.patch("governor.config_trigger.register_commands", return_value=True):
            self.assertTrue(self.m._publicar_menu_do_bot())


class TestAmbienteDoFilho(GovernorTestCase):
    """SUB-ETAPA-B-20260814-01-05: `spawn_detached` tem de compor `{**os.environ,
    **settings.json:env}` — a MESMA leitura de `health.py` — ou restart de shell puro sobe o
    daemon em `legacy` com `hybrid` gravado no arquivo (medido no Bloco B do gate)."""

    def _com_settings(self, env_block):
        import json
        # A raiz que `settings_path()` resolve: o CLAUDE_CONFIG_DIR isolado do GovernorTestCase.
        raiz = os.environ["CLAUDE_CONFIG_DIR"]
        os.makedirs(raiz, exist_ok=True)
        with open(os.path.join(raiz, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"env": env_block}, f)

    def test_bloco_env_do_settings_entra_no_ambiente_do_filho(self):
        self._com_settings({"GATEKEEPER_REMOTE_MODE": "hybrid", "GATEKEEPER_TESTE_INT": 7})
        ambiente = mon._ambiente_do_filho()
        self.assertEqual(ambiente.get("GATEKEEPER_REMOTE_MODE"), "hybrid")
        # Popen(env=...) recusa não-string no Windows: valores viram str.
        self.assertEqual(ambiente.get("GATEKEEPER_TESTE_INT"), "7")

    def test_sem_settings_o_ambiente_e_o_do_processo(self):
        ambiente = mon._ambiente_do_filho()
        self.assertEqual(ambiente.get("CLAUDE_CONFIG_DIR"), os.environ["CLAUDE_CONFIG_DIR"])

    def test_settings_tem_precedencia_sobre_o_processo(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"GATEKEEPER_REMOTE_MODE": "legacy"}):
            self._com_settings({"GATEKEEPER_REMOTE_MODE": "hybrid"})
            self.assertEqual(mon._ambiente_do_filho().get("GATEKEEPER_REMOTE_MODE"), "hybrid")


if __name__ == "__main__":
    unittest.main()
