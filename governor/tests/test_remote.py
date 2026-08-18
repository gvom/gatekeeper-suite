import json
import os
import sys
import types
import unittest
from datetime import timedelta
from pathlib import Path

from suite_core.locks import FileLease
from suite_core.notifications import NotificationPreferenceStore
from suite_core.paths import suite_dir
from governor import remote as remote_module
from governor.remote import RemoteInteractionBridge, combined_notifier
from governor.monitor import Monitor
from governor.state_store import GlobalPauseStateStore
from .base import GovernorTestCase
from .fakes import FakeProvider, TelegramRecorder, base_dt

CHAT = "555"


class TestRemoteBridge(GovernorTestCase):
    def test_disabled_by_env(self):
        b = RemoteInteractionBridge(self.cfg)
        self.assertFalse(b.enabled)
        rec = TelegramRecorder()
        b._transport = rec
        self.assertFalse(b.notify("x"))
        self.assertEqual(len(rec.calls), 0)

    def test_enabled_notify(self):
        rec = TelegramRecorder()
        b = RemoteInteractionBridge(self.cfg, enabled=True, transport=rec, chat_id=CHAT, timeout=1)
        self.assertTrue(b.enabled)
        self.assertTrue(b.notify("aviso"))
        self.assertEqual(rec.calls[-1][0], "sendMessage")
        self.assertEqual(rec.calls[-1][1]["chat_id"], CHAT)

    def test_notify_transport_error_fail_open(self):
        def boom(*a):
            raise RuntimeError("net down")
        b = RemoteInteractionBridge(self.cfg, enabled=True, transport=boom, chat_id=CHAT)
        self.assertFalse(b.notify("x"))

    def test_falha_de_entrega_deixa_traco_classificado(self):
        """SUB-ETAPA-B-20260814-01-09: 6 de 24 conclusões chegaram e não havia COMO saber —
        a falha de envio não gerava telemetria. Agora gera, só com classe, nunca o texto."""
        from unittest import mock
        eventos = []

        def _grava(nome, dados):
            eventos.append((nome, dict(dados)))

        def boom(*a):
            raise RuntimeError("net down")

        with mock.patch("suite_core.telemetry.record_event", _grava):
            b = RemoteInteractionBridge(self.cfg, enabled=True, transport=boom, chat_id=CHAT)
            self.assertFalse(b.notify("segredo-que-nao-pode-vazar", event="completion"))
            nao_ok = RemoteInteractionBridge(
                self.cfg, enabled=True, chat_id=CHAT,
                transport=lambda *a: {"ok": False, "error_code": 429})
            self.assertFalse(nao_ok.notify("x", event="completion"))
        nomes = [n for n, _d in eventos]
        self.assertEqual(nomes, ["remote_notify_failed", "remote_notify_failed"])
        self.assertEqual(eventos[0][1]["cause"], "RuntimeError")
        self.assertEqual(eventos[1][1]["cause"], "api_not_ok")
        for _n, dados in eventos:
            self.assertNotIn("segredo", json.dumps(dados),
                             "o traco carregou o texto da mensagem")

    def test_desligado_por_escolha_nao_deixa_traco(self):
        """Desligado não é falha: traço aqui treinaria a ler ruído como incidente."""
        from unittest import mock
        eventos = []
        with mock.patch("suite_core.telemetry.record_event",
                        lambda nome, dados: eventos.append(nome)):
            b = RemoteInteractionBridge(self.cfg)  # enabled=False (sem env)
            b._transport = TelegramRecorder()
            self.assertFalse(b.notify("x"))
        self.assertEqual(eventos, [])

    def test_ask_authenticated(self):
        rec = TelegramRecorder(from_chat=CHAT)
        b = RemoteInteractionBridge(self.cfg, enabled=True, transport=rec, chat_id=CHAT, timeout=2)
        self.assertEqual(b.ask("Retomar?", [("Sim", "yes"), ("Não", "no")]), "yes")

    def test_ask_wrong_chat(self):
        rec = TelegramRecorder(from_chat="999")
        b = RemoteInteractionBridge(self.cfg, enabled=True, transport=rec, chat_id=CHAT, timeout=1)
        self.assertIsNone(b.ask("Q", [("A", "a")]))

    def test_ask_wrong_nonce(self):
        rec = TelegramRecorder(break_nonce=True)
        b = RemoteInteractionBridge(self.cfg, enabled=True, transport=rec, chat_id=CHAT, timeout=1)
        self.assertIsNone(b.ask("Q", [("A", "a")]))

    def test_ask_disabled(self):
        self.assertIsNone(RemoteInteractionBridge(self.cfg, enabled=False).ask("Q", [("A", "a")]))

    def test_combined_notifier(self):
        rec = TelegramRecorder()
        b = RemoteInteractionBridge(self.cfg, enabled=True, transport=rec, chat_id=CHAT)
        combined_notifier(b)(self.cfg, "msg-recovery")
        notice = os.path.join(os.path.dirname(self.cfg.checkpoint_path), "recovery_notice.txt")
        self.assertTrue(os.path.exists(notice))
        self.assertTrue(any(m == "sendMessage" and "msg-recovery" in p.get("text", "")
                            for (m, p) in rec.calls))


