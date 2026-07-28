"""Last line of defence: the block Claude Code already applied.

Every other mechanism trusts the usage API — its freshness, its 1% granularity, and the
arithmetic built on top. This one reads the outcome instead. When Claude Code refuses to
continue it writes a structured record into the session transcript, and the hooks already
receive `transcript_path`.

The three records below are verbatim from
``~/.claude/projects/.../b9c93864-....jsonl``; the incident produced them on 25/07 and 26/07.
"""
import json
import os
from datetime import datetime, timedelta, timezone

from governor.tests.base import GovernorTestCase

REAL_LIMIT_RECORD = {
    "type": "assistant",
    "isApiErrorMessage": True,
    "uuid": "42ac0eea-a0a7-4ce7-aca5-4efd836bb625",
    "timestamp": "2026-07-25T23:51:49.559Z",
    "message": {
        "model": "<synthetic>",
        "role": "assistant",
        "stop_reason": "stop_sequence",
        "content": [{"type": "text",
                     "text": "You've hit your session limit · resets 9pm (America/Sao_Paulo)"}],
    },
}
REAL_LIMIT_RECORD_MINUTES = {
    **REAL_LIMIT_RECORD,
    "uuid": "b1",
    "timestamp": "2026-07-26T04:10:44.518Z",
    "message": {
        **REAL_LIMIT_RECORD["message"],
        "content": [{"type": "text",
                     "text": "You've hit your session limit · resets 2:10am (America/Sao_Paulo)"}],
    },
}
# The same words written by the assistant while discussing the incident. This must never
# count: the transcript of this very investigation is full of them.
PROSE_MENTION = {
    "type": "assistant",
    "uuid": "c1",
    "timestamp": "2026-07-27T10:00:00.000Z",
    "message": {
        "model": "claude-opus-5",
        "role": "assistant",
        "content": [{"type": "text",
                     "text": "O log mostra You've hit your session limit · resets 9pm, e a causa e o flapping."}],
    },
}


# Pinned so the cases do not depend on the calendar: the real records are from 25/07 and the
# age window is six hours.
NOW = datetime(2026, 7, 25, 23, 55, 0, tzinfo=timezone.utc)


class LimitDetectorTests(GovernorTestCase):
    def _transcript(self, *records, name="t.jsonl", pad_mb=0):
        path = os.path.join(self.tmpdir, name)
        with open(path, "w", encoding="utf-8") as handle:
            if pad_mb:
                filler = json.dumps({"type": "user", "message": {"content": "x" * 900}})
                for _ in range(int(pad_mb * 1100)):
                    handle.write(filler + "\n")
            for record in records:
                handle.write(json.dumps(record) + "\n")
        return path

    def test_the_real_record_is_detected(self):
        from governor.limit_detector import detect_limit
        found = detect_limit(self._transcript(REAL_LIMIT_RECORD), now=NOW)
        self.assertIsNotNone(found)
        self.assertEqual(found.uuid, "42ac0eea-a0a7-4ce7-aca5-4efd836bb625")
        self.assertEqual(found.at, "2026-07-25T23:51:49.559Z")
        self.assertIn("session limit", found.text)

    def test_prose_about_the_message_is_not_the_message(self):
        # `isApiErrorMessage` and `model == "<synthetic>"` are what separate the event from any
        # text quoting it — and this repository's own transcript quotes it 17 times.
        from governor.limit_detector import detect_limit
        self.assertIsNone(detect_limit(self._transcript(PROSE_MENTION), now=NOW))

    def test_the_reset_time_and_zone_come_from_the_text(self):
        from governor.limit_detector import detect_limit
        found = detect_limit(self._transcript(REAL_LIMIT_RECORD), now=NOW)
        reset = found.reset_at(NOW)
        self.assertIsNotNone(reset)
        self.assertEqual(reset.hour, 21, "9pm must not be read as 09:00")
        self.assertEqual(str(reset.tzinfo), "America/Sao_Paulo")

    def test_a_minutes_precise_reset_is_parsed(self):
        from governor.limit_detector import detect_limit
        found = detect_limit(self._transcript(REAL_LIMIT_RECORD_MINUTES),
                             now=datetime(2026, 7, 26, 4, 15, 0, tzinfo=timezone.utc))
        reset = found.reset_at(datetime(2026, 7, 26, 4, 15, 0, tzinfo=timezone.utc))
        self.assertEqual((reset.hour, reset.minute), (2, 10))

    def test_the_reset_is_always_in_the_future(self):
        # The text carries a wall clock with no date. "resets 9pm" seen at 10pm means tomorrow.
        from governor.limit_detector import detect_limit
        found = detect_limit(self._transcript(REAL_LIMIT_RECORD), now=NOW)
        self.assertGreater(found.reset_at(NOW), NOW)

    def test_only_the_tail_of_a_large_transcript_is_read(self):
        # The live transcript is 9 MB. Reading it whole on every tool call is not an option.
        from governor.limit_detector import detect_limit
        path = self._transcript(REAL_LIMIT_RECORD, pad_mb=3)
        self.assertGreater(os.path.getsize(path), 2_500_000)
        found = detect_limit(path, tail_bytes=64_000, now=NOW)
        self.assertIsNotNone(found, "the record is at the end and must be found")

    def test_a_record_older_than_the_window_is_ignored(self):
        from governor.limit_detector import detect_limit
        old = {**REAL_LIMIT_RECORD, "timestamp": "2026-07-01T00:00:00.000Z"}
        self.assertIsNone(detect_limit(self._transcript(old), max_age_s=3600, now=NOW))

    def test_a_missing_or_unreadable_transcript_is_not_an_error(self):
        from governor.limit_detector import detect_limit
        self.assertIsNone(detect_limit(os.path.join(self.tmpdir, "nope.jsonl")))
        self.assertIsNone(detect_limit(None))
        self.assertIsNone(detect_limit(self.tmpdir))          # a directory

    def test_truncated_json_at_the_seek_boundary_is_skipped(self):
        # Seeking into the middle of the file lands mid-line; a half record must not raise.
        from governor.limit_detector import detect_limit
        path = os.path.join(self.tmpdir, "cut.jsonl")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('{"type": "assistant", "mes')
            handle.write("\n" + json.dumps(REAL_LIMIT_RECORD) + "\n")
        self.assertIsNotNone(detect_limit(path, now=NOW))


