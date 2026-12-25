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

    def test_everything_leaves_no_file_and_keeps_what_is_not_ours(self):
        import json
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp)
            (cfg / "hooks" / "__pycache__").mkdir(parents=True)
            (cfg / "gatekeeper-suite").mkdir()
            ours = [cfg / "hooks" / "gatekeeper.py", cfg / "hooks" / "__pycache__" / "gatekeeper.cpython-312.pyc",
                    cfg / "gatekeeper-suite" / "secrets.json", cfg / "gatekeeper_question_answers.json"]
            theirs = [cfg / "hooks" / "mine.py", cfg / "hooks" / "__pycache__" / "mine.cpython-312.pyc"]
            for path in ours + theirs:
                path.write_text("{}", encoding="utf-8")
            (cfg / "settings.json").write_text(json.dumps({
                "env": {"GATEKEEPER_TRACE": "true", "MINE": "1"},
                "hooks": {"Stop": [{"hooks": [{"command": "python stop_verifier.py"}]}],
                          "PreToolUse": [{"hooks": [{"command": "python mine.py"}]}]}}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}), \
                    mock.patch.object(uninstall, "remove_managed_settings", return_value=False), \
                    mock.patch.object(uninstall, "_stop_services"), \
                    mock.patch("suite_core.session_mod.uninstall", return_value=(True, "")), \
                    mock.patch("builtins.print"):
                self.assertEqual(uninstall.main(["--everything", "-y"]), 0)
            self.assertEqual([p.name for p in ours if p.exists()], [])
            self.assertTrue(all(p.exists() for p in theirs))
            left = json.loads((cfg / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(left, {"env": {"MINE": "1"},
                                    "hooks": {"PreToolUse": [{"hooks": [{"command": "python mine.py"}]}]}})

    def test_purged_names_exist_in_the_runtime(self):
        """Every purged name must be a path the runtime actually writes."""
        runtime = (ROOT_PATH / "gatekeeper" / "gatekeeper.py").read_text(encoding="utf-8")
        for name in ("gatekeeper_session.json", "gatekeeper_secret.key",
                     "gatekeeper_cache.json", "gatekeeper_remote_asks.json"):
            self.assertIn(name, runtime, f"{name} is purged but never written")


if __name__ == "__main__":
    unittest.main()
