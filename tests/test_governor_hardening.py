import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from governor.config import load_config
from governor.metrics import MetricsUnavailable, UsageSnapshot, UsageWindow
from governor.monitor import Monitor
from governor.recovery import SessionRecoveryManager, ST_ABANDONED, ST_RESUMED, ST_WAITING
import governor_barrier as barrier
from governor.reset_detector import ResetDetector
from governor.state_store import GlobalPauseStateStore


class FakeProvider:
    def __init__(self, snapshots=None, error=None):
        self.snapshots = list(snapshots or [])
        self.error = error

    def fetch_usage(self):
        if self.error:
            raise self.error
        return self.snapshots.pop(0)


class GovernorHardeningTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="gk-governor-"))
        self.previous = dict(os.environ)
        os.environ.update({
            "CLAUDE_CONFIG_DIR": str(self.temp),
            "GOVERNOR_STATE_FILE_PATH": str(self.temp / "governor" / "state.json"),
            "GOVERNOR_LOCK_FILE_PATH": str(self.temp / "governor" / "monitor.lock"),
            "GOVERNOR_LOG_FILE_PATH": str(self.temp / "governor" / "governor.log"),
            "GOVERNOR_CHECKPOINT_PATH": str(self.temp / "governor" / "checkpoint.json"),
            "GOVERNOR_INFLIGHT_DIR_PATH": str(self.temp / "governor" / "inflight"),
            "GOVERNOR_MINIMUM_AVAILABLE_PERCENTAGE_TO_RESUME": "50",
            "GOVERNOR_METRICS_FAILOPEN_AFTER_MS": "600000",
            # Sem isto, tres testes desta classe faziam `getUpdates` REAL contra o bot do dono.
            # `governor/config.py` chama `load_secrets_into_environ()` no import, o que poe o token
            # do cofre em `os.environ`; `monitor.run_once` chega a `config_trigger.serve`, que faz
            # long-poll pelo transporte compartilhado. O teste e sobre pausa e retomada por
            # pressao de uso — a perna remota e incidental, e a chamada de rede tornava o resultado
            # dependente de conectividade: com a rede bloqueada, os tres reprovavam.
            #
            # `GATEKEEPER_REMOTE=""` e o contrato publico para desligar todas as funcoes Telegram.
            # O token vai junto por defesa em profundidade: se algum caminho deixar de consultar a
            # primeira chave, sem credencial ainda nao ha requisicao. E o mesmo par que
            # `governor/tests/base.py` neutraliza — esta classe nao herda daquela base.
            "GATEKEEPER_REMOTE": "",
            "GATEKEEPER_REMOTE_TOKEN": "",
            "GATEKEEPER_REMOTE_CHAT_ID": "",
        })
        self.cfg = load_config()

    def tearDown(self):
        os.environ.clear(); os.environ.update(self.previous)
        shutil.rmtree(self.temp, ignore_errors=True)

    def snapshot(self, windows):
        return UsageSnapshot(windows=windows, fetched_at_monotonic=1.0, fetched_at_wall=datetime.now(timezone.utc))

    def test_missing_window_is_unknown_not_available(self):
        detector = ResetDetector(self.cfg)
        self.assertEqual(detector.resource_status(None), "unknown")
        # Legacy helper remains fail-open; the hardened monitor uses resource_status directly.
        self.assertTrue(detector.is_resource_available(None))

    def test_monitor_persists_pressure_window_and_does_not_resume_when_missing(self):
        base = datetime.now(timezone.utc) + timedelta(hours=2)
        high = self.snapshot({
            "five_hour": UsageWindow("five_hour", 96.0, base),
            "seven_day": UsageWindow("seven_day", 30.0, base + timedelta(days=2)),
        })
        missing = self.snapshot({
            "seven_day": UsageWindow("seven_day", 31.0, base + timedelta(days=2)),
        })
        store = GlobalPauseStateStore(self.cfg)
        monitor = Monitor(config=self.cfg, provider=FakeProvider([high, missing]), store=store)
        monitor.run_once()
        paused = store.read()
        self.assertTrue(paused.is_paused())
        self.assertEqual(paused.pressure_window, "five_hour")
        monitor.run_once()
        self.assertTrue(store.read().is_paused())
        self.assertEqual(store.read().pressure_window, "five_hour")

    def test_metrics_failure_preserves_pause_before_explicit_timeout(self):
        store = GlobalPauseStateStore(self.cfg)
        store.request_pause("test", 96, None, "five_hour")
        store.mark_waiting_for_reset(96, None, "five_hour")
        clock = {"value": 10.0}
        monitor = Monitor(
            config=self.cfg,
            provider=FakeProvider(error=MetricsUnavailable("offline")),
            store=store,
            clock=lambda: clock["value"],
        )
        monitor.run_once()
        self.assertTrue(store.read().is_paused())
        self.assertIsNotNone(store.read().metrics_unavailable_since)

    def test_legacy_checkpoint_api_uses_concurrent_journal(self):
        captured = []
        recovery = SessionRecoveryManager(self.cfg, notifier=lambda _c, message: captured.append(message))
        barrier.write_checkpoint(self.cfg, {"session_id": "sess-legacy", "cwd": str(self.temp)}, "Edit")
        self.assertEqual(recovery.read_checkpoint()["status"], ST_WAITING)
        recovery.mark_abandoned()
        self.assertEqual(recovery.read_checkpoint()["status"], ST_ABANDONED)
        notice = recovery.check_and_notify(True)
        self.assertIn("claude --resume sess-legacy", notice)
        self.assertEqual(recovery.read_checkpoint()["status"], ST_RESUMED)
        self.assertEqual(len(captured), 1)

    def test_barrier_with_legacy_recovery_marks_latest_record_resumed(self):
        store = GlobalPauseStateStore(self.cfg)
        store.request_pause("usage_limit", 99.0, None)
        barrier.write_checkpoint(self.cfg, {"session_id": "sess-release", "cwd": str(self.temp)}, "Read")
        recovery = SessionRecoveryManager(self.cfg)
        calls = {"count": 0}
        def release(_seconds):
            calls["count"] += 1
            if calls["count"] == 1:
                store.mark_running()
        barrier.run(
            {"session_id": "sess-release", "cwd": str(self.temp), "tool_name": "Read"},
            env={}, store=store, config=self.cfg, recovery=recovery, sleep_fn=release,
        )
        self.assertEqual(recovery.read_checkpoint()["status"], ST_RESUMED)

    def test_positive_available_capacity_resumes(self):
        base = datetime.now(timezone.utc) + timedelta(hours=2)
        store = GlobalPauseStateStore(self.cfg)
        store.request_pause("test", 96, base.isoformat(), "five_hour")
        store.mark_waiting_for_reset(96, base.isoformat(), "five_hour")
        low = self.snapshot({"five_hour": UsageWindow("five_hour", 20.0, base)})
        monitor = Monitor(config=self.cfg, provider=FakeProvider([low]), store=store)
        monitor.run_once()
        self.assertTrue(store.read().allows_execution())
        self.assertFalse(store.read().is_paused())


    def test_barrier_writes_legacy_checkpoint_mirror(self):
        from governor.state_store import GlobalPauseStateStore
        store = GlobalPauseStateStore(self.cfg)
        store.request_pause("usage_limit", 99.0, "R")
        flip = {"n": 0}
        def sleep(_):
            flip["n"] += 1
            store.mark_running()
        barrier.run({"session_id": "legacy-session", "transcript_path": "/tmp/t.jsonl", "cwd": self.temp, "tool_name": "Edit"}, env={}, store=store, config=self.cfg, sleep_fn=sleep)
        with open(self.cfg.checkpoint_path, encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload["sessionId"], "legacy-session")
        self.assertEqual(payload["pauseReason"], "usage_limit")
        self.assertEqual(payload["blockedExecutions"][0]["tool"], "Edit")

