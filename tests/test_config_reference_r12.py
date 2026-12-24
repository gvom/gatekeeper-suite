"""Manual e referência de configuração batem com o código (GATE-20261223-02)."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import gen_config_reference as gen  # noqa: E402
from suite_core.config_registry import SETTINGS  # noqa: E402
import suite_cli  # noqa: E402

MANUAL = (ROOT / "docs" / "MANUAL.md").read_text("utf-8")
# Lidas no código e fora do inventário de propósito: diagnóstico, terminal e ajuste interno.
INTERNAS = {"GATEKEEPER_OPENROUTER_MAX_TOKENS", "GATEKEEPER_PROMPT_MAX_CHARS", "GATEKEEPER_SUITE_ASCII",
            "GATEKEEPER_SUITE_NO_COLOR", "GATEKEEPER_SUITE_NO_SPINNER", "GATEKEEPER_TRACE", "GATEKEEPER_INSIDE",
            "GOVERNOR_USER_AGENT"}


class ReferenciaTests(unittest.TestCase):
    def test_referencia_esta_em_dia_com_o_inventario(self):
        atual = gen.DESTINO.read_text("utf-8")
        self.assertEqual(atual, gen.render(), "rode: python scripts/gen_config_reference.py")
        self.assertEqual(set(re.findall(r"^### `(\w+)`", atual, re.M)), set(SETTINGS))

    def test_variavel_lida_no_codigo_esta_no_inventario(self):
        lidas = set()
        for pasta in ("gatekeeper", "governor", "suite_core", "plan_review"):
            for arquivo in (ROOT / pasta).rglob("*.py"):
                if "test" not in arquivo.name:
                    lidas |= set(re.findall(r"""(?:getenv|environ\.get)\(\s*["']((?:GATEKEEPER|GOVERNOR)_\w+)""",
                                            arquivo.read_text("utf-8")))
        self.assertEqual(lidas - set(SETTINGS) - INTERNAS, set())


class ManualTests(unittest.TestCase):
    def test_toda_chave_essencial_esta_no_manual_e_nenhuma_e_inventada(self):
        citadas = set(re.findall(r"\b(?:GATEKEEPER|GOVERNOR)_[A-Z_]+\b", MANUAL))
        self.assertEqual({k for k, s in SETTINGS.items() if s.essential} - citadas, set())
        self.assertEqual(citadas - set(SETTINGS), set())

    def test_padrao_da_tabela_e_o_do_codigo(self):
        for chave, padrao in re.findall(r"^\| `((?:GATEKEEPER|GOVERNOR)_\w+)` \| `([^`]+)`", MANUAL, re.M):
            self.assertEqual(SETTINGS[chave].default, padrao, chave)

    def test_comando_citado_existe(self):
        verbos = next(a for a in suite_cli.build_parser()._actions if a.dest == "command").choices
        citados = set(re.findall(r"gatekeeper-suite ([a-z][a-z-]+)", MANUAL))
        self.assertGreater(len(citados), 8)
        self.assertEqual(citados - set(verbos), set())

    def test_exemplo_de_chave_so_do_computador_traz_advanced(self):
        for linha in re.findall(r"^gatekeeper-suite configure .*--set .*$", MANUAL, re.M):
            chaves = re.findall(r"--set (\w+)=", linha)
            if not all(SETTINGS[c].remote_editable for c in chaves):
                self.assertIn("--advanced", linha)

    def test_documentos_nao_oferecem_o_piso_removido(self):
        for nome in ("MANUAL.md", "INSTALL.md", "OPERATIONS.md"):
            self.assertNotRegex((ROOT / "docs" / nome).read_text("utf-8"), r"--floor strict|[Ss]trict (?:execution )?floor", nome)


if __name__ == "__main__":
    unittest.main(verbosity=2)
