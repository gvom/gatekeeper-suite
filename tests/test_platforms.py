"""O que muda fora do Windows: credenciais no Keychain, terminal visivel e Python do sistema."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import install
from suite_core import claude_credentials, session_spawn

CRED = {"claudeAiOauth": {"accessToken": "t"}}


class CredentialsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for p in (mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp.name}),
                  mock.patch.object(claude_credentials, "_recusado_em", float("-inf"))):
            p.start()
            self.addCleanup(p.stop)

    def _keychain(self, codigo, saida=""):
        run = mock.patch.object(claude_credentials.subprocess, "run",
                                return_value=subprocess.CompletedProcess([], codigo, saida, ""))
        self.addCleanup(run.stop)
        return run.start()

    def test_arquivo_vem_primeiro(self):
        run = self._keychain(0, "{}")
        (self.dir / ".credentials.json").write_text(json.dumps(CRED), encoding="utf-8")
        with mock.patch.object(claude_credentials.sys, "platform", "darwin"):
            self.assertEqual(claude_credentials.read_credentials(), CRED)
        run.assert_not_called()

    def test_macos_sem_arquivo_le_o_keychain(self):
        self._keychain(0, json.dumps(CRED))
        with mock.patch.object(claude_credentials.sys, "platform", "darwin"):
            self.assertEqual(claude_credentials.read_credentials(), CRED)

    def test_recusa_no_keychain_nao_pergunta_de_novo_a_cada_leitura(self):
        run = self._keychain(128)
        with mock.patch.object(claude_credentials.sys, "platform", "darwin"):
            for _ in range(3):
                with self.assertRaises(FileNotFoundError):
                    claude_credentials.read_credentials()
        self.assertEqual(run.call_count, 1)

    def test_fora_do_macos_nao_ha_keychain(self):
        run = self._keychain(0, json.dumps(CRED))
        with mock.patch.object(claude_credentials.sys, "platform", "linux"), \
                self.assertRaises(FileNotFoundError):
            claude_credentials.read_credentials()
        run.assert_not_called()


class TerminalTests(unittest.TestCase):
    PEDIDO = "it's; rm -rf ~ $(x) \"y\""

    def _argv(self, sistema, bins, **env):
        limpo = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        with mock.patch.dict(os.environ, {**limpo, **env}, clear=True):
            return session_spawn.terminal_argv("/tmp/a b", self.PEDIDO, which=bins.get,
                                               claude=["/bin/claude"], resume="s1", platform=sistema)

    def test_linux_usa_o_terminal_instalado_sem_shell(self):
        fim = ["/bin/claude", "--resume", "s1", "--", self.PEDIDO]
        self.assertEqual(self._argv("linux", {"konsole": "/k", "xterm": "/x"}, DISPLAY=":0"), ["/k", "-e", *fim])
        self.assertEqual(self._argv("linux", {"kitty": "/k"}, WAYLAND_DISPLAY="w"), ["/k", *fim])

    def test_linux_sem_tela_ou_sem_terminal_recusa(self):
        for bins, env in (({"xterm": "/x"}, {}), ({}, {"DISPLAY": ":0"})):
            with self.assertRaises(session_spawn.SpawnError) as ctx:
                self._argv("linux", bins, **env)
            self.assertEqual(ctx.exception.code, "no_terminal")

    def test_macos_cita_tudo_e_nao_mistura_com_o_script(self):
        import shlex
        argv = self._argv("darwin", {})
        self.assertEqual(argv[0], "/usr/bin/osascript")
        self.assertFalse(any("rm -rf" in parte for parte in argv[:-1]))
        self.assertEqual(shlex.split(argv[-1]), ["cd", "/tmp/a b", "&&", "exec", "/bin/claude",
                                                 "--resume", "s1", "--", self.PEDIDO])


class ManagedPythonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp.name}),
                  mock.patch.object(install, "PY", "/usr/bin/python3"),
                  mock.patch.object(install, "_system_managed", return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def test_cria_ambiente_proprio_e_os_hooks_passam_a_usa_lo(self):
        with mock.patch.object(install.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            self.assertTrue(install._private_environment(mock.Mock()))
        self.assertEqual(run.call_args[0][0][:3], ["/usr/bin/python3", "-m", "venv"])
        self.assertEqual(install.PY, install._private_python())

    def test_falha_ao_criar_explica_e_nao_troca_o_interpretador(self):
        ui = mock.Mock()
        with mock.patch.object(install.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 1, "", "")):
            self.assertFalse(install._private_environment(ui))
        self.assertIn("python3-venv", ui.warning.call_args[0][0])
        self.assertEqual(install.PY, "/usr/bin/python3")

    def test_configurar_mantem_o_ambiente_proprio(self):
        install._keep_private_environment()
        self.assertEqual(install.PY, "/usr/bin/python3")
        alvo = Path(install._private_python())
        alvo.parent.mkdir(parents=True)
        alvo.write_text("", encoding="utf-8")
        install._keep_private_environment()
        self.assertEqual(install.PY, str(alvo))


if __name__ == "__main__":
    unittest.main()
