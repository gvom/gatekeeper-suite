"""Desinstalação: remove o que é da suite e preserva o que não é.

§19 é explícita sobre preservar configuração de outros produtos. O teste que carrega isso é
`test_only_our_fragment_is_removed`: apagar `managed-settings.json` alheio seria dano irreversível
numa operação que o usuário pediu para limpar a *nossa* instalação.
"""
from __future__ import annotations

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

import install  # noqa: E402
import uninstall  # noqa: E402
from installer_wizard import COMPONENT_GATEKEEPER  # noqa: E402
from suite_core import managed_settings as ms  # noqa: E402


class UninstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="unins-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _instala(self):
        return ms.install_fragment(install._hook_specs("/hooks", (COMPONENT_GATEKEEPER,)),
                                   override=str(self.tmp))

    def test_the_scripts_list_covers_both_gates(self):
        self.assertIn("plan_gate.py", uninstall.SCRIPTS)
        self.assertIn("plan_mutation_gate.py", uninstall.SCRIPTS)

    def test_only_our_fragment_is_removed(self):
        self._instala()
        pasta = ms.fragment_path(override=str(self.tmp)).parent
        alheio = pasta / "10-outro.json"
        alheio.write_text('{"hooks":{}}', encoding="utf-8")
        principal = Path(self.tmp) / "managed-settings.json"
        principal.write_text('{"env":{"OUTRO":"1"}}', encoding="utf-8")

        ms.remove_fragment(override=str(self.tmp))
        self.assertFalse(ms.fragment_path(override=str(self.tmp)).exists())
        self.assertTrue(alheio.is_file())
        self.assertTrue(principal.is_file())

    def test_install_and_uninstall_are_repeatable(self):
        for _ in range(3):
            self._instala()
            self.assertTrue(ms.fragment_path(override=str(self.tmp)).is_file())
            self.assertTrue(ms.remove_fragment(override=str(self.tmp)))
            self.assertFalse(ms.fragment_path(override=str(self.tmp)).exists())

    def test_removing_twice_is_not_an_error(self):
        self._instala()
        self.assertTrue(ms.remove_fragment(override=str(self.tmp)))
        self.assertFalse(ms.remove_fragment(override=str(self.tmp)))

    def test_the_remover_never_raises_on_a_missing_policy(self):
        # Sem isto o teste miraria a politica real desta maquina.
        with mock.patch.object(ms, "policy_root", return_value=self.tmp):
            self.assertFalse(uninstall.remove_managed_settings())


if __name__ == "__main__":
    unittest.main()
