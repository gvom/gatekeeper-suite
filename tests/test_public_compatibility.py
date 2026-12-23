"""Compatibility checks for the public v1 Governor API retained by the v2 overlay."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import governor_barrier as barrier
from governor.config import load_config
from governor.inflight import InflightTracker
from governor.metrics import MetricsUnavailable, UsageSnapshot, UsageWindow
from governor.monitor import Monitor
from governor.recovery import SessionRecoveryManager, ST_ABANDONED, ST_RESUMED, ST_WAITING
from governor.remote import RemoteInteractionBridge, combined_notifier
from governor.state_store import GlobalPauseStateStore, PAUSED_WAITING_FOR_RESET


class FakeProvider:
    def __init__(self):
        self.snap = None

    def set(self, util, reset_at, window="five_hour"):
        self.snap = UsageSnapshot({window: UsageWindow(window, util, reset_at)}, 1.0)

    def fail(self):
        self.snap = None

    def fetch_usage(self, force=False):
        if self.snap is None:
            raise MetricsUnavailable("fake")
        return self.snap


class TelegramRecorder:
    def __init__(self, from_chat="555", break_nonce=False):
        self.calls = []
        self.from_chat = from_chat
        self.break_nonce = break_nonce
        self.callback = None
        self.served = False

    def sent_texts(self):
        return [p.get("text", "") for method, p in self.calls if method == "sendMessage"]

    def __call__(self, method, params, timeout):
        self.calls.append((method, params))
        if method == "sendMessage":
            keyboard = params.get("reply_markup", {}).get("inline_keyboard")
            if keyboard:
                self.callback = keyboard[0][0]["callback_data"]
            return {"ok": True}
        if method == "answerCallbackQuery":
            return {"ok": True}
        if method == "getUpdates":
            if self.callback is None or self.served:
                return {"ok": True, "result": []}
            self.served = True
            data = self.callback
            if self.break_nonce:
                data = data.split(":", 1)[0] + ":deadbeef"
            return {"ok": True, "result": [{"update_id": 10, "callback_query": {
                "id": "c1", "from": {"id": self.from_chat}, "data": data,
            }}]}
        return {"ok": True}


class PublicGovernorCompatibilityTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix="gk-public-compat-"))
        self.previous = dict(os.environ)
        os.environ.update({
            # Keeps the Telegram lease and notification preferences out of the real
            # ~/.claude, where a live Gatekeeper approval would compete with them.
            "CLAUDE_CONFIG_DIR": str(self.temp / "claude"),
            "GATEKEEPER_UI_LANGUAGE": "pt",
            "GOVERNOR_STATE_FILE_PATH": str(self.temp / "state.json"),
            "GOVERNOR_CHECKPOINT_PATH": str(self.temp / "checkpoint.json"),
            "GOVERNOR_LOG_FILE_PATH": str(self.temp / "governor.log"),
            "GOVERNOR_LOCK_FILE_PATH": str(self.temp / "monitor.lock"),
            "GOVERNOR_INFLIGHT_DIR_PATH": str(self.temp / "inflight"),
            "GOVERNOR_RESET_CHECK_INTERVAL_MS": "5",
        })
        self.cfg = load_config()
        self.store = GlobalPauseStateStore(self.cfg)

    def tearDown(self):
        os.environ.clear(); os.environ.update(self.previous)
        shutil.rmtree(self.temp, ignore_errors=True)

    def test_state_store_retains_legacy_methods_and_fields(self):
        self.store.mark_running()
        paused = self.store.request_pause("usage_limit", 96.5, "R")
        self.assertFalse(paused.allows_execution())
        self.assertAlmostEqual(paused.remaining_usage, 3.5)
        waiting = self.store.mark_waiting_for_reset(98.7, "R")
        self.assertEqual(waiting.state, PAUSED_WAITING_FOR_RESET)
        version = waiting.version
        self.store.mark_waiting_for_reset(98.7, "R")
        self.assertEqual(self.store.read().version, version)

    def test_barrier_keeps_checkpoint_json_contract(self):
        self.store.request_pause("usage_limit", 99.0, "R")
        data = {"session_id": "s1", "transcript_path": "/t.jsonl", "cwd": str(self.temp), "tool_name": "Edit"}
        flip = {"n": 0}
        def sleep(_):
            flip["n"] += 1
            self.store.mark_running()
        self.assertEqual(barrier.run(data, env={}, store=self.store, config=self.cfg, sleep_fn=sleep), 0)
        payload = json.loads(Path(self.cfg.checkpoint_path).read_text(encoding="utf-8"))
        self.assertEqual(payload["sessionId"], "s1")
        self.assertEqual(payload["blockedExecutions"][0]["tool"], "Edit")

    def test_recovery_legacy_manager_api(self):
        barrier.write_checkpoint(self.cfg, {"session_id": "sess-XYZ", "cwd": str(self.temp)}, "Edit")
        captured = []
        manager = SessionRecoveryManager(self.cfg, notifier=lambda c, m: captured.append(m))
        self.assertEqual(manager.read_checkpoint()["status"], ST_WAITING)
        manager.mark_abandoned()
        self.assertEqual(manager.pending()["status"], ST_ABANDONED)
        message = manager.check_and_notify(True)
        self.assertIn("claude --resume sess-XYZ", message)
        self.assertEqual(manager.read_checkpoint()["status"], ST_RESUMED)

    def test_remote_bridge_timeout_default_bate_com_o_canonico(self):
        # Rodada 4, Fase 7: `GATEKEEPER_REMOTE_TIMEOUT` divergia -- `governor/remote.py` caia
        # pra "60" sem a env var, enquanto `gatekeeper.py`/`config_registry.py` usam "200"
        # (decisao do dono, P03, 2026-08-18). Sem `timeout=` explicito, o fallback tem de bater
        # com o canonico.
        os.environ.pop("GATEKEEPER_REMOTE_TIMEOUT", None)
        semvar = RemoteInteractionBridge(self.cfg, enabled=True, transport=TelegramRecorder(),
                                         chat_id="555")
        self.assertEqual(semvar._timeout, 200)
        os.environ["GATEKEEPER_REMOTE_TIMEOUT"] = "45"
        comvar = RemoteInteractionBridge(self.cfg, enabled=True, transport=TelegramRecorder(),
                                         chat_id="555")
        self.assertEqual(comvar._timeout, 45)

    def test_monitor_threshold_inflight_and_messages(self):
        provider = FakeProvider()
        recorder = TelegramRecorder()
        remote = RemoteInteractionBridge(self.cfg, enabled=True, transport=recorder, chat_id="555", timeout=1)
        tracker = InflightTracker(self.cfg)
        monitor = Monitor(config=self.cfg, provider=provider, store=self.store, remote=remote, inflight=tracker)
        reset = datetime(2026, 7, 23, 2, 0, tzinfo=timezone.utc)
        provider.set(94.0, reset); monitor.run_once()
        tracker.record_start(); tracker.record_start()
        provider.set(94.0, reset); monitor.run_once()
        self.assertTrue(self.store.read().is_paused())
        self.assertTrue(any("pausa preventiva" in text for text in recorder.sent_texts()))
        provider.set(20.0, reset); monitor.run_once()
        self.assertTrue(self.store.read().allows_execution())
        self.assertTrue(any("retomada" in text for text in recorder.sent_texts()))

    def test_remote_bridge_retains_authenticated_ask(self):
        recorder = TelegramRecorder()
        bridge = RemoteInteractionBridge(self.cfg, enabled=True, transport=recorder, chat_id="555", timeout=1)
        self.assertEqual(bridge.ask("Retomar?", [("Sim", "yes")]), "yes")
        wrong = RemoteInteractionBridge(self.cfg, enabled=True, transport=TelegramRecorder(from_chat="999"), chat_id="555", timeout=0)
        self.assertIsNone(wrong.ask("Q", [("A", "a")]))


if __name__ == "__main__":
    unittest.main()
