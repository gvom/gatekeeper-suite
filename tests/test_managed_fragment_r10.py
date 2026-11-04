"""Fragmento managed: onFailure block e validação antes de gravar (Rodada 10, Fase 9)."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import managed_settings as ms  # noqa: E402

SPECS = [
    ("PreToolUse", "gk", {"matcher": "Bash", "hooks": [{"type": "command", "command": "python gk.py"}]}, False),
    ("PermissionRequest", "gk", {"matcher": ".*", "hooks": [{"type": "command", "command": "python gk.py"}]}, False),
    ("Stop", "sv", {"hooks": [{"type": "command", "command": "python stop.py"}]}, False),
]


class FragmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="frag-"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_block_so_nos_eventos_que_decidem(self):
        # Baseline: nenhum hook levava onFailure (falha do guardiao deixava a ferramenta passar).
        frag = ms.build_fragment(SPECS, block_on_failure=True)
        self.assertEqual(frag["hooks"]["PreToolUse"][0]["hooks"][0]["onFailure"], "block")
        self.assertEqual(frag["hooks"]["PermissionRequest"][0]["hooks"][0]["onFailure"], "block")
        self.assertNotIn("onFailure", frag["hooks"]["Stop"][0]["hooks"][0])

    def test_sem_flag_fica_como_antes(self):
        frag = ms.build_fragment(SPECS)
        self.assertNotIn("onFailure", json.dumps(frag))

    def test_versao_decide_o_padrao(self):
        with mock.patch.object(ms, "installed_claude_version", return_value=(2, 1, 294)):
            caminho = ms.install_fragment(SPECS, override=str(self.tmp))
        self.assertNotIn("onFailure", caminho.read_text(encoding="utf-8"))
        with mock.patch.object(ms, "installed_claude_version", return_value=(2, 1, 296)):
            caminho = ms.install_fragment(SPECS, override=str(self.tmp))
        self.assertIn('"onFailure": "block"', caminho.read_text(encoding="utf-8"))

    def test_fragmento_invalido_nao_substitui_o_arquivo(self):
        caminho = ms.install_fragment(SPECS, override=str(self.tmp), block_on_failure=False)
        antes = caminho.read_text(encoding="utf-8")
        ruim = [("PreToolUse", "x", {"hooks": [{"type": "command"}]}, False)]
        with self.assertRaises(ms.ManagedSettingsError):
            ms.install_fragment(ruim, override=str(self.tmp), block_on_failure=False)
        self.assertEqual(caminho.read_text(encoding="utf-8"), antes)

    def test_parse_da_versao(self):
        saida = mock.Mock(stdout="2.1.296 (Claude Code)\n")
        with mock.patch("shutil.which", return_value="claude"):
            self.assertEqual(ms.installed_claude_version(run=lambda *a, **k: saida), (2, 1, 296))
        with mock.patch("shutil.which", return_value=None):
            self.assertIsNone(ms.installed_claude_version())


if __name__ == "__main__":
    unittest.main()


class EsperaLongaTests(unittest.TestCase):
    def test_pergunta_e_plano_ficam_sem_block(self):
        specs = SPECS + [
            ("PreToolUse", "q", {"matcher": "AskUserQuestion", "hooks": [{"type": "command", "command": "python gk.py"}]}, False),
            ("PreToolUse", "p", {"matcher": "ExitPlanMode", "hooks": [{"type": "command", "command": "python plan_gate.py"}]}, False),
            ("PermissionRequest", "pg", {"matcher": ".*", "hooks": [{"type": "command", "command": "python plan_gate.py"}]}, False),
        ]
        frag = ms.build_fragment(specs, block_on_failure=True)
        pre = frag["hooks"]["PreToolUse"]
        self.assertEqual(pre[0]["hooks"][0].get("onFailure"), "block")
        self.assertNotIn("onFailure", pre[1]["hooks"][0])
        self.assertNotIn("onFailure", pre[2]["hooks"][0])
        self.assertNotIn("onFailure", frag["hooks"]["PermissionRequest"][1]["hooks"][0])


class MutationGateTests(unittest.TestCase):
    """Rodada 11 (decisao do dono): com a revisao de plano DESLIGADA, o plan_mutation_gate nao
    tem o que proteger; um timeout dele (pico de carga) nao pode bloquear a edicao."""

    SPEC = [("PreToolUse", "pmg", {"matcher": "Write|Edit", "hooks": [
        {"type": "command", "command": "python plan_mutation_gate.py"}]}, False)]

    def test_revisao_desligada_tira_o_block(self):
        frag = ms.build_fragment(self.SPEC, block_on_failure=True, plan_review_enabled=False)
        self.assertNotIn("onFailure", frag["hooks"]["PreToolUse"][0]["hooks"][0])

    def test_revisao_ligada_mantem_fail_closed(self):
        frag = ms.build_fragment(self.SPEC, block_on_failure=True, plan_review_enabled=True)
        self.assertEqual(frag["hooks"]["PreToolUse"][0]["hooks"][0].get("onFailure"), "block")


class BarreiraTests(unittest.TestCase):
    def test_barreira_do_governor_fica_sem_block(self):
        # GATE-20261013-01 (D): a barreira e hook de ESPERA; timeout dela deve liberar, nao
        # bloquear. Baseline: recebia onFailure block e a ferramenta falhava apos 6h de pausa.
        specs = [("PreToolUse", "gov", {"matcher": "*", "hooks": [
            {"type": "command", "command": "python governor_barrier.py"}]}, False)] + SPECS
        frag = ms.build_fragment(specs, block_on_failure=True)
        pre = frag["hooks"]["PreToolUse"]
        self.assertNotIn("onFailure", pre[0]["hooks"][0])
        self.assertEqual(pre[1]["hooks"][0].get("onFailure"), "block")
