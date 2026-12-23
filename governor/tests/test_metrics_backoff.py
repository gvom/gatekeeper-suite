"""Rate limiting on the governor's own probe, and what to do while blind.

The daemon polls every 30s — 2880 calls a day — and the production log carries 601 `429`
responses over five days, ten of them in the three hours after a restart. Each one made the
monitor fail open, so the window where it could not see was also the window where it could
not protect.
"""
from governor.metrics import MetricsUnavailable
from governor.tests.base import GovernorTestCase


class BackoffTests(GovernorTestCase):
    def test_a_429_asks_for_a_longer_wait_than_the_base_interval(self):
        from governor.metrics import backoff_seconds
        base = self.cfg.monitoring_interval_ms / 1000.0
        self.assertGreater(backoff_seconds(1, base=base, jitter=lambda: 0.0), base)

    def test_the_wait_grows_and_then_stops_growing(self):
        from governor.metrics import backoff_seconds
        waits = [backoff_seconds(n, base=30.0, jitter=lambda: 0.0) for n in range(1, 9)]
        self.assertEqual(waits, sorted(waits), "must be monotonic")
        self.assertLessEqual(max(waits), 600.0, "an unbounded backoff is a silent outage")

    def test_retry_after_is_honoured_when_it_is_longer(self):
        from governor.metrics import backoff_seconds
        self.assertGreaterEqual(
            backoff_seconds(1, base=30.0, retry_after=300.0, jitter=lambda: 0.0), 300.0)

    def test_retry_after_zero_does_not_shorten_the_wait(self):
        # Every 429 in the production log carried `retry-after=0`; obeying it literally means
        # hammering the endpoint that is already refusing.
        from governor.metrics import backoff_seconds
        self.assertGreater(
            backoff_seconds(1, base=30.0, retry_after=0.0, jitter=lambda: 0.0), 30.0)

    def test_jitter_spreads_concurrent_pollers(self):
        from governor.metrics import backoff_seconds
        low = backoff_seconds(2, base=30.0, jitter=lambda: 0.0)
        high = backoff_seconds(2, base=30.0, jitter=lambda: 1.0)
        self.assertNotEqual(low, high)

    def test_a_successful_poll_resets_the_streak(self):
        from governor.metrics import UsageMetricsProvider
        provider = UsageMetricsProvider(self.cfg)
        provider.note_failure()
        provider.note_failure()
        self.assertEqual(provider.failure_streak, 2)
        provider.note_success()
        self.assertEqual(provider.failure_streak, 0)
        self.assertEqual(provider.next_wait_s(base=30.0), 30.0)