class MiniAppEnsureTests(unittest.TestCase):
    def test_desligada_nao_chama_ensure(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=False), \
                mock.patch("suite_core.miniapp.api_process.ensure_miniapp") as ens:
            m._ensure_miniapp_if_enabled()
        ens.assert_not_called()

    def test_ligada_chama_ensure_e_tunel(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True), \
                mock.patch("suite_core.miniapp.api_process.ensure_miniapp",
                           return_value={"ok": True, "code": "adopted", "reason": "x"}) as ens, \
                mock.patch("suite_core.miniapp.tunnel.ensure_tunnel",
                           return_value={"ok": True, "code": "external", "reason": "y"}) as tun, \
                mock.patch("suite_core.miniapp.tunnel.public_url", return_value=""), \
                mock.patch.object(mon, "_log"):
            m._ensure_miniapp_if_enabled()
        ens.assert_called_once()
        tun.assert_called_once()

    def test_url_do_tunel_muda_reregistra_menu_button(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        urls = iter(["https://a.trycloudflare.com", "https://b.trycloudflare.com"])
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True), \
                mock.patch("suite_core.miniapp.api_process.ensure_miniapp",
                           return_value={"ok": True, "code": "adopted", "reason": "x"}), \
                mock.patch("suite_core.miniapp.tunnel.ensure_tunnel",
                           return_value={"ok": True, "code": "external", "reason": "y"}), \
                mock.patch("suite_core.miniapp.tunnel.public_url", side_effect=lambda: next(urls)), \
                mock.patch("governor.config_trigger.register_menu_button", return_value=True) as reg, \
                mock.patch.object(mon, "_log"):
            m._ensure_miniapp_if_enabled()
            m._ensure_miniapp_if_enabled()
        self.assertEqual(reg.call_count, 2)

    def test_url_do_tunel_igual_nao_reregistra(self):
        from governor import monitor as mon
        m = mon.Monitor.__new__(mon.Monitor)
        m._config = mock.MagicMock()
        with mock.patch("suite_core.miniapp.flags.miniapp_enabled", return_value=True), \
                mock.patch("suite_core.miniapp.api_process.ensure_miniapp",
                           return_value={"ok": True, "code": "adopted", "reason": "x"}), \
                mock.patch("suite_core.miniapp.tunnel.ensure_tunnel",
                           return_value={"ok": True, "code": "external", "reason": "y"}), \
                mock.patch("suite_core.miniapp.tunnel.public_url", return_value="https://a.trycloudflare.com"), \
                mock.patch("governor.config_trigger.register_menu_button", return_value=True) as reg, \
                mock.patch.object(mon, "_log"):
            m._ensure_miniapp_if_enabled()
            m._ensure_miniapp_if_enabled()
        reg.assert_called_once()


if __name__ == "__main__":
    unittest.main()
