"""A análise do guardião roda um `claude -p`; os ganchos da suíte não podem tratá-lo como sessão do dono."""
from __future__ import annotations

import contextlib
import io
import json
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

import governor_monitor_start as inicio  # noqa: E402
import manifest_bootstrap as pedido  # noqa: E402
import stop_verifier as sv  # noqa: E402
from suite_core.run_manifest import ManifestStore  # noqa: E402

LISTA = "faça:\n1. corrigir o login\n2. criar a tela nova"
DONO = {"GATEKEEPER_INSIDE": "", "CLAUDE_CODE_ENTRYPOINT": "cli"}
INTERNAS = ({"GATEKEEPER_INSIDE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli"},
            {"GATEKEEPER_INSIDE": "", "CLAUDE_CODE_ENTRYPOINT": "cli", "GATEKEEPER_REVIEW_CHILD": "1"},
            {"GATEKEEPER_INSIDE": "", "CLAUDE_CODE_ENTRYPOINT": "sdk-cli"})


class SessaoInternaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="interna-r12-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def roda(self, funcao, env, *args):
        saida = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp), **env}), contextlib.redirect_stdout(saida):
            self.assertEqual(funcao(*args), 0)
        return saida.getvalue()

    def pede(self, env, sessao):
        return self.roda(pedido.main, env, json.dumps(
            {"hook_event_name": "UserPromptSubmit", "session_id": sessao, "prompt": LISTA}))

    def para(self, env, sessao):
        with mock.patch.object(sv, "_live_push_final"), mock.patch.object(sv, "_default_notifier", return_value=True):
            return self.roda(sv.main, env, json.dumps(
                {"session_id": sessao, "cwd": str(self.tmp), "last_assistant_message": "Terminei."}))

    def test_sessao_do_dono_continua_controlada(self):
        self.assertIn("item-1", self.pede(DONO, "s1"))
        self.assertIn('"block"', self.para(DONO, "s1"))

    def test_analise_interna_nao_abre_lista_nem_e_devolvida(self):
        for n, env in enumerate(INTERNAS):
            with self.subTest(env):
                self.assertEqual(self.pede(env, f"i{n}"), "")
                with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.tmp)}):
                    self.assertIsNone(ManifestStore().load(f"i{n}"))
                self.pede(DONO, f"j{n}")
                self.assertEqual(self.para(env, f"j{n}"), "")

    def test_analise_interna_nao_recebe_a_instrucao_do_dono(self):
        with mock.patch("governor.monitor.spawn_detached"), mock.patch.object(inicio, "_linked_context", return_value=""):
            self.assertIn("AskUserQuestion", self.roda(inicio.main, DONO))
            for env in INTERNAS:
                self.assertEqual(self.roda(inicio.main, env), "")

    def test_revisor_de_plano_se_marca_sem_trocar_a_identidade(self):
        from plan_review import reviewers
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_ENTRYPOINT": "cli"}), mock.patch("subprocess.run") as run:
            run.return_value.stdout, run.return_value.returncode = b"", 0
            try:
                reviewers._run_subprocess(["claude", "-p"], b"", 1.0)
            finally:
                env = run.call_args.kwargs["env"]
        self.assertEqual((env["GATEKEEPER_REVIEW_CHILD"], env["CLAUDE_CODE_ENTRYPOINT"]), ("1", "cli"))

    def test_marca_do_revisor_nao_desliga_trava_nenhuma(self):
        for porteiro in ("gatekeeper/gatekeeper.py", "governor_barrier.py", "plan_mutation_gate.py"):
            self.assertNotIn("GATEKEEPER_REVIEW_CHILD", (ROOT / porteiro).read_text(encoding="utf-8"), porteiro)


if __name__ == "__main__":
    unittest.main()
