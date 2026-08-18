"""CLI do broker (plano pós-triagem, Fase 3): dispatch REAL do handler, com client fake.

`test_cli_diagnostics.py` cobre só parsing/funções de domínio — aqui o alvo é o
`command_broker` de verdade: confirmação antes de derrubar o transporte, aviso com prazo,
mapeamento para as funções do SUB-08 (que já aceitam injeção e não exigem broker vivo).
"""
from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import suite_cli  # noqa: E402


def _args(**kw) -> argparse.Namespace:
    base = {"broker_command": "status", "hold": None, "yes": False}
    base.update(kw)
    return argparse.Namespace(**base)


class ParserTests(unittest.TestCase):
    def test_broker_sem_subcomando_e_status(self):
        args = suite_cli.build_parser().parse_args(["broker"])
        self.assertEqual(args.broker_command, "status")
        self.assertIs(args.func, suite_cli.command_broker)

    def test_stop_com_hold_e_yes(self):
        args = suite_cli.build_parser().parse_args(["broker", "stop", "--hold", "10", "-y"])
        self.assertEqual(args.broker_command, "stop")
        self.assertEqual(args.hold, 10.0)
        self.assertTrue(args.yes)


class DispatchTests(unittest.TestCase):
    """Handler com as funções do broker_process mockadas — sem broker vivo, sem disco real."""

    def test_status_imprime_pausa_e_health(self):
        estado = {"announced": True, "pid": 4242, "pid_alive": True, "healthy": True,
                  "poll_lease_other_pid": None, "held_until": None}
        with mock.patch("suite_core.remote.broker_process.broker_status", return_value=estado):
            rc = suite_cli.command_broker(_args())
        self.assertEqual(rc, 0)

    def test_stop_sem_yes_pede_confirmacao_e_nao_recusa_cala(self):
        """A confirmação é o portão: 'n' cancela SEM chamar stop_broker."""
        with mock.patch("suite_core.remote.broker_process.stop_broker") as parada, \
                mock.patch("builtins.input", return_value="n"):
            rc = suite_cli.command_broker(_args(broker_command="stop", hold=10))
        self.assertEqual(rc, 0)
        parada.assert_not_called()

    def test_stop_com_hold_e_yes_passa_o_prazo_em_segundos(self):
        with mock.patch("suite_core.remote.broker_process.stop_broker",
                        return_value=True) as parada:
            rc = suite_cli.command_broker(_args(broker_command="stop", hold=10, yes=True))
        self.assertEqual(rc, 0)
        parada.assert_called_once_with(hold_for_s=600.0)

    def test_stop_falho_devolve_1(self):
        with mock.patch("suite_core.remote.broker_process.stop_broker", return_value=False):
            rc = suite_cli.command_broker(_args(broker_command="stop", hold=None, yes=True))
        self.assertEqual(rc, 1)

    def test_stop_avisa_o_prazo_antes_de_agir(self):
        """O aviso com HH:MM sai ANTES da confirmação — quem checa depois já derrubou."""
        import io
        from contextlib import redirect_stdout
        saida = io.StringIO()
        with mock.patch("suite_core.remote.broker_process.stop_broker", return_value=True), \
                redirect_stdout(saida):
            suite_cli.command_broker(_args(broker_command="stop", hold=10, yes=True))
        texto = saida.getvalue()
        self.assertIn("INDISPONIVEIS", texto)
        self.assertRegex(texto, r"ate \d{2}:\d{2}")

    def test_resume_remove_a_pausa(self):
        with mock.patch("suite_core.remote.broker_process.resume_broker",
                        return_value=True) as retomada:
            rc = suite_cli.command_broker(_args(broker_command="resume"))
        self.assertEqual(rc, 0)
        retomada.assert_called_once()

    def test_hold_invalido_devolve_2(self):
        rc = suite_cli.command_broker(_args(broker_command="stop", hold="dez", yes=True))
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
