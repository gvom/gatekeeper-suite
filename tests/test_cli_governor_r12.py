"""`gatekeeper-suite governor on|off` grava a chave e vale na hora (GATE-20261223-13)."""
from __future__ import annotations

import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import suite_cli  # noqa: E402
from governor.config import governor_enabled  # noqa: E402


class GovernorCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gov-cli-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp})
        env.start()
        self.addCleanup(env.stop)

    def _roda(self, *args):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = suite_cli.main(["governor", *args])
        return codigo, saida.getvalue()

    def test_desliga_e_religa(self):
        self.assertTrue(governor_enabled(), "o padrao e ligado")
        self.assertEqual(self._roda("off")[0], 0)
        self.assertFalse(governor_enabled())
        self.assertEqual(self._roda("on")[0], 0)
        self.assertTrue(governor_enabled())


if __name__ == "__main__":
    unittest.main(verbosity=2)
