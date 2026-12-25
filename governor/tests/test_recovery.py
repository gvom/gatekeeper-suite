import os
import sys
import unittest

_HOOKS_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _HOOKS_DIR not in sys.path:
    sys.path.insert(0, _HOOKS_DIR)

import governor_barrier as barrier  # noqa: E402
from governor.recovery import SessionRecoveryManager, ST_WAITING, ST_ABANDONED, ST_RESUMED  # noqa: E402
from governor.state_store import GlobalPauseStateStore  # noqa: E402
from .base import GovernorTestCase  # noqa: E402


class TestRecovery(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.captured = []
        self.rec = SessionRecoveryManager(self.cfg, notifier=lambda c, m: self.captured.append(m))

    def _make_checkpoint(self, sid="sess-XYZ", tool="Edit"):
        barrier._create_recovery({"session_id": sid, "cwd": os.getcwd()}, tool, config=self.cfg)

    def test_no_checkpoint(self):
        self.assertIsNone(self.rec.pending())
        self.assertIsNone(self.rec.check_and_notify(True))

    def test_waiting_not_pending(self):
        self._make_checkpoint()
        self.assertEqual(self.rec.read_checkpoint()["status"], ST_WAITING)
        self.assertIsNone(self.rec.pending())

    def test_resume_command(self):
        self._make_checkpoint(sid="sess-ABC")
        self.assertEqual(self.rec.resume_command(self.rec.read_checkpoint()), "claude --resume sess-ABC")

    def test_abandoned_pending_and_notify(self):
        self._make_checkpoint(sid="sess-XYZ")
        self.rec.mark_abandoned()
        self.assertIsNotNone(self.rec.pending())
        self.assertIsNone(self.rec.check_and_notify(False))  # sem reset
        self.assertEqual(len(self.captured), 0)
        msg = self.rec.check_and_notify(True)
        self.assertIn("claude --resume sess-XYZ", msg)
        self.assertEqual(len(self.captured), 1)
        self.assertIsNone(self.rec.pending())  # resolvido
        self.assertEqual(self.rec.read_checkpoint()["status"], ST_RESUMED)
        # idempotente
        self.assertIsNone(self.rec.check_and_notify(True))
        self.assertEqual(len(self.captured), 1)

    def _abandona(self, sid):
        rec = SessionRecoveryManager(self.cfg, notifier=lambda c, m: None)
        barrier._create_recovery({"session_id": sid, "cwd": os.getcwd()}, "Bash", config=self.cfg)
        rec.mark_abandoned()

    def test_doze_registros_da_mesma_sessao_viram_uma_mensagem(self):
        # Rodada 11: no reset de 13/10 16:00 sairam 12 mensagens iguais (um registro por
        # chamada presa na barreira, uma mensagem por registro).
        for _ in range(12):
            self._abandona("sess-MESMA")
        self._abandona("sess-OUTRA")
        msg = self.rec.check_and_notify(True)
        self.assertEqual(len(self.captured), 1)
        self.assertEqual(msg.count("claude --resume sess-MESMA"), 1)
        self.assertIn("claude --resume sess-OUTRA", msg)
        self.assertIsNone(self.rec.pending())

    def test_retomada_sem_reset_nao_avisa(self):
        self._abandona("sess-X")
        self.assertIsNone(self.rec.check_and_notify(False))
        self.assertEqual(self.captured, [])

    def test_barreira_reaproveita_registro_da_mesma_sessao(self):
        os.environ["GOVERNOR_HOOK_WAIT_TIMEOUT_MS"] = "1000"
        cfg = self.reload_cfg()
        store = GlobalPauseStateStore(cfg)
        store.request_pause("usage_limit", 99.0, None)
        tc = {"t": 0.0}
        for _ in range(5):
            barrier.run({"session_id": "sess-REP", "cwd": os.getcwd(), "tool_name": "Bash"},
                        env={}, store=store, config=cfg,
                        sleep_fn=lambda _: tc.__setitem__("t", tc["t"] + 0.6),
                        clock=lambda: tc["t"])
        from suite_core.recovery_journal import RecoveryJournal
        da_sessao = [r for r in RecoveryJournal().list() if r.session_id == "sess-REP"]
        self.assertEqual(len(da_sessao), 1)

    def _roda_ate_o_teto(self, sid, *, pausa_global=False, pausa_sessao=True):
        import io
        from contextlib import redirect_stdout
        from suite_core.miniapp import session_pause
        os.environ["GOVERNOR_HOOK_WAIT_TIMEOUT_MS"] = "1000"
        cfg = self.reload_cfg()
        store = GlobalPauseStateStore(cfg)
        if pausa_global:
            store.request_pause("usage_limit", 99.0, None)
        if pausa_sessao:
            session_pause.pause(sid, reason="dono")
        tc = {"t": 0.0}
        saida = io.StringIO()
        with redirect_stdout(saida):
            rc = barrier.run({"session_id": sid, "cwd": os.getcwd(), "tool_name": "Bash"},
                             env={}, store=store, config=cfg,
                             sleep_fn=lambda _: tc.__setitem__("t", tc["t"] + 0.6),
                             clock=lambda: tc["t"])
        return rc, saida.getvalue().strip()

    def test_sessao_pausada_pelo_dono_no_teto_encerra_o_turno(self):
        # Rodada 11 / GATE-20261104-01: no teto a barreira soltava a ferramenta com a sessao
        # AINDA pausada (Bash 5h52, Write 5h50, Edit 11h40 nesta propria sessao em 14-15/10).
        import json as _json
        from suite_core.miniapp import session_pause
        rc, saida = self._roda_ate_o_teto("sess-DONO")
        self.assertEqual(rc, 0)
        envelope = _json.loads(saida)
        self.assertEqual(envelope["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIs(envelope["continue"], False)
        self.assertIn("pausada", envelope["stopReason"])
        self.assertTrue(session_pause.stopped_turn("sess-DONO"))

    def test_pausa_global_no_teto_continua_soltando(self):
        rc, saida = self._roda_ate_o_teto("sess-GLOBAL", pausa_global=True, pausa_sessao=False)
        self.assertEqual((rc, saida), (0, ""))

    def test_default_notifier_writes_notice(self):
        rec = SessionRecoveryManager(self.cfg)  # notifier default
        self._make_checkpoint(sid="sess-NOTE")
        rec.mark_abandoned()
        rec.check_and_notify(True)
        notice = os.path.join(os.path.dirname(self.cfg.checkpoint_path), "recovery_notice.txt")
        self.assertTrue(os.path.exists(notice))
        with open(notice, encoding="utf-8") as f:
            self.assertIn("claude --resume sess-NOTE", f.read())

    def test_barrier_cap_marks_abandoned(self):
        os.environ["GOVERNOR_HOOK_WAIT_TIMEOUT_MS"] = "1000"
        cfg = self.reload_cfg()
        store = GlobalPauseStateStore(cfg)
        store.request_pause("usage_limit", 99.0, None)
        barrier._create_recovery({"session_id": "sess-CAP", "cwd": os.getcwd()}, "Write", config=cfg)
        rec = SessionRecoveryManager(cfg, notifier=lambda c, m: None)
        tc = {"t": 0.0}
        barrier.run({"session_id": "sess-CAP", "cwd": os.getcwd(), "tool_name": "Write"},
                    env={}, store=store, config=cfg, recovery=rec,
                    sleep_fn=lambda _: tc.__setitem__("t", tc["t"] + 0.6),
                    clock=lambda: tc["t"])
        self.assertEqual(rec.read_checkpoint()["status"], ST_ABANDONED)

    def test_barrier_release_marks_resumed(self):
        os.environ["GOVERNOR_RESET_CHECK_INTERVAL_MS"] = "5"
        cfg = self.reload_cfg()
        store = GlobalPauseStateStore(cfg)
        store.request_pause("usage_limit", 99.0, None)
        barrier._create_recovery({"session_id": "sess-REL", "cwd": os.getcwd()}, "Read", config=cfg)
        rec = SessionRecoveryManager(cfg)
        flip = {"n": 0}
        def s(_):
            flip["n"] += 1
            if flip["n"] == 2:
                store.mark_running()
        barrier.run({"session_id": "sess-REL", "cwd": os.getcwd(), "tool_name": "Read"},
                    env={}, store=store, config=cfg, recovery=rec, sleep_fn=s)
        self.assertEqual(rec.read_checkpoint()["status"], ST_RESUMED)


if __name__ == "__main__":
    unittest.main()