class BlindPolicyTests(GovernorTestCase):
    """While the probe is blind, the last reading decides whether to hold or let go."""

    def _monitor(self, provider):
        from governor.monitor import Monitor
        from governor.state_store import GlobalPauseStateStore
        return (Monitor(config=self.cfg, provider=provider,
                        store=GlobalPauseStateStore(self.cfg)),
                GlobalPauseStateStore(self.cfg))

    def _clocked(self, provider):
        from governor.monitor import Monitor
        from governor.state_store import GlobalPauseStateStore
        relogio = {"t": 1000.0}
        monitor = Monitor(config=self.cfg, provider=provider, store=GlobalPauseStateStore(self.cfg),
                          clock=lambda: relogio["t"])
        return monitor, GlobalPauseStateStore(self.cfg), relogio

    def test_metrics_loss_after_a_critical_reading_pauses_rather_than_fails_open(self):
        # 601 times in production the monitor went blind and carried on. If the last thing it
        # saw was near the ceiling, carrying on is the exact behaviour that ends in a block.
        # GATE-20261013-01: only once the blindness PERSISTS — see the next test.
        from governor.tests.fakes import FakeProvider, base_dt
        provider = FakeProvider()
        monitor, store, relogio = self._clocked(provider)
        provider.set(90.0, base_dt())          # under the 92 ceiling, but close
        monitor.run_once()
        self.assertFalse(store.read().is_paused())
        provider.fail()
        relogio["t"] += monitor.blind_pause_after_s() + 1
        monitor.run_once()
        state = store.read()
        self.assertTrue(state.is_paused(), "blind and close to the ceiling must hold")
        self.assertEqual(state.reason, "metrics_unavailable_near_limit")

    def test_one_isolated_429_near_the_ceiling_does_not_pause(self):
        # GATE-20261013-01: a single 429 paused, the next good reading (same value) released,
        # and the session stopped every ~5 minutes at 95% of the weekly window.
        # Baseline: paused on the first failure.
        from governor.tests.fakes import FakeProvider, base_dt
        provider = FakeProvider()
        monitor, store, relogio = self._clocked(provider)
        provider.set(90.0, base_dt())
        monitor.run_once()
        provider.fail()
        relogio["t"] += self.cfg.monitoring_interval_ms / 1000.0
        monitor.run_once()
        self.assertFalse(store.read().is_paused())
        provider.set(90.0, base_dt())
        relogio["t"] += 30
        monitor.run_once()
        self.assertFalse(store.read().is_paused())

    def test_metrics_loss_after_a_comfortable_reading_still_fails_open(self):
        # Blocking every time the endpoint hiccups would make the suite unusable.
        from governor.tests.fakes import FakeProvider, base_dt
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        provider.set(20.0, base_dt())
        monitor.run_once()
        provider.fail()
        monitor.run_once()
        self.assertTrue(store.read().allows_execution())

    def test_metrics_loss_with_no_reading_at_all_fails_open(self):
        # A monitor that has never seen a number must not block on first start.
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        provider.fail()
        monitor.run_once()
        self.assertTrue(store.read().allows_execution())

    def test_an_existing_pause_is_never_released_by_going_blind(self):
        from datetime import datetime, timedelta, timezone
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        # Reset no futuro: com ele no passado a pausa sai pelo reset, nao pela cegueira.
        provider.set(99.0, datetime.now(timezone.utc) + timedelta(hours=2))
        monitor.run_once()
        self.assertTrue(store.read().is_paused())
        provider.fail()
        for _ in range(3):
            monitor.run_once()
        self.assertTrue(store.read().is_paused())

    def test_the_monitor_widens_its_own_interval_while_rate_limited(self):
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, _store = self._monitor(provider)
        base = self.cfg.monitoring_interval_ms / 1000.0
        self.assertEqual(monitor.next_interval_s(), base)
        provider.fail()
        monitor.run_once()
        self.assertGreater(monitor.next_interval_s(), base,
                           "polling at the same rate through a 429 just extends it")


class RateLimitMemoryTests(GovernorTestCase):
    def test_after_a_429_the_good_reading_keeps_a_slower_pace_for_a_while(self):
        # GATE-20261013-01: the first good reading reset the cadence to 30s and the endpoint
        # refused again ~6 min later. Baseline: back to base right after the success.
        from governor.monitor import Monitor, RATE_LIMIT_MEMORY_S
        from governor.state_store import GlobalPauseStateStore
        from governor.tests.fakes import FakeProvider, base_dt
        relogio = {"t": 1000.0}
        provider = FakeProvider()
        monitor = Monitor(config=self.cfg, provider=provider, store=GlobalPauseStateStore(self.cfg),
                          clock=lambda: relogio["t"])
        base = self.cfg.monitoring_interval_ms / 1000.0
        provider.set(20.0, base_dt())
        monitor.run_once()
        provider.fail()
        monitor.run_once()
        provider.set(20.0, base_dt())
        relogio["t"] += 60
        monitor.run_once()
        self.assertGreater(monitor.next_interval_s(), base)
        relogio["t"] += RATE_LIMIT_MEMORY_S
        self.assertEqual(monitor.next_interval_s(), base)
