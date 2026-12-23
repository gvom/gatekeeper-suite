"""`gatekeeper-suite manifest phase` — fecha o buraco medido em sessao real: abrir o manifesto
e automatico (`manifest_bootstrap.py`, hook em ExitPlanMode), mas nada instalado jamais chama
`ManifestStore.record_phase()` — o agente so descobre a API lendo o codigo-fonte do proprio hook.
Este comando da um jeito direto e descobrivel de fechar uma fase, sem precisar disso."""
from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import suite_cli  # noqa: E402
from suite_core.run_manifest import Phase, RunManifest  # noqa: E402


def _args(**kw):
    base = {"manifest_command": "phase", "phase_id": "fase-1", "status": "done",
            "session": "", "evidence": ["docs/gate.md"], "error": "", "reason": "", "json": False}
    base.update(kw)
    return argparse.Namespace(**base)


def _manifesto(fase_status="done", fase_evidence=("docs/gate.md",)):
    return RunManifest(
        session_id="abc123", goal="g", plan_path="p",
        phases=(Phase(id="fase-1", title="Shell", status=fase_status,
                      evidence=tuple(fase_evidence)),
                Phase(id="fase-2", title="Autonomo", status="planned")))


class ParserTests(unittest.TestCase):
    def test_phase_exige_id_e_status(self):
        args = suite_cli.build_parser().parse_args(
            ["manifest", "phase", "fase-1", "done"])
        self.assertEqual(args.manifest_command, "phase")
        self.assertEqual(args.phase_id, "fase-1")
        self.assertEqual(args.status, "done")
        self.assertIs(args.func, suite_cli.command_manifest)

    def test_phase_recusa_status_invalido(self):
        with self.assertRaises(SystemExit):
            suite_cli.build_parser().parse_args(
                ["manifest", "phase", "fase-1", "concluida"])

    def test_phase_aceita_evidencia_repetida_e_sessao(self):
        args = suite_cli.build_parser().parse_args([
            "manifest", "phase", "fase-1", "done",
            "--session", "abc123",
            "--evidence", "a.md", "--evidence", "b.md",
        ])
        self.assertEqual(args.session, "abc123")
        self.assertEqual(args.evidence, ["a.md", "b.md"])


class DispatchTests(unittest.TestCase):
    def test_sem_sessao_e_sem_env_falha_com_orientacao(self):
        with mock.patch.dict("os.environ", {"CLAUDE_SESSION_ID": ""}):
            with mock.patch("sys.stderr"):
                self.assertEqual(suite_cli.command_manifest(_args()), 2)

    def test_usa_claude_session_id_do_ambiente(self):
        with mock.patch.dict("os.environ", {"CLAUDE_SESSION_ID": "abc123"}), \
             mock.patch("suite_core.run_manifest.ManifestStore.record_phase",
                        return_value=_manifesto()) as gravar:
            self.assertEqual(suite_cli.command_manifest(_args()), 0)
        gravar.assert_called_once_with("abc123", "fase-1", "done", evidence=["docs/gate.md"], error="", note="")

    def test_session_explicita_tem_prioridade_sobre_o_ambiente(self):
        with mock.patch.dict("os.environ", {"CLAUDE_SESSION_ID": "outra"}), \
             mock.patch("suite_core.run_manifest.ManifestStore.record_phase",
                        return_value=_manifesto()) as gravar:
            self.assertEqual(suite_cli.command_manifest(_args(session="abc123")), 0)
        gravar.assert_called_once_with("abc123", "fase-1", "done", evidence=["docs/gate.md"], error="", note="")

    def test_fase_desconhecida_falha_sem_traceback(self):
        with mock.patch.dict("os.environ", {"CLAUDE_SESSION_ID": "abc123"}), \
             mock.patch("suite_core.run_manifest.ManifestStore.record_phase",
                        side_effect=KeyError("fase desconhecida: fase-9")), \
             mock.patch("sys.stderr"):
            self.assertEqual(suite_cli.command_manifest(_args(phase_id="fase-9")), 2)

    def test_json_devolve_a_fase_gravada(self):
        with mock.patch.dict("os.environ", {"CLAUDE_SESSION_ID": "abc123"}), \
             mock.patch("suite_core.run_manifest.ManifestStore.record_phase",
                        return_value=_manifesto()), \
             mock.patch("builtins.print") as impresso:
            self.assertEqual(suite_cli.command_manifest(_args(json=True)), 0)
        saida = impresso.call_args[0][0]
        self.assertIn('"status": "done"', saida)


if __name__ == "__main__":
    unittest.main(verbosity=2)
