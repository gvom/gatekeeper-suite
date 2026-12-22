"""Trend and in-flight cost from observation instead of from constants.

Utilization arrives as an integer percent, so two endpoints describe a staircase, not a slope:
the series 10,10,11,11,12 read endpoint-to-endpoint gives whatever the last step happened to
be. And the cost of work already dispatched was a flat 1% per call regardless of what that
call was doing — a `Bash` running for three minutes counted the same as a `Read`.
"""
from governor.tests.base import GovernorTestCase


class _Clock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class RegressionTrendTests(GovernorTestCase):
    def _feed(self, values, step=60.0):
        from governor.burn_rate import UsageBurnRateCalculator
        clock = _Clock()
        calculator = UsageBurnRateCalculator(self.cfg, clock=clock)
        for value in values:
            calculator.add_sample(value)
            clock.advance(step)
        return calculator

    def test_a_clean_ramp_gives_its_slope(self):
        self.assertAlmostEqual(self._feed([10, 12, 14, 16, 18]).burn_rate_per_min(), 2.0, places=3)

    def test_a_staircase_gives_the_underlying_slope_not_the_last_step(self):
        # 1% granularity turns a steady 0.5 %/min into 10,10,11,11,12. Endpoint arithmetic on
        # the last two samples reads 1.0; on the first and last it reads 0.5 only by luck of
        # where the window happens to start.
        rate = self._feed([10, 10, 11, 11, 12]).burn_rate_per_min()
        self.assertAlmostEqual(rate, 0.5, places=1)

    def test_a_flat_series_reads_as_flat(self):
        self.assertAlmostEqual(self._feed([99, 99, 99, 99]).burn_rate_per_min(), 0.0, places=6)

    def test_one_outlier_does_not_dominate(self):
        # Endpoint arithmetic is entirely determined by the two ends, so a single bad last
        # sample sets the whole rate. Least squares dilutes it.
        clean = self._feed([10, 11, 12, 13, 14]).burn_rate_per_min()
        spiked = self._feed([10, 11, 12, 13, 20]).burn_rate_per_min()
        self.assertLess(spiked, 4.0, "a lone spike must not read as a 4x rate")
        self.assertGreater(spiked, clean)

    def test_a_decline_is_negative_not_clamped(self):
        self.assertLess(self._feed([50, 40, 30, 20]).burn_rate_per_min(), 0.0)

    def test_the_configured_minimum_number_of_samples_produces_a_rate(self):
        # `minimum_samples_for_prediction` is 3; fewer stays None so a single reading pair
        # cannot masquerade as a trend.
        minimum = self.cfg.minimum_samples_for_prediction
        self.assertIsNone(self._feed([10] * (minimum - 1)).burn_rate_per_min())
        self.assertIsNotNone(self._feed([10, 15, 20][:minimum]).burn_rate_per_min())

    def test_samples_at_the_same_instant_do_not_divide_by_zero(self):
        from governor.burn_rate import UsageBurnRateCalculator
        clock = _Clock()
        calculator = UsageBurnRateCalculator(self.cfg, clock=clock)
        for _ in range(4):
            calculator.add_sample(50.0)          # o relogio nao avanca
        self.assertIsNone(calculator.burn_rate_per_min())


