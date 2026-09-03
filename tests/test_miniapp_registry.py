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

    def test_curadoria_essencial_da_miniapp(self):
        # Fase 7: so o interruptor e a preferencia global entram na primeira pagina.
        essenciais = {s.key for s in reg._INVENTORY if s.key.startswith("GATEKEEPER_MINIAPP_") and s.essential}
        self.assertEqual(essenciais, {"GATEKEEPER_MINIAPP_ENABLED", "GATEKEEPER_MINIAPP_SURFACE"})
        self.assertTrue(8 <= len(reg.essentials()) <= 16, len(reg.essentials()))


class MiniAppGroupTests(unittest.TestCase):
    def test_toda_chave_miniapp_cai_no_subgrupo_miniapp(self):
        # ESC-20260826-01: guarda-chuva "miniapp" preservado; aninhamento em sub-subgrupos.
        from suite_core import config_groups as cg
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertTrue(cg.subcategory_for(s.key, s.category).startswith("miniapp/"), s.key)

    def test_agrupamento_exato_dos_sub_subgrupos(self):
        from suite_core import config_groups as cg
        fluxos = ("FLOW_NOTIFY", "FLOW_STATUS", "FLOW_CONFIG", "FLOW_PLAN", "FLOW_QUESTION",
                  "FLOW_PERMISSION")
        hospedagem = ("API_PORT", "API_URL", "TUNNEL", "INITDATA_MAX_AGE", "POLL_CAP_S")
        geral = ("ENABLED", "STATIC_URL", "SURFACE")
        for sufixo in fluxos:
            chave = f"GATEKEEPER_MINIAPP_{sufixo}"
            self.assertEqual(cg.subcategory_for(chave, "remoto"), "miniapp/fluxos", chave)
        for sufixo in hospedagem:
            chave = f"GATEKEEPER_MINIAPP_{sufixo}"
            self.assertEqual(cg.subcategory_for(chave, "remoto"), "miniapp/hospedagem", chave)
        for sufixo in geral:
            chave = f"GATEKEEPER_MINIAPP_{sufixo}"
            self.assertEqual(cg.subcategory_for(chave, "remoto"), "miniapp/geral", chave)

    def test_rotulo_do_grupo(self):
        from suite_core import config_groups as cg
        self.assertEqual(cg.label("miniapp", lang="pt"), "Mini App")
        self.assertEqual(cg.label("miniapp", lang="en"), "Mini App")

    def test_nenhuma_chave_miniapp_em_outros(self):
        from suite_core import config_groups as cg
        for s in reg._INVENTORY:
            if s.key.startswith("GATEKEEPER_MINIAPP_"):
                self.assertNotEqual(cg.subcategory_for(s.key, s.category), cg.OTHERS, s.key)


class MiniAppPhase2KeysTests(unittest.TestCase):
    def test_porta_fixa_critica(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_API_PORT"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("int", "47831", "critical"))
        self.assertEqual((s.minimum, s.maximum), (1024, 65535))
        self.assertTrue(s.needs_restart)
        self.assertFalse(s.remote_editable)

    def test_url_publica_da_api(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_API_URL"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("text", "", "critical"))

    def test_tunel(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_TUNNEL"]
        self.assertEqual(s.choices, ("none", "cloudflared"))
        self.assertEqual((s.default, s.sensitivity), ("none", "critical"))
        self.assertTrue(s.needs_restart)

    def test_janela_de_auth_date(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_INITDATA_MAX_AGE"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("duration_s", "3600", "critical"))
        self.assertEqual((s.minimum, s.maximum), (60, 86400))
        self.assertFalse(s.remote_editable)

    def test_poll_cap(self):
        s = reg.SETTINGS["GATEKEEPER_MINIAPP_POLL_CAP_S"]
        self.assertEqual((s.kind, s.default, s.sensitivity), ("int", "5", "critical"))
        self.assertEqual((s.minimum, s.maximum), (2, 25))


if __name__ == "__main__":
    unittest.main(verbosity=2)
