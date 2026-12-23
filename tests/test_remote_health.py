"""Regression cover for the Telegram approval path.

Three levels exist and they prove different things:

  * these tests, with a fake transport — guard the logic, run in CI, catch a refactor that
    reintroduces a defect;
  * `gatekeeper-suite remote check` — unattended, hits the real API, proves the token, the
    chat id and that a message really materialises;
  * `gatekeeper-suite remote confirm` — one tap, proves the click round-trip.

Only the first can run unattended AND offline, so every failure mode seen in production gets
a case here, keyed to what actually happened.
"""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core.remote_health import (  # noqa: E402
    RemoteUnconfigured, confirm_receipt, credentials, probe_remote,
)

ENV = {"GATEKEEPER_REMOTE_TOKEN": "8:tok", "GATEKEEPER_REMOTE_CHAT_ID": "42"}


class FakeClock:
    """Monotonic clock the tests advance by hand, so a 5 minute wait costs nothing."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeLease:
    def __init__(self, granted: bool = True) -> None:
        self.granted = granted
        self.released = False

    def acquire(self, timeout: float = 0.0) -> bool:
        return self.granted

    def release(self) -> None:
        self.released = True


def transport_from(script, clock=None):
    """Builds a transport from {method: response | callable | Exception}.

    A long-poll `getUpdates` advances the clock by the timeout it was given. Without that the
    fake clock never moves, the deadline never arrives and the wait loop spins forever —
    which is exactly what a real poll does NOT do, so the model has to include it.
    """
    calls = []

    def call(method, params, timeout=20.0):
        calls.append((method, dict(params), timeout))
        if clock is not None and method == "getUpdates" and params.get("timeout"):
            clock.advance(float(params["timeout"]))
        entry = script.get(method, {"ok": True, "result": {}})
        if isinstance(entry, list):
            entry = entry.pop(0) if len(entry) > 1 else entry[0]
        if callable(entry):
            entry = entry(params)
        if isinstance(entry, BaseException):
            raise entry
        return entry

    call.calls = calls
    return call


def ok_send(message_id=7, chat_id="42"):
    return {"ok": True, "result": {"message_id": message_id, "chat": {"id": chat_id}}}


class CredentialTests(unittest.TestCase):
    def test_reads_the_names_the_guard_reads(self):
        self.assertEqual(credentials(ENV), ("8:tok", "42"))

    def test_blank_is_not_configured(self):
        self.assertEqual(credentials({"GATEKEEPER_REMOTE_TOKEN": "   "}), ("", ""))


class ProbeTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def test_unconfigured_is_reported_not_raised(self):
        probe = probe_remote({})
        self.assertFalse(probe.ok)
        self.assertFalse(probe.configured)
        self.assertIn("token", probe.detail)
        self.assertIn("chat_id", probe.detail)

    def test_happy_path_walks_every_step(self):
        transport = transport_from({
            "getMe": {"ok": True, "result": {"username": "guard_bot"}},
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": ok_send(),
            "editMessageText": {"ok": True, "result": {}},
            "deleteMessage": {"ok": True, "result": True},
        })
        probe = probe_remote(ENV, transport=transport, clock=FakeClock())
        self.assertTrue(probe.ok, probe.detail)
        self.assertEqual(probe.bot, "guard_bot")
        self.assertEqual([s.name for s in probe.steps],
                         ["getMe", "getUpdates", "sendMessage", "editMessageText",
                          "deleteMessage"])
        self.assertTrue(all(step.ok for step in probe.steps))
        # A mensagem de sonda nao pode notificar o dono a cada diagnostico.
        send = next(c for c in transport.calls if c[0] == "sendMessage")
        self.assertTrue(send[1].get("disable_notification"))
        # E nao pode ficar na conversa.
        self.assertIn("deleteMessage", [c[0] for c in transport.calls])

    def test_revoked_token_stops_at_authentication(self):
        # 401 chega em menos de um segundo e e um diagnostico completamente diferente do 502.
        transport = transport_from({
            "getMe": {"ok": False, "error_code": 401, "description": "Unauthorized"},
        })
        probe = probe_remote(ENV, transport=transport, clock=FakeClock())
        self.assertFalse(probe.ok)
        self.assertFalse(probe.delivered)
        self.assertIn("401", probe.steps[-1].detail)
        self.assertIn("BotFather", probe.remediation)
        # Nao adianta tentar enviar depois de a autenticacao falhar.
        self.assertEqual([c[0] for c in transport.calls], ["getMe"])

    def test_wedged_bot_backend_is_distinguished_from_a_bad_token(self):
        # O incidente de 27/07: a autenticacao passava e o backend do bot nao respondia,
        # entao o frontend do Telegram devolvia 502 depois de ~16s.
        transport = transport_from({
            "getMe": {"ok": True, "result": {"username": "guard_bot"}},
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": {"ok": False, "error_code": 502, "description": "Bad Gateway"},
        })
        probe = probe_remote(ENV, transport=transport, clock=FakeClock())
        self.assertFalse(probe.ok)
        self.assertFalse(probe.delivered)
        self.assertIn("502", probe.steps[-1].detail)
        self.assertIn("Telegram", probe.remediation)

    def test_a_hanging_transport_is_a_result_not_a_crash(self):
        transport = transport_from({
            "getMe": {"ok": True, "result": {"username": "guard_bot"}},
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": TimeoutError("The read operation timed out"),
        })
        probe = probe_remote(ENV, transport=transport, clock=FakeClock())
        self.assertFalse(probe.delivered)
        self.assertIn("TimeoutError", probe.steps[-1].detail)

    def test_message_landing_in_another_chat_is_a_failure(self):
        # Entregue, mas onde o dono nunca veria. Um "ok" aqui seria um falso verde.
        transport = transport_from({
            "getMe": {"ok": True, "result": {"username": "guard_bot"}},
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": ok_send(chat_id="999"),
        })
        probe = probe_remote(ENV, transport=transport, clock=FakeClock())
        self.assertFalse(probe.ok)
        self.assertIn("999", probe.detail)
        self.assertIn("CHAT_ID", probe.remediation)

    def test_uneditable_message_fails_because_expiry_depends_on_it(self):
        # A expiracao retira o teclado com editMessageText. Se essa chamada falha, um teclado
        # vivo nunca e retratado — e nenhum envio bem-sucedido revelaria isso.
        transport = transport_from({
            "getMe": {"ok": True, "result": {"username": "guard_bot"}},
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": ok_send(),
            "editMessageText": {"ok": False, "error_code": 400,
                                "description": "message can't be edited"},
            "deleteMessage": {"ok": True},
        })
        probe = probe_remote(ENV, transport=transport, clock=FakeClock())
        self.assertFalse(probe.ok)
        self.assertIn("editada", probe.detail)
        self.assertFalse(next(s for s in probe.steps if s.name == "editMessageText").ok)

    def test_conflicting_poller_is_surfaced_without_blocking_delivery(self):
        # 409 significa que a resposta do dono chegaria a OUTRO processo.
        transport = transport_from({
            "getMe": {"ok": True, "result": {"username": "guard_bot"}},
            "getUpdates": {"ok": False, "error_code": 409, "description": "Conflict"},
            "sendMessage": ok_send(),
            "editMessageText": {"ok": True},
            "deleteMessage": {"ok": True},
        })
        probe = probe_remote(ENV, transport=transport, clock=FakeClock())
        self.assertTrue(probe.delivered)
        self.assertFalse(probe.poll_ready)
        self.assertFalse(probe.ok)
        self.assertIn("long-poll", probe.remediation)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        idioma = mock.patch.dict(os.environ, {"GATEKEEPER_UI_LANGUAGE": "pt"})
        idioma.start()
        self.addCleanup(idioma.stop)

    def _click(self, data, sender="42", update_id=5):
        return {"ok": True, "result": [{
            "update_id": update_id,
            "callback_query": {"id": "cq1", "from": {"id": sender}, "data": data},
        }]}

    def test_unconfigured_raises(self):
        with self.assertRaises(RemoteUnconfigured):
            confirm_receipt({})

    def test_single_button_and_declared_expiry(self):
        clock = FakeClock()
        transport = transport_from({
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": ok_send(),
            "editMessageText": {"ok": True},
        }, clock)
        confirm_receipt(ENV, transport=transport, timeout=300, nonce="ab12",
                        clock=clock, sleep=lambda _s: None,
                        lease_factory=lambda: FakeLease())
        send = next(c for c in transport.calls if c[0] == "sendMessage")
        keyboard = send[1]["reply_markup"]["inline_keyboard"]
        self.assertEqual(len(keyboard), 1, "uma linha")
        self.assertEqual(len(keyboard[0]), 1, "um unico botao")
        self.assertEqual(keyboard[0][0]["text"], "✅ Confirmar recebimento")
        self.assertEqual(keyboard[0][0]["callback_data"], "r:ab12")
        self.assertIn("5 min", send[1]["text"])

    def test_tap_confirms_and_answers_the_callback(self):
        clock = FakeClock()

        def updates(params):
            return self._click("r:ab12") if params.get("timeout") else {"ok": True, "result": []}

        transport = transport_from({
            "getUpdates": updates,
            "sendMessage": ok_send(),
            "answerCallbackQuery": {"ok": True},
            "editMessageText": {"ok": True},
        }, clock)
        result = confirm_receipt(ENV, transport=transport, timeout=300, nonce="ab12",
                                 clock=clock, sleep=lambda _s: None,
                                 lease_factory=lambda: FakeLease())
        self.assertTrue(result.confirmed, result.detail)
        self.assertEqual(result.message_id, 7)
        # Sem answerCallbackQuery o botao fica girando no aparelho do dono.
        self.assertIn("answerCallbackQuery", [c[0] for c in transport.calls])
        final = [c for c in transport.calls if c[0] == "editMessageText"][-1]
        self.assertIn("confirmado", final[1]["text"])

    def test_a_click_from_another_chat_never_confirms(self):
        clock = FakeClock()
        transport = transport_from({
            "getUpdates": lambda p: (self._click("r:ab12", sender="999")
                                     if p.get("timeout") else {"ok": True, "result": []}),
            "sendMessage": ok_send(),
            "editMessageText": {"ok": True},
        }, clock)
        result = confirm_receipt(ENV, transport=transport, timeout=300, nonce="ab12",
                                 clock=clock, sleep=lambda _s: None,
                                 lease_factory=lambda: FakeLease())
        self.assertFalse(result.confirmed)
        self.assertNotIn("answerCallbackQuery", [c[0] for c in transport.calls])

    def test_a_stale_nonce_never_confirms(self):
        # Um clique numa mensagem de teste anterior nao pode dar verde nesta.
        clock = FakeClock()
        transport = transport_from({
            "getUpdates": lambda p: (self._click("r:velho")
                                     if p.get("timeout") else {"ok": True, "result": []}),
            "sendMessage": ok_send(),
            "editMessageText": {"ok": True},
        }, clock)
        result = confirm_receipt(ENV, transport=transport, timeout=300, nonce="ab12",
                                 clock=clock, sleep=lambda _s: None,
                                 lease_factory=lambda: FakeLease())
        self.assertFalse(result.confirmed)

    def test_old_clicks_are_discarded_before_asking(self):
        clock = FakeClock()
        transport = transport_from({
            "getUpdates": {"ok": True, "result": [{"update_id": 77}]},
            "sendMessage": ok_send(),
            "editMessageText": {"ok": True},
        }, clock)
        confirm_receipt(ENV, transport=transport, timeout=60, nonce="ab12", clock=clock,
                        sleep=lambda _s: None, lease_factory=lambda: FakeLease())
        polls = [c for c in transport.calls if c[0] == "getUpdates"]
        self.assertEqual(polls[1][1]["offset"], 78, "o offset deve pular o clique antigo")

    def test_expiry_retracts_the_keyboard(self):
        clock = FakeClock()
        transport = transport_from({
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": ok_send(),
            "editMessageText": {"ok": True},
        }, clock)
        result = confirm_receipt(ENV, transport=transport, timeout=300, nonce="ab12",
                                 clock=clock, sleep=lambda _s: None,
                                 lease_factory=lambda: FakeLease())
        self.assertFalse(result.confirmed)
        final = [c for c in transport.calls if c[0] == "editMessageText"][-1]
        self.assertIn("Expirado", final[1]["text"])

    def test_a_busy_poll_lease_stops_the_check_instead_of_racing_the_hooks(self):
        transport = transport_from({"sendMessage": ok_send()})
        result = confirm_receipt(ENV, transport=transport, timeout=10,
                                 clock=FakeClock(), sleep=lambda _s: None,
                                 lease_factory=lambda: FakeLease(granted=False))
        self.assertFalse(result.confirmed)
        self.assertIn("long-poll", result.detail)
        self.assertEqual(transport.calls, [], "nao pode nem enviar disputando o poll")

    def test_the_lease_is_released_even_when_the_send_fails(self):
        lease = FakeLease()
        transport = transport_from({
            "getUpdates": {"ok": True, "result": []},
            "sendMessage": {"ok": False, "error_code": 502, "description": "Bad Gateway"},
        })
        result = confirm_receipt(ENV, transport=transport, timeout=10, clock=FakeClock(),
                                 sleep=lambda _s: None, lease_factory=lambda: lease)
        self.assertFalse(result.confirmed)
        self.assertTrue(lease.released)


if __name__ == "__main__":
    unittest.main()
