"""Reproduces the incident of 27/07 and locks the pause down.

The governor paused 1736 times and resumed 1723 times over five days, so a pause never
survived more than one 30s cycle. Execution ran on until Claude Code answered
``You've hit your session limit``. The margin was never the problem — the pause was taken
correctly and then cancelled a cycle later by a false reset.

Every case here is keyed to a measurement taken from the live API or from
``~/.claude/governor/governor.log``.
"""
from datetime import datetime, timedelta, timezone

from governor.metrics import UsageWindow
from governor.reset_detector import ResetDetector
from governor.tests.base import GovernorTestCase


def window(name="five_hour", utilization=99.0, resets_at=None):
    return UsageWindow(name, utilization, resets_at)


class _Clock:
    """Monotonic clock advanced by hand: a burn rate needs real elapsed time between
    samples, and a test loop supplies microseconds."""

    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


# Three consecutive polls of the real API, 20s apart. The reset instant is identical —
# 01:19:59 — and only the microseconds move, in both directions.
MEASURED_JITTER = (
    datetime(2026, 7, 28, 1, 19, 59, 296428, tzinfo=timezone.utc),
    datetime(2026, 7, 28, 1, 19, 59, 720028, tzinfo=timezone.utc),
    datetime(2026, 7, 28, 1, 19, 59, 135024, tzinfo=timezone.utc),
)


class ResetDetectorTests(GovernorTestCase):
    def test_microsecond_jitter_in_resets_at_is_not_a_reset(self):
        # The defect: `window.resets_at > previous.resets_at` turned +0.424s of noise into
        # evidence of a reset, on roughly half of all polls.
        detector = ResetDetector(self.cfg)
        detected = []
        for stamp in MEASURED_JITTER:
            detected.append(detector.observe(window(resets_at=stamp)).detected)
        self.assertEqual(detected, [False, False, False], "jitter must never read as a reset")

    def test_a_reset_with_rising_utilization_is_rejected(self):
        # Straight from the log: `PAUSE util=95.0` then `RESUME (reset_detected) util=96.0`.
        # A window that reset cannot be fuller than it was.
        detector = ResetDetector(self.cfg)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        detector.observe(window(utilization=95.0, resets_at=base))
        event = detector.observe(window(utilization=96.0, resets_at=base + timedelta(hours=5)))
        self.assertFalse(event.detected, f"resumed on rising utilization: {event.reason}")

    def test_a_genuine_reset_is_still_detected(self):
        # The window rolled: reset instant moved five hours out and usage collapsed.
        detector = ResetDetector(self.cfg)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        detector.observe(window(utilization=99.0, resets_at=base))
        event = detector.observe(window(utilization=2.0, resets_at=base + timedelta(hours=5)))
        self.assertTrue(event.detected)
        self.assertEqual(event.reason, "resets_at_advanced")

    def test_a_utilization_collapse_alone_is_still_a_reset(self):
        # Second, independent path: the API may keep resets_at and just drop utilization.
        detector = ResetDetector(self.cfg)
        detector.observe(window(utilization=99.0))
        event = detector.observe(window(utilization=1.0))
        self.assertTrue(event.detected)
        self.assertEqual(event.reason, "utilization_dropped")

    def test_a_failed_metric_cycle_does_not_erase_the_reference(self):
        # `observe(None)` used to overwrite `_prev`, so the next real sample had nothing to
        # compare against and the first genuine reset after any metrics blip was missed.
        detector = ResetDetector(self.cfg)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        detector.observe(window(utilization=99.0, resets_at=base))
        detector.observe(None)
        self.assertIsNotNone(detector.previous, "a missing sample is not an observation")
        event = detector.observe(window(utilization=2.0, resets_at=base + timedelta(hours=5)))
        self.assertTrue(event.detected)

    def test_an_advance_below_the_floor_is_noise(self):
        # Between the measured jitter (sub-second) and a real roll (hours) there is a wide
        # gap; the floor sits inside it.
        detector = ResetDetector(self.cfg)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        detector.observe(window(utilization=99.0, resets_at=base))
        event = detector.observe(window(utilization=99.0, resets_at=base + timedelta(seconds=5)))
        self.assertFalse(event.detected)