class TestMonitorRemoteEvents(GovernorTestCase):
    def test_pause_and_resume_notify(self):
        store = GlobalPauseStateStore(self.cfg)
        rec = TelegramRecorder()
        bridge = RemoteInteractionBridge(self.cfg, enabled=True, transport=rec, chat_id=CHAT, timeout=1)
        fp = FakeProvider()
        m = Monitor(config=self.cfg, provider=fp, store=store, remote=bridge)
        base = base_dt()
        fp.set(96.0, base); m.run_once()
        self.assertTrue(any("pausa preventiva" in t for t in rec.sent_texts()))
        fp.set(20.0, base); m.run_once()
        self.assertTrue(any("retomada" in t for t in rec.sent_texts()))

    def test_waiting_heartbeat_throttled(self):
        os.environ["GOVERNOR_HEARTBEAT_INTERVAL_MS"] = "1000"  # 1s
        cfg = self.reload_cfg()
        store = GlobalPauseStateStore(cfg)
        rec = TelegramRecorder()
        bridge = RemoteInteractionBridge(cfg, enabled=True, transport=rec, chat_id=CHAT, timeout=1)
        fp = FakeProvider()
        t = {"v": 100.0}
        m = Monitor(config=cfg, provider=fp, store=store, remote=bridge, clock=lambda: t["v"])
        base = base_dt()

        def hb():
            return sum(1 for x in rec.sent_texts() if "ainda pausado" in x)

        fp.set(96.0, base); m.run_once()            # pausa; heartbeat marcado em t=100
        t["v"] = 100.5; fp.set(96.0, base); m.run_once()   # +0.5s < 1s → sem heartbeat
        self.assertEqual(hb(), 0)
        t["v"] = 101.2; fp.set(96.0, base); m.run_once()   # +1.2s ≥ 1s → heartbeat
        self.assertEqual(hb(), 1)
        t["v"] = 101.3; fp.set(96.0, base); m.run_once()   # logo após → throttled
        self.assertEqual(hb(), 1)
        t["v"] = 102.5; fp.set(96.0, base); m.run_once()   # +interval → 2º heartbeat
        self.assertEqual(hb(), 2)


class ConfigIsolationTestCase(GovernorTestCase):
    """Governor tests must not share suite state with the installed runtime.

    `ask` serializes on a `telegram-poll` lease and the bridge reads notification
    preferences; without an isolated CLAUDE_CONFIG_DIR both resolve to the real
    ~/.claude, so a live Gatekeeper approval makes these tests fail, and the user's
    saved preferences decide whether notifications are emitted.
    """

    def _root(self):
        return Path(self.tmpdir).resolve()

    def test_suite_dir_is_isolated(self):
        self.assertTrue(suite_dir().is_relative_to(self._root()))

    def test_telegram_lease_is_isolated(self):
        lease = FileLease("telegram-poll")
        self.assertTrue(lease.path.is_relative_to(self._root()))

    def test_ask_serializes_on_the_isolated_lease(self):
        lease = FileLease("telegram-poll")
        self.assertTrue(lease.acquire())
        try:
            bridge = RemoteInteractionBridge(
                self.cfg, enabled=True, transport=TelegramRecorder(), chat_id=CHAT, timeout=1
            )
            self.assertIsNone(bridge.ask("Q", [("A", "a")]))
        finally:
            lease.release()

    def test_notification_preferences_are_isolated(self):
        self.assertTrue(NotificationPreferenceStore().path.is_relative_to(self._root()))


