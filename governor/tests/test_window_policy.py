"""Per-window decision, because the windows are independent constraints.

`snapshot.max_utilization()` flattened `five_hour` and `seven_day` into one number, but they
have separate limits, separate resets and separate meanings — `five_hour` is the one that
produces `You've hit your session limit`. Measured on the live API while the incident was
being diagnosed:

    five_hour   14%   resets in  0.7 h
    seven_day   99%   resets in 15.3 h

With the weekly window pinned at 99, the maximum stays 99 no matter what the session window
does: the observed series is a flat line, the trend reads as zero, and `five_hour` can climb
from 0 to 99 without moving a single sample. The window that actually blocks Claude Code was
invisible.
"""
from datetime import datetime, timedelta, timezone

from governor.metrics import UsageSnapshot, UsageWindow
from governor.tests.base import GovernorTestCase

BASE = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)


def snapshot(**windows) -> UsageSnapshot:
    return UsageSnapshot(
        windows={
            name: UsageWindow(name, utilization, resets_at)
            for name, (utilization, resets_at) in windows.items()
        },
        fetched_at_monotonic=0.0,
    )


class _Clock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class WindowThresholdTests(GovernorTestCase):
    def test_each_window_carries_its_own_ceiling(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        self.assertEqual(engine.threshold_for("five_hour"), 92.0)
        self.assertEqual(engine.threshold_for("seven_day"), 97.0)
        # An unknown window falls back to the chain-wide setting rather than going unguarded.
        self.assertEqual(engine.threshold_for("monthly"), self.cfg.maximum_usage_percentage)

    def test_the_session_window_pauses_before_the_weekly_one_would(self):
        # 93% on five_hour is past its 92 ceiling but nowhere near the weekly 97, and the old
        # scalar comparison against a single 95 would have let it run.
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        decisions = engine.decide_windows(
            {"five_hour": 93.0, "seven_day": 40.0}, {"five_hour": None, "seven_day": None}, 0)
        self.assertTrue(decisions.should_pause)
        self.assertEqual(decisions.window, "five_hour")
        self.assertEqual(decisions.reason, "usage_threshold")

    def test_a_pinned_weekly_window_does_not_hide_the_session_window(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        # The exact shape measured during the incident, then the session window climbing under
        # it. The weekly window is over its own ceiling too, so the pause names the worse one
        # by urgency — but the point is that five_hour is evaluated at all.
        decisions = engine.decide_windows(
            {"five_hour": 95.0, "seven_day": 99.0}, {"five_hour": None, "seven_day": None}, 0)
        self.assertTrue(decisions.should_pause)
        self.assertIn(decisions.window, ("five_hour", "seven_day"))
        per_window = engine.per_window(
            {"five_hour": 95.0, "seven_day": 99.0}, {"five_hour": None, "seven_day": None}, 0)
        self.assertTrue(per_window["five_hour"].should_pause, "five_hour must be judged too")
        self.assertTrue(per_window["seven_day"].should_pause)

    def test_in_flight_cost_is_added_per_window(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        quiet = engine.decide_windows({"five_hour": 91.0}, {"five_hour": None}, 0)
        self.assertFalse(quiet.should_pause)
        busy = engine.decide_windows({"five_hour": 91.0}, {"five_hour": None}, 2)
        self.assertTrue(busy.should_pause, "two in-flight calls push 91 past the 92 ceiling")


class WindowMonitorTests(GovernorTestCase):
    def _monitor(self, provider, clock=None):
        from governor.monitor import Monitor
        from governor.state_store import GlobalPauseStateStore
        kwargs = {"clock": clock} if clock is not None else {}
        monitor = Monitor(config=self.cfg, provider=provider,
                          store=GlobalPauseStateStore(self.cfg), **kwargs)
        return monitor, GlobalPauseStateStore(self.cfg)

    def test_a_climb_under_a_pinned_weekly_window_is_still_seen(self):
        # The regression in full. The weekly window sits at 96 — under its own 97 ceiling, so
        # it must not pause by itself — while the session window climbs to 93 and must.
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        provider.set_snapshot(snapshot(five_hour=(50.0, BASE), seven_day=(96.0, BASE)))
        monitor.run_once()
        self.assertFalse(store.read().is_paused(), "96 is below the weekly ceiling of 97")
        provider.set_snapshot(snapshot(five_hour=(93.0, BASE), seven_day=(96.0, BASE)))
        monitor.run_once()
        state = store.read()
        self.assertTrue(state.is_paused(), "the session window crossed its own ceiling")
        self.assertEqual(state.pressure_window, "five_hour")

    def test_the_reset_of_one_window_does_not_resume_while_the_other_is_critical(self):
        # Paused on the weekly window; the session window then rolls. Resuming there would
        # release execution with the weekly window still exhausted.
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        provider.set_snapshot(snapshot(five_hour=(10.0, BASE), seven_day=(99.0, BASE)))
        monitor.run_once()
        self.assertTrue(store.read().is_paused())
        for cycle in range(5):
            provider.set_snapshot(snapshot(
                five_hour=(0.0, BASE + timedelta(hours=5, seconds=cycle)),
                seven_day=(99.0, BASE),
            ))
            monitor.run_once()
        self.assertTrue(store.read().is_paused(),
                        "one window resetting is not capacity while another is exhausted")

    def test_resume_needs_every_window_clear(self):
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        provider.set_snapshot(snapshot(five_hour=(10.0, BASE), seven_day=(99.0, BASE)))
        monitor.run_once()
        self.assertTrue(store.read().is_paused())
        provider.set_snapshot(snapshot(
            five_hour=(5.0, BASE + timedelta(days=7)),
            seven_day=(1.0, BASE + timedelta(days=7)),
        ))
        monitor.run_once()
        self.assertTrue(store.read().allows_execution(), "both windows rolled")

    def test_the_state_reports_every_window_for_observability(self):
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        provider.set_snapshot(snapshot(five_hour=(12.0, BASE), seven_day=(34.0, BASE)))
        monitor.run_once()
        windows = store.read().windows or {}
        self.assertEqual(set(windows), {"five_hour", "seven_day"})
        self.assertEqual(windows["five_hour"]["utilization"], 12.0)
        self.assertEqual(windows["seven_day"]["utilization"], 34.0)
        self.assertIn("threshold", windows["five_hour"])

    def test_each_window_keeps_its_own_trend(self):
        # A rate computed on the maximum is meaningless when the maximum belongs to a
        # different window than the one that is moving.
        from governor.tests.fakes import FakeProvider
        clock = _Clock()
        provider = FakeProvider()
        monitor, _store = self._monitor(provider, clock=clock)
        for cycle in range(5):
            provider.set_snapshot(snapshot(
                five_hour=(10.0 + cycle * 1.0, BASE), seven_day=(80.0, BASE)))
            monitor.run_once()
            clock.advance(60.0)
        rates = monitor.burn_rates()
        self.assertAlmostEqual(rates["five_hour"], 1.0, places=2)
        self.assertAlmostEqual(rates["seven_day"], 0.0, places=2)
