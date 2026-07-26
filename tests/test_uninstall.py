import os
import sys
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_PATH = Path(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import uninstall


class UninstallTests(unittest.TestCase):
    def test_strip_blocks_removes_all_suite_scripts_and_preserves_user_hook(self):
        hooks = {
            "PostToolUse": [
                {"matcher": "*", "hooks": [{"command": "python governor_inflight_end.py"}]},
                {"matcher": "*", "hooks": [{"command": "python user_post_hook.py"}]},
            ],
            "PreToolUse": [
                {"matcher": "*", "hooks": [{"command": "python governor_barrier.py"}]},
                {"matcher": "Bash", "hooks": [{"command": "python gatekeeper.py"}]},
            ],
        }
        removed = uninstall._strip_blocks(hooks)
        self.assertEqual(removed, 3)
        self.assertEqual(len(hooks["PostToolUse"]), 1)
        self.assertIn("user_post_hook.py", hooks["PostToolUse"][0]["hooks"][0]["command"])
        self.assertEqual(hooks["PreToolUse"], [])

    def test_purge_state_names_match_the_real_files(self):
        """`gatekeeper_secret.json` never existed, so the HMAC key survived every purge."""
        source = (ROOT_PATH / "uninstall.py").read_text(encoding="utf-8")
        self.assertIn("gatekeeper_secret.key", source)
        self.assertNotIn("gatekeeper_secret.json", source)
        self.assertIn("gatekeeper_remote_asks.json", source)

    def test_purged_names_exist_in_the_runtime(self):
        """Every purged name must be a path the runtime actually writes."""
        runtime = (ROOT_PATH / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        for name in ("gatekeeper_session.json", "gatekeeper_secret.key",
                     "gatekeeper_cache.json", "gatekeeper_remote_asks.json"):
            self.assertIn(name, runtime, f"{name} is purged but never written")


if __name__ == "__main__":
    unittest.main()
