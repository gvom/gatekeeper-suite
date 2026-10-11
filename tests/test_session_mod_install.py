"""Instalação do mod gatekeeper-session (Rodada 10, Fase 6)."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from suite_core import session_mod  # noqa: E402


class _Saida:
    def __init__(self, code=0, out=""):
        self.returncode, self.stdout, self.stderr = code, out, ""


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mod-inst-"))
        self.env = dict(os.environ)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.env)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_copia_para_pasta_protegida_e_chama_a_cli(self):
        chamadas = []

        def run(args, **_kw):
            chamadas.append(args[1:])
            return _Saida()
        with mock.patch.object(session_mod, "_claude", return_value="claude"):
            ok, _ = session_mod.install(RAIZ, run=run)
        self.assertTrue(ok)
        destino = session_mod.installed_dir()
        self.assertTrue((destino / "gatekeeper-session" / "hooks" / "register.mjs").is_file())
        self.assertTrue((destino / ".claude-plugin" / "marketplace.json").is_file())
        self.assertIn(["plugin", "marketplace", "add", str(destino)], chamadas)
        self.assertIn(["plugin", "install", "gatekeeper-session@gatekeeper-suite-mods", "--scope", "user"],
                      chamadas)

    def test_sem_cli_nao_instala_e_explica(self):
        with mock.patch.object(session_mod, "_claude", return_value=None):
            ok, detalhe = session_mod.install(RAIZ)
        self.assertFalse(ok)
        self.assertIn("claude", detalhe)

    def test_marketplace_ja_registrado_conta_como_sucesso(self):
        def run(args, **_kw):
            return _Saida(1, "Marketplace already added") if "add" in args else _Saida()
        with mock.patch.object(session_mod, "_claude", return_value="claude"):
            ok, _ = session_mod.install(RAIZ, run=run)
        self.assertTrue(ok)

    def test_desinstalar_sem_instalacao_nao_chama_a_cli(self):
        run = mock.Mock()
        ok, detalhe = session_mod.uninstall(run=run)
        self.assertEqual((ok, detalhe), (True, "not installed"))
        run.assert_not_called()

    def test_desinstalar_remove_a_pasta(self):
        with mock.patch.object(session_mod, "_claude", return_value="claude"):
            session_mod.install(RAIZ, run=lambda *a, **k: _Saida())
            ok, _ = session_mod.uninstall(run=lambda *a, **k: _Saida())
        self.assertTrue(ok)
        self.assertFalse(session_mod.installed_dir().exists())

    def test_pasta_do_mod_e_guard_state(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("gk_mod_guard", RAIZ / "gatekeeper" / "gatekeeper.py")
        gk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gk)
        alvo = session_mod.installed_dir() / "gatekeeper-session" / "hooks" / "register.mjs"
        self.assertTrue(gk._is_guard_state_path(str(alvo)))


if __name__ == "__main__":
    unittest.main()
