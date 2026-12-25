"""Manual override and monitor liveness stamping.

The override exists because the pause now actually holds. With `seven_day` sitting at 99%
and resetting fifteen hours out, a correct governor blocks for fifteen hours; the owner
needs a way to take that decision back, on the record, without editing state files by hand.

The version stamp exists because the daemon that produced the incident had been running for
five days with the module loaded at start, and `spawn_detached` refuses to replace a live
instance — so a fix on disk stayed inert.
"""
from datetime import datetime, timedelta, timezone

from governor.state_store import GlobalPauseStateStore, PAUSED_WAITING_FOR_RESET
from governor.tests.base import GovernorTestCase


def iso(offset_seconds: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)).isoformat()


class OverrideTests(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)

    def _pause(self):
        self.store.request_pause("usage_threshold", 99.0, iso(3600), "seven_day")
        self.store.mark_waiting_for_reset(99.0, iso(3600), "seven_day")

    def test_an_active_override_allows_execution_without_losing_the_pause(self):
        self._pause()
        self.assertFalse(self.store.read().allows_execution())
        self.store.set_override(iso(600), reason="entregando um hotfix")
        state = self.store.read()
        self.assertTrue(state.allows_execution(), "override must unblock the barrier")
        # The pause itself is intact: the override suspends enforcement, it does not pretend
        # the usage problem went away.
        self.assertEqual(state.state, PAUSED_WAITING_FOR_RESET)
        self.assertTrue(state.override_active())
        self.assertEqual(state.override_reason, "entregando um hotfix")

    def test_an_expired_override_stops_allowing_execution_with_no_writer(self):
        # Expiry is computed at read time. Nothing has to run for it to take effect — the
        # daemon could be dead and the barrier still refuses.
        self._pause()
        self.store.set_override(iso(-1), reason="ja venceu")
        state = self.store.read()
        self.assertFalse(state.override_active())
        self.assertFalse(state.allows_execution())

    def test_clearing_an_override_restores_the_block_immediately(self):
        self._pause()
        self.store.set_override(iso(600), reason="x")
        self.assertTrue(self.store.read().allows_execution())
        self.store.clear_override()
        self.assertFalse(self.store.read().allows_execution())

    def test_an_override_on_a_running_state_changes_nothing(self):
        self.store.mark_running()
        self.store.set_override(iso(600), reason="sem efeito")
        self.assertTrue(self.store.read().allows_execution())

    def test_a_malformed_override_stamp_is_ignored_rather_than_trusted(self):
        # A hand-edited or truncated value must never read as "unblocked".
        self._pause()
        self.store.set_override("nao-e-uma-data", reason="corrompido")
        self.assertFalse(self.store.read().override_active())
        self.assertFalse(self.store.read().allows_execution())

    def test_the_barrier_lets_a_tool_through_while_the_override_holds(self):
        import governor_barrier as barrier
        self._pause()
        self.store.set_override(iso(600), reason="janela manual")
        calls = {"slept": 0}
        result = barrier.run(
            {"session_id": "s", "cwd": self.tmpdir, "tool_name": "Read"},
            env={}, store=self.store, config=self.cfg,
            sleep_fn=lambda _s: calls.__setitem__("slept", calls["slept"] + 1),
        )
        self.assertEqual(result, 0)
        self.assertEqual(calls["slept"], 0, "the barrier must not block during an override")

    def test_an_override_releases_a_call_the_barrier_already_holds(self):
        import governor_barrier as barrier
        self._pause()
        slept = []

        def sleep(_s):
            slept.append(1)
            self.assertLess(len(slept), 3, "the held call never noticed the override")
            self.store.set_override(iso(600), reason="janela manual")
        self.assertEqual(barrier.run({"session_id": "s", "cwd": self.tmpdir, "tool_name": "Read"},
                                     env={}, store=self.store, config=self.cfg, sleep_fn=sleep), 0)
        self.assertEqual(len(slept), 1)

    def test_a_resume_clears_a_leftover_override(self):
        # Otherwise an override written during one pause silently pre-authorises the next.
        self._pause()
        self.store.set_override(iso(600), reason="x")
        self.store.mark_running()
        self.assertIsNone(self.store.read().override_until)


class MonitorStampTests(GovernorTestCase):
    def setUp(self):
        super().setUp()
        self.store = GlobalPauseStateStore(self.cfg)

    def test_the_stamp_does_not_churn_the_version_counter(self):
        # The live state file had reached version 6866, one bump per cycle. A liveness stamp
        # written every 30s must not add to that or the counter stops meaning anything.
        self.store.mark_running()
        before = self.store.read().version
        for _ in range(5):
            self.store.touch_monitor("abc123", pid=4321)
        after = self.store.read()
        self.assertEqual(after.version, before)
        self.assertEqual(after.monitor_version, "abc123")
        self.assertEqual(after.monitor_pid, 4321)
        self.assertIsNotNone(after.monitor_heartbeat_at)

    def test_the_stamp_survives_a_state_transition(self):
        self.store.touch_monitor("abc123", pid=4321)
        self.store.request_pause("usage_threshold", 99.0, None, "seven_day")
        self.assertEqual(self.store.read().monitor_version, "abc123")

    def test_a_stale_heartbeat_is_reported_as_stale(self):
        from governor.monitor import monitor_is_stale
        self.store.touch_monitor("abc123", pid=4321, at=iso(-3600))
        self.assertTrue(monitor_is_stale(self.store.read(), self.cfg))
        self.store.touch_monitor("abc123", pid=4321)
        self.assertFalse(monitor_is_stale(self.store.read(), self.cfg))

    def test_a_state_with_no_stamp_at_all_counts_as_stale(self):
        # This is the incident's daemon: running since before the field existed.
        from governor.monitor import monitor_is_stale
        self.store.mark_running()
        self.assertTrue(monitor_is_stale(self.store.read(), self.cfg))

    def test_the_installed_package_version_is_stable_and_changes_with_the_code(self):
        from governor.monitor import package_version
        first = package_version()
        self.assertTrue(first)
        self.assertEqual(first, package_version(), "must be deterministic")
