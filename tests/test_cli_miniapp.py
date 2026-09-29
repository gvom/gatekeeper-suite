from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import suite_cli  # noqa: E402


def _args(**kw):
    base = {"miniapp_command": "status", "yes": False}
    base.update(kw)
    return argparse.Namespace(**base)


class ParserTests(unittest.TestCase):
    def test_miniapp_sem_subcomando_e_status(self):
        args = suite_cli.build_parser().parse_args(["miniapp"])
        self.assertEqual(args.miniapp_command, "status")
        self.assertIs(args.func, suite_cli.command_miniapp)

    def test_stop_com_yes(self):
        args = suite_cli.build_parser().parse_args(["miniapp", "stop", "-y"])
        self.assertEqual(args.miniapp_command, "stop")
        self.assertTrue(args.yes)


class DispatchTests(unittest.TestCase):
    def test_status(self):
        estado = {"announced": True, "pid": 7, "pid_alive": True, "healthy": True, "port": 47831}
        with mock.patch("suite_core.miniapp.api_process.miniapp_status", return_value=estado), \
                mock.patch("suite_core.miniapp.tunnel.public_url", return_value="https://a.b"), \
                mock.patch("suite_core.miniapp.tunnel.probe_public", return_value=False) as sonda, \
                mock.patch("builtins.print") as saida:
            self.assertEqual(suite_cli.command_miniapp(_args()), 0)
        sonda.assert_called_once_with("https://a.b")
        self.assertIn("publico:     sem resposta", saida.call_args[0][0])

    def test_stop_sem_yes_cancela(self):
        with mock.patch("suite_core.miniapp.api_process.stop_miniapp") as parada, \
                mock.patch("builtins.input", return_value="n"):
            self.assertEqual(suite_cli.command_miniapp(_args(miniapp_command="stop")), 0)
        parada.assert_not_called()

    def test_stop_com_yes(self):
        with mock.patch("suite_core.miniapp.api_process.stop_miniapp", return_value=True) as parada:
            self.assertEqual(suite_cli.command_miniapp(_args(miniapp_command="stop", yes=True)), 0)
        parada.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
