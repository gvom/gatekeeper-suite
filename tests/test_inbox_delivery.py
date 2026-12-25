"""Recibo de entrega do prompt mandado pela Mini App, e prazo dos pedidos."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from suite_core import session_inbox  # noqa: E402
from suite_core.miniapp import decision_inbox, routes, routes_sessions  # noqa: E402
from suite_core.miniapp.initdata import VerifiedInitData  # noqa: E402

VERIFIED = VerifiedInitData(user_id=1, auth_date=1)


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="recibo-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp)})
        patch.start()
        self.addCleanup(patch.stop)
        (self.tmp / "gatekeeper_secret.key").write_text("f" * 64, encoding="utf-8")


class DeliveryTests(_Base):
    def _estado(self, registro, depois=0.0):
        return session_inbox.delivery("s1", registro["nonce"], registro["ts"],
                                      clock=lambda: registro["ts"] / 1000 + depois)

    def test_na_fila_enquanto_o_arquivo_existe(self):
        registro = session_inbox.post("s1", "play", "continue")
        self.assertEqual(self._estado(registro), "queued")

    def test_entregue_quando_o_mod_apaga_no_prazo(self):
        registro = session_inbox.post("s1", "play", "continue")
        (session_inbox.inbox_dir("s1") / f"{registro['nonce']}.json").unlink()
        self.assertEqual(self._estado(registro, 5), "delivered")

    def test_fora_do_prazo_nunca_afirma_entrega(self):
        registro = session_inbox.post("s1", "play", "continue")
        self.assertEqual(self._estado(registro, 121), "unconfirmed")
        (session_inbox.inbox_dir("s1") / f"{registro['nonce']}.json").unlink()
        self.assertEqual(self._estado(registro, 121), "unconfirmed")

    def test_identificador_invalido(self):
        for nonce in ("../x", "", "g" * 32, None):
            with self.assertRaises(session_inbox.InboxError):
                session_inbox.delivery("s1", nonce, 1)

    def test_rota(self):
        registro = session_inbox.post("s1", "play", "continue")
        consulta = {"nonce": registro["nonce"], "ts": str(registro["ts"])}
        self.assertEqual(routes_sessions.sessions_prompt_state(VERIFIED, consulta, "s1"),
                         (200, {"ok": True, "state": "queued"}))
        for ruim in ({}, {**consulta, "ts": "x"}, {**consulta, "nonce": "../x"}):
            self.assertEqual(routes_sessions.sessions_prompt_state(VERIFIED, ruim, "s1")[0], 400, ruim)


class DeadlineTests(_Base):
    def _card(self, ttl=60.0, idade=0.0):
        return decision_inbox.post_card("permission", {"tool": "Bash", "tier": "low", "detail": "ls -la"},
                                        ["a", "d"], ttl, session_id="s1", clock=lambda: time.time() - idade)

    def test_pedido_traz_prazo_e_resumo(self):
        card = self._card()
        [item] = routes.pending(VERIFIED, {})[1]["cards"]
        self.assertEqual((item["tool"], item["tier"], item["detail"]), ("Bash", "low", "ls -la"))
        self.assertAlmostEqual(item["deadline"], card.ts + 60, places=3)
        corpo = routes.card_get(VERIFIED, {}, card.id)[1]
        self.assertEqual(corpo["state"], "open")
        self.assertAlmostEqual(corpo["deadline"], card.ts + 60, places=3)

    def test_vencido_e_dito_como_vencido(self):
        card = self._card(ttl=10, idade=30)
        self.assertEqual(routes.card_get(VERIFIED, {}, card.id)[1]["state"], "expired")
        self.assertEqual(routes.card_answer(VERIFIED, {"decision": "a"}, card.id),
                         (409, {"ok": False, "code": "expired"}))


if __name__ == "__main__":
    unittest.main()