class InflightCostTests(GovernorTestCase):
    def test_call_age_is_not_counted_twice(self):
        # GATE-20261104-01: ritmo x IDADE somava o que o uso real ja registrou. Um subagente com
        # 30 min a 1,5 %/min virava +45 pontos: PAUSE com efetivo 100 e uso real 82 (01:02 de
        # 04/11), RESUME quando ele terminava, PAUSE de novo minutos depois.
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        nova = engine.inflight_cost(count=2, burn_rate_per_min=1.5)
        self.assertEqual(nova, engine.inflight_cost(count=2, burn_rate_per_min=1.5))
        decisao = engine.decide_for("five_hour", 82.0, None, 2, inflight_cost=nova)
        self.assertFalse(decisao.should_pause, decisao)

    def test_cost_covers_consumption_until_the_next_reading(self):
        # O que ainda nao aparece no uso: o consumo ate a proxima amostra (ritmo x intervalo).
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        intervalo_min = self.cfg.monitoring_interval_ms / 60_000.0
        floor = self.cfg.maximum_estimated_usage_per_in_flight_request
        self.assertAlmostEqual(engine.inflight_cost(count=1, burn_rate_per_min=20.0),
                               max(floor, 20.0 * intervalo_min), places=6)

    def test_the_configured_value_remains_a_floor(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        floor = self.cfg.maximum_estimated_usage_per_in_flight_request
        # No trend yet: nothing observed, so nothing may lower the estimate below the floor.
        self.assertAlmostEqual(
            engine.inflight_cost(count=3, burn_rate_per_min=None),
            3 * floor, places=6)

    def test_many_calls_never_turn_half_usage_into_a_full_window(self):
        # GATE-20261222-01: 1% por chamada sem teto. Marcadores orfaos de chamadas que falharam
        # (ou varios subagentes) somavam ~48 pontos: PAUSE efetivo 100 com uso real 52 (19/12).
        from governor.decision import MAX_INFLIGHT_FLOOR, PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        for rate in (None, 0.0, 0.2):
            with self.subTest(rate=rate):
                custo = engine.inflight_cost(count=60, burn_rate_per_min=rate)
                self.assertLessEqual(custo, MAX_INFLIGHT_FLOOR)
                self.assertFalse(engine.decide_for("seven_day", 52.0, None, 60, inflight_cost=custo).should_pause)

    def test_a_configured_cost_above_the_cap_still_counts_for_one_call(self):
        from dataclasses import replace
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(replace(self.cfg, maximum_estimated_usage_per_in_flight_request=10.0))
        self.assertEqual(engine.inflight_cost(count=1, burn_rate_per_min=None), 10.0)
        self.assertEqual(engine.inflight_cost(count=9, burn_rate_per_min=None), 10.0)

    def test_the_cap_does_not_hide_a_fast_burn(self):
        from governor.decision import MAX_INFLIGHT_FLOOR, PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        intervalo_min = self.cfg.monitoring_interval_ms / 60_000.0
        rate = 3 * MAX_INFLIGHT_FLOOR / intervalo_min
        self.assertAlmostEqual(engine.inflight_cost(count=60, burn_rate_per_min=rate),
                               3 * MAX_INFLIGHT_FLOOR, places=6)

    def test_no_in_flight_work_costs_nothing(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        self.assertEqual(engine.inflight_cost(count=0, burn_rate_per_min=5.0), 0.0)

    def test_a_negative_trend_never_credits_capacity(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        floor = self.cfg.maximum_estimated_usage_per_in_flight_request
        self.assertAlmostEqual(
            engine.inflight_cost(count=2, burn_rate_per_min=-4.0),
            2 * floor, places=6)

    def test_the_tracker_reports_how_long_work_has_been_running(self):
        import time
        from governor.inflight import InflightTracker
        tracker = InflightTracker(self.cfg)
        self.assertEqual(tracker.total_age_s(), 0.0)
        tracker.record_start()
        time.sleep(0.05)
        tracker.record_start()
        total = tracker.total_age_s()
        self.assertGreater(total, 0.0)
        self.assertLess(total, 60.0)


class DynamicMarginTests(GovernorTestCase):
    def test_the_margin_never_drops_below_the_configured_floor(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        floor = self.cfg.safety_margin_ms / 60_000.0
        self.assertGreaterEqual(engine.safety_margin_minutes(metrics_age_s=0.0), floor)

    def test_a_stale_metric_widens_the_margin(self):
        # The reading is up to one poll interval old before it is even read, and 1% of a window
        # can be a lot of tokens. Reacting to a stale number needs more room, not the same.
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        fresh = engine.safety_margin_minutes(metrics_age_s=0.0)
        stale = engine.safety_margin_minutes(metrics_age_s=300.0)
        self.assertGreater(stale, fresh)

    def test_the_dynamic_margin_pauses_a_fast_ramp_that_the_floor_alone_would_miss(self):
        from governor.decision import PauseDecisionEngine
        engine = PauseDecisionEngine(self.cfg)
        # 3 minutes to the limit clears a fresh margin (2 min floor + one 30s poll) but not a
        # margin widened by a five-minute-old reading.
        loose = engine.decide_for("five_hour", 60.0, 3.0, metrics_age_s=0.0)
        tight = engine.decide_for("five_hour", 60.0, 3.0, metrics_age_s=300.0)
        self.assertFalse(loose.should_pause)
        self.assertTrue(tight.should_pause)
        self.assertEqual(tight.reason, "predictive")