class _FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TransportResolutionTestCase(GovernorTestCase):
    """Governor must reach Telegram without depending on the Gatekeeper module."""

    def setUp(self):
        super().setUp()
        self.addCleanup(os.environ.pop, "GATEKEEPER_REMOTE_TOKEN", None)
        self._saved_module = sys.modules.get("gatekeeper")
        self.addCleanup(self._restore_module)
        sys.modules.pop("gatekeeper", None)

    def _restore_module(self):
        if self._saved_module is None:
            sys.modules.pop("gatekeeper", None)
        else:
            sys.modules["gatekeeper"] = self._saved_module

    def _install_fake_gatekeeper(self, with_api=True):
        module = types.ModuleType("gatekeeper")
        if with_api:
            module._tg_api = lambda method, params, timeout: {"ok": True, "via": "gatekeeper"}
        sys.modules["gatekeeper"] = module
        return module

    def _patch_urlopen(self, payload=None, recorder=None):
        """Substitui `urllib.request.urlopen`, e nao um alias do modulo.

        Ate a fase 4 `governor/remote.py` mantinha `_urlopen = urllib.request.urlopen` "para o
        teste substituir a camada HTTP sem mexer no urllib global", e este metodo trocava aquele
        alias. Com `_builtin_transport` delegando ao transporte compartilhado, o alias deixou de
        existir — e mesmo antes ele era um duble num nome que so o teste usava. A fronteira de
        verdade e `urlopen`, que e onde `suite_core.remote.telegram_direct` chega.
        """
        import urllib.request as _ureq

        def fake(request, timeout=None):
            if recorder is not None:
                recorder.append((request.full_url,
                                 json.loads(request.data.decode("utf-8")), timeout))
            return _FakeResponse(payload if payload is not None else {"ok": True})

        saved = _ureq.urlopen
        _ureq.urlopen = fake
        self.addCleanup(setattr, _ureq, "urlopen", saved)

    def test_reuses_already_imported_gatekeeper_transport(self):
        self._install_fake_gatekeeper()
        transport = remote_module._lazy_transport()
        self.assertIsNotNone(transport)
        self.assertEqual(transport("sendMessage", {}, 5).get("via"), "gatekeeper")

    def test_namespace_package_falls_back_to_builtin(self):
        # Regression: running from the repo root resolves `gatekeeper` to a namespace
        # package with no _tg_api, which previously made notify() fail silently.
        self._install_fake_gatekeeper(with_api=False)
        os.environ["GATEKEEPER_REMOTE_TOKEN"] = "123:abc"
        self._patch_urlopen()
        transport = remote_module._lazy_transport()
        self.assertIsNotNone(transport)
        self.assertTrue(transport("sendMessage", {"chat_id": CHAT}, 5).get("ok"))

    def test_builtin_transport_posts_to_telegram(self):
        os.environ["GATEKEEPER_REMOTE_TOKEN"] = "999:xyz"
        calls = []
        self._patch_urlopen(recorder=calls)
        result = remote_module._builtin_transport("sendMessage", {"chat_id": CHAT, "text": "oi"}, 15)
        self.assertTrue(result.get("ok"))
        url, body, timeout = calls[-1]
        self.assertEqual(url, "https://api.telegram.org/bot999:xyz/sendMessage")
        self.assertEqual(body["chat_id"], CHAT)
        self.assertEqual(timeout, 15)

    def test_no_transport_without_module_or_token(self):
        self.assertIsNone(remote_module._lazy_transport())

    def test_notify_without_gatekeeper_module(self):
        # Governor-only installations never receive gatekeeper.py (install.py copies it
        # only when the Gatekeeper component is selected).
        os.environ["GATEKEEPER_REMOTE_TOKEN"] = "123:abc"
        calls = []
        self._patch_urlopen(recorder=calls)
        bridge = RemoteInteractionBridge(self.cfg, enabled=True, chat_id=CHAT)
        self.assertTrue(bridge.notify("governor pausou", event="pause"))
        self.assertEqual(json.loads(json.dumps(calls[-1][1]))["text"], "governor pausou")

    def test_transport_available_reports_env_token(self):
        self.assertFalse(remote_module.transport_available({}))
        self.assertTrue(remote_module.transport_available({"GATEKEEPER_REMOTE_TOKEN": "1:a"}))


if __name__ == "__main__":
    unittest.main()
