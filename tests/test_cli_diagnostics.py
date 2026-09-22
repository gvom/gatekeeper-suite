import json
import os
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

from suite_cli import build_parser


@contextmanager
def _config_dir_with_env(env):
    """Run with a throwaway CLAUDE_CONFIG_DIR holding a settings.json `env` block."""
    previous = os.environ.get("CLAUDE_CONFIG_DIR")
    with tempfile.TemporaryDirectory(prefix="gk-health-env-") as temp:
        os.environ["CLAUDE_CONFIG_DIR"] = temp
        (Path(temp) / "settings.json").write_text(
            json.dumps({"env": env}), encoding="utf-8"
        )
        try:
            yield Path(temp)
        finally:
            if previous is None:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = previous


class CliErgonomicsTests(unittest.TestCase):
    def test_logs_supports_tail_alias_and_default_component(self):
        args = build_parser().parse_args(["logs", "--tail", "200"])
        self.assertEqual(args.component, "gatekeeper")
        self.assertEqual(args.lines, 200)

    def test_logs_still_accepts_explicit_component(self):
        args = build_parser().parse_args(["logs", "governor", "--lines", "50"])
        self.assertEqual(args.component, "governor")
        self.assertEqual(args.lines, 50)

    def test_providers_without_subcommand_defaults_to_list(self):
        args = build_parser().parse_args(["providers"])
        self.assertEqual(args.provider_command, "list")

    def test_providers_enable_disable_parse_the_backend_name(self):
        # Rodada 6.
        args = build_parser().parse_args(["providers", "disable", "openrouter"])
        self.assertEqual((args.provider_command, args.backend), ("disable", "openrouter"))
        args = build_parser().parse_args(["providers", "enable", "openrouter"])
        self.assertEqual((args.provider_command, args.backend), ("enable", "openrouter"))


class HealthTelegramTests(unittest.TestCase):
    BASE = {"GATEKEEPER_REMOTE": "telegram", "GATEKEEPER_REMOTE_TOKEN": "123:abc"}

    def _telegram_item(self, env):
        with _config_dir_with_env(env):
            from suite_core.health import build_health_report
            return build_health_report(now=time.time()).item("telegram")

    def test_username_instead_of_numeric_chat_id_is_an_error(self):
        # The bot @username is not a chat ID; Telegram silently refuses delivery.
        item = self._telegram_item({**self.BASE, "GATEKEEPER_REMOTE_CHAT_ID": "gatekeeper_cc_bot"})
        self.assertIsNotNone(item)
        self.assertEqual(item.status, "error")
        self.assertIn("numeric", item.summary.lower())

    def test_numeric_chat_id_is_ok(self):
        item = self._telegram_item({**self.BASE, "GATEKEEPER_REMOTE_CHAT_ID": "1234567890"})
        self.assertEqual(item.status, "ok")

    def test_negative_group_chat_id_is_ok(self):
        item = self._telegram_item({**self.BASE, "GATEKEEPER_REMOTE_CHAT_ID": "-1001234567890"})
        self.assertEqual(item.status, "ok")

    def test_missing_values_still_reported_as_incomplete(self):
        item = self._telegram_item({"GATEKEEPER_REMOTE": "telegram"})
        self.assertEqual(item.status, "error")
        self.assertIn("incomplete", item.summary)

    def test_disabled_remote_reports_nothing(self):
        self.assertIsNone(self._telegram_item({"GATEKEEPER_REMOTE": ""}))


class HealthInflightTests(unittest.TestCase):
    def test_health_prunes_stale_inflight_markers(self):
        previous = os.environ.get("CLAUDE_CONFIG_DIR")
        with tempfile.TemporaryDirectory(prefix="gk-health-") as temp:
            os.environ["CLAUDE_CONFIG_DIR"] = temp
            try:
                inflight = Path(temp) / "governor" / "inflight"
                inflight.mkdir(parents=True)
                stale = inflight / f"{1.0:018.6f}-1234-stale"
                stale.write_text("1.0", encoding="utf-8")

                from suite_core.health import build_health_report

                report = build_health_report(now=time.time())
                item = report.item("inflight")
                self.assertIsNotNone(item)
                self.assertEqual(item.summary, "0 tool call(s) tracked")
                self.assertFalse(stale.exists())
            finally:
                if previous is None:
                    os.environ.pop("CLAUDE_CONFIG_DIR", None)
                else:
                    os.environ["CLAUDE_CONFIG_DIR"] = previous


if __name__ == "__main__":
    unittest.main()