class IncidentReplayTests(GovernorTestCase):
    """Replays the shape of ~/.claude/governor/governor.log, 27/07 19:00-21:30 BRT."""

    def _monitor(self, provider, clock=None):
        """The dwell timer reads the Monitor's clock, not the calculator's — both must be
        the fake one or a test loop measures milliseconds of real time."""
        from governor.burn_rate import UsageBurnRateCalculator
        from governor.monitor import Monitor
        from governor.state_store import GlobalPauseStateStore
        kwargs = {}
        if clock is not None:
            kwargs = {"clock": clock, "burn": UsageBurnRateCalculator(self.cfg, clock=clock)}
        monitor = Monitor(config=self.cfg, provider=provider,
                          store=GlobalPauseStateStore(self.cfg), **kwargs)
        return monitor, GlobalPauseStateStore(self.cfg)

    def test_a_pause_at_the_ceiling_survives_every_following_cycle(self):
        # The incident in one assertion. Utilization pinned at 99 with `resets_at` jittering
        # in both directions, exactly as the API behaves. The log answered this with 43
        # PAUSE/RESUME flips in two and a half hours; the correct answer is one pause that
        # never lifts.
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        micros = [296428, 720028, 135024, 901233, 402118, 88401]
        transitions = []
        previous = None
        for cycle in range(20):
            provider.set(99.0, datetime(2026, 7, 28, 1, 19, 59,
                                        micros[cycle % len(micros)], tzinfo=timezone.utc))
            monitor.run_once()
            paused = store.read().is_paused()
            if paused != previous:
                transitions.append(paused)
                previous = paused
        self.assertEqual(transitions, [True], f"expected one pause, got {transitions}")
        self.assertTrue(store.read().is_paused(), "must still be paused after 20 cycles")

    def test_the_burn_rate_survives_long_enough_to_predict(self):
        # Every RESUME called `_burn.reset()`. With 1723 of them the sample window never
        # reached `minimum_samples_for_prediction`, so 1728 of 1736 pauses reported
        # `minutes_to_100=None` and the predictive path never ran once.
        from governor.tests.fakes import FakeProvider
        clock = _Clock()
        provider = FakeProvider()
        monitor, _store = self._monitor(provider, clock=clock)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        for cycle in range(6):
            # Slow, steady climb on a realistic 30s cadence: 0.1 %/min, nowhere near a pause.
            provider.set(10.0 + cycle * 0.05, base + timedelta(microseconds=cycle * 137))
            monitor.run_once()
            clock.advance(30.0)
        self.assertTrue(monitor._burn.has_enough_samples(),
                        "samples were discarded by phantom resets")
        rate = monitor._burn.burn_rate_per_min()
        self.assertIsNotNone(rate)
        self.assertAlmostEqual(rate, 0.1, places=2)

    def test_a_predictive_pause_is_not_undone_by_a_static_capacity_check(self):
        # Found while replaying: `monitor.py` resumes when `100 - utilization` clears
        # `minimum_available_percentage_to_resume` (50%), which is unrelated to why the pause
        # was taken. A predictive pause below 50% utilization is therefore cancelled on the
        # very next cycle — a second flapping path, independent of the reset detector.
        from governor.tests.fakes import FakeProvider
        clock = _Clock()
        provider = FakeProvider()
        monitor, store = self._monitor(provider, clock=clock)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        # 30 %/min: from 40% the limit is two minutes out, which is the safety margin, so the
        # predictive pause fires while utilization is still low — and low utilization is
        # exactly where the capacity check reads as "plenty available".
        for utilization in (10.0, 25.0, 40.0):
            provider.set(utilization, base + timedelta(microseconds=int(utilization)))
            monitor.run_once()
            clock.advance(30.0)
        self.assertTrue(store.read().is_paused(), "the ramp must trigger a predictive pause")
        self.assertEqual(store.read().reason, "predictive")
        for _ in range(3):
            provider.set(40.0, base)
            monitor.run_once()
            clock.advance(30.0)
        self.assertTrue(store.read().is_paused(),
                        "resumed on spare capacity without the pause condition clearing")

    def test_a_predictive_pause_lifts_once_the_rate_actually_decays(self):
        # Hysteresis must not become a deadlock. With work stopped the trend flattens, and
        # once the projection clears the resume horizon the pause lifts on its own.
        from governor.tests.fakes import FakeProvider
        clock = _Clock()
        provider = FakeProvider()
        monitor, store = self._monitor(provider, clock=clock)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        for utilization in (10.0, 25.0, 40.0):
            provider.set(utilization, base + timedelta(microseconds=int(utilization)))
            monitor.run_once()
            clock.advance(30.0)
        self.assertTrue(store.read().is_paused())
        for _ in range(40):                      # 20 minutes of a flat 40%
            provider.set(40.0, base)
            monitor.run_once()
            clock.advance(30.0)
        self.assertTrue(store.read().allows_execution(),
                        "a predictive pause must lift when the trend flattens")

    def test_a_threshold_pause_does_not_lift_without_a_real_drop(self):
        # The ceiling case is different: no amount of waiting lowers utilization, so only a
        # genuine reset — or a drop past the hysteresis band — may lift it.
        from governor.tests.fakes import FakeProvider
        provider = FakeProvider()
        monitor, store = self._monitor(provider)
        base = datetime(2026, 7, 28, 1, 0, 0, tzinfo=timezone.utc)
        provider.set(97.0, base)
        monitor.run_once()
        self.assertTrue(store.read().is_paused())
        for cycle in range(30):
            provider.set(97.0, base + timedelta(microseconds=cycle))
            monitor.run_once()
        self.assertTrue(store.read().is_paused(), "the ceiling never cleared")