class LimitEnforcementTests(GovernorTestCase):
    def setUp(self):
        super().setUp()
        from governor.state_store import GlobalPauseStateStore
        self.store = GlobalPauseStateStore(self.cfg)
        self.path = os.path.join(self.tmpdir, "t.jsonl")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(REAL_LIMIT_RECORD) + "\n")

    def _fresh(self):
        stamp = (datetime.now(timezone.utc) - timedelta(seconds=5)).strftime(
            "%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps({**REAL_LIMIT_RECORD, "timestamp": stamp}) + "\n")

    def test_an_observed_block_forces_the_pause_whatever_the_api_says(self):
        from governor.limit_detector import enforce_observed_limit
        self._fresh()
        self.store.mark_running()
        self.assertTrue(enforce_observed_limit(self.path, store=self.store, config=self.cfg))
        state = self.store.read()
        self.assertTrue(state.is_paused())
        self.assertEqual(state.reason, "observed_limit_message")
        self.assertIsNotNone(state.expected_reset_at)

    def test_the_same_record_is_never_acted_on_twice(self):
        # The barrier runs on every tool call. Without a watermark a single message would
        # re-pause immediately after any legitimate resume, forever.
        from governor.limit_detector import enforce_observed_limit
        self._fresh()
        self.assertTrue(enforce_observed_limit(self.path, store=self.store, config=self.cfg))
        self.store.mark_running()
        self.assertFalse(enforce_observed_limit(self.path, store=self.store, config=self.cfg))
        self.assertTrue(self.store.read().allows_execution())

    def test_a_new_block_after_a_resume_is_acted_on_again(self):
        from governor.limit_detector import enforce_observed_limit
        self._fresh()
        enforce_observed_limit(self.path, store=self.store, config=self.cfg)
        self.store.mark_running()
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({**REAL_LIMIT_RECORD, "uuid": "novo",
                                     "timestamp": stamp}) + "\n")
        self.assertTrue(enforce_observed_limit(self.path, store=self.store, config=self.cfg))
        self.assertTrue(self.store.read().is_paused())

    def test_an_active_override_is_respected(self):
        # The owner already took this decision back explicitly; the detector must not undo it.
        from governor.limit_detector import enforce_observed_limit
        self._fresh()
        until = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
        self.store.set_override(until, reason="janela manual")
        enforce_observed_limit(self.path, store=self.store, config=self.cfg)
        self.assertTrue(self.store.read().allows_execution())

    def test_the_barrier_pauses_on_an_observed_block(self):
        import governor_barrier as barrier
        self._fresh()
        self.store.mark_running()
        calls = {"slept": 0}
        def sleeper(_seconds):
            calls["slept"] += 1
            self.store.mark_running()          # solta no primeiro ciclo
        barrier.run(
            {"session_id": "s", "cwd": self.tmpdir, "tool_name": "Read",
             "transcript_path": self.path},
            env={}, store=self.store, config=self.cfg, sleep_fn=sleeper,
        )
        self.assertGreaterEqual(calls["slept"], 1, "the barrier must have blocked")
