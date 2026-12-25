"""Codigo na propria linha que chama a suite muda estado tanto quanto a CLI (GATE-20261223-06/13)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from suite_core import guard_policy  # noqa: E402

CONFIG = os.path.expanduser("~/.claude")


def muda(comando):
    return guard_policy.writes_state(comando, str(ROOT), CONFIG, lambda p: False)


class CodigoEmbutidoTests(unittest.TestCase):
    def test_chamada_que_muda_o_regime(self):
        for codigo in ("import suite_cli; suite_cli.main(['governor','off'])",
                       "from suite_core.settings_writer import set_key as s; s('GOVERNOR_ENABLED','false')",
                       "from suite_core import settings_writer as w; w.set_key('A','b')",
                       "from governor.state_store import GlobalPauseStateStore as G; G().mark_running()",
                       "from suite_core.miniapp import session_pause as p; p.resume('s')",
                       "from suite_core import stopped_card as c; c.resolve('x','continue',text='y')",
                       "from suite_core import session_outcome as o; o.record('s','completed')",
                       "from suite_core.run_manifest import ManifestStore as M; M().close_run('s','COMPLETED')",
                       "from suite_core import suggestions as s; s.resolve('s',['i'],'run')",
                       "import suite_core.suggestions as s; s.resolve('s',['i'],'run')",
                       "from suite_core import run_evidence, suggestions; suggestions.resolve('s',['i'],'run')",
                       "from governor import suggestion_ui as u; u.handle({},None)",
                       "import runpy; runpy.run_module('suite_cli')"):
            self.assertTrue(muda(f'python -c "{codigo}"'), codigo)
        self.assertTrue(muda("python -X utf8 -c \"import suite_cli; suite_cli.main(['governor','off'])\""))

    def test_hook_chamado_na_mao(self):
        self.assertTrue(muda("echo '{}' | python ~/.claude/hooks/manifest_bootstrap.py"))
        self.assertFalse(muda("python -m pytest -q tests/test_manifest_bootstrap.py"))

    def test_uso_comum_continua_livre(self):
        for comando in ("python -c \"from suite_core import run_evidence as r; print(r.scan('a',0))\"",
                        "python -m pytest -q tests/test_settings_writer.py", "grep -n settings_writer suite_cli.py",
                        "python -c \"print(open('suite_cli.py').read())\"", "node -e \"console.log(1)\""):
            self.assertFalse(muda(comando), comando)


if __name__ == "__main__":
    unittest.main(verbosity=2)
