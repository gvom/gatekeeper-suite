"""Chaves GATEKEEPER_MINIAPP_* (Arco C, Fase 1): forma, defaults e contrato 'default = chat'."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from suite_core import config_registry as reg  # noqa: E402

FLOWS = ("NOTIFY", "STATUS", "CONFIG", "PLAN", "QUESTION", "PERMISSION")


class MiniAppKeysTests(unittest.TestCase):
    def test_interruptor_mestre(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_ENABLED"]
        self.assertEqual((s.category, s.kind, s.default), ("remoto", "bool", "false"))
        self.assertTrue(s.remote_editable)
        self.assertTrue(s.needs_restart)
        self.assertEqual(s.sensitivity, "normal")

    def test_url_estatica_e_critica_e_so_cli(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_STATIC_URL"]
        self.assertEqual((s.category, s.kind, s.default), ("remoto", "text", ""))
        self.assertEqual(s.sensitivity, "critical")
        self.assertFalse(s.remote_editable)
        self.assertTrue(s.needs_restart)

    def test_preferencia_global(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_SURFACE"]
        self.assertEqual(s.kind, "enum")
        self.assertEqual(s.choices, ("chat", "miniapp", "auto"))
        self.assertEqual(s.default, "chat")
        self.assertTrue(s.remote_editable)
        self.assertFalse(s.needs_restart)

    def test_uma_flag_por_fluxo_com_inherit(self):
        for fluxo in FLOWS:
            s = reg.SETTINGS[f"GATEKEEPER_MINIAPP_FLOW_{fluxo}"]
            self.assertEqual(s.kind, "enum", fluxo)
            self.assertEqual(s.choices, ("inherit", "chat", "miniapp", "auto"), fluxo)
            self.assertEqual(s.default, "inherit", fluxo)
            self.assertTrue(s.remote_editable, fluxo)
            self.assertEqual(s.category, "remoto", fluxo)

    def test_bloco_fica_no_fim_do_inventario(self):
        chaves = [s.key for s in reg._INVENTORY]
        primeira = chaves.index("GATEKEEPER_MINIAPP_ENABLED")
        self.assertTrue(all(k.startswith("GATEKEEPER_MINIAPP_") for k in chaves[primeira:]),
                        "config_ui.index_of usa a posicao; chaves novas so no fim")

    def test_nenhuma_chave_miniapp_e_essencial_ainda(self):
        # Curadoria so na Fase 7, apos o gate.
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertFalse(s.essential, s.key)


class MiniAppGroupTests(unittest.TestCase):
    def test_toda_chave_miniapp_cai_no_subgrupo_miniapp(self):
        from suite_core import config_groups as cg
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertEqual(cg.subcategory_for(s.key, s.category), "miniapp", s.key)

    def test_rotulo_do_grupo(self):
        from suite_core import config_groups as cg
        self.assertEqual(cg.label("miniapp", lang="pt"), "Mini App")
        self.assertEqual(cg.label("miniapp", lang="en"), "Mini App")

    def test_nenhuma_chave_miniapp_em_outros(self):
        from suite_core import config_groups as cg
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertNotEqual(cg.subcategory_for(s.key, s.category), cg.OTHERS, s.key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
